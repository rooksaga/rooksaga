"""An invented observatory picks devices from the list of what is on a cable. Only what was picked is saved."""
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login, private = uuid4().hex, uuid4().hex, tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,UNIFI_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","reviewer"))}))
from api import app
from apps.kit import digest
from core.wiring import plain_name

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def record(source, name, **fields):
    row = dict(ref=digest([source,name]),provider="UniFi",instance="dome",source=source,external=fields.get("mac",name),name=name,fields=fields)
    return row | (dict(uplink=None,port=None) if source == "unifi_devices" else {})


SWITCH, NET = digest(["unifi_devices","Dome switch"]), digest(["unifi_networks","Dome"])
on_cable = [("Star box","02:00:00:00:0b:01","192.0.2.31",1),("Star box 0b:02","02:00:00:00:0b:02","192.0.2.32",2),("Sky camera","02:00:00:00:0b:03","192.0.2.33",3),
            ("bc:24:11:00:00:01","bc:24:11:00:00:01","192.0.2.34",4),("visitor-laptop","02:00:00:00:0b:99","192.0.2.99",5)]
asked = []
def read(settings):
    asked.append(1)
    rows = [record("unifi_devices","Dome switch",mac="02:00:00:00:00:02"),record("unifi_networks","Dome",vlan=20,address_range="192.0.2.0/24")]
    rows += [record("unifi_clients",n,mac=m,address=a) for n,m,a,_ in on_cable]
    return rows, {"unifi_devices":"1","unifi_networks":"1"}, [dict(name=n,mac=m,address=a,uplink=SWITCH,port=p,network=NET) for n,m,a,p in on_cable]
patch("apps.unifi.read",read).start()
call("POST","/apps/unifi/install",dict(revision=0)); revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "unifi")["revision"]
call("POST","/apps/unifi/connect",dict(revision=revision,endpoint="https://gate.invalid",cluster="dome",secret="k"*40,replace=False))
scan = lambda:call("POST","/inventory/discover?provider=unifi&connection=dome",{})
r = scan(); call("POST","/inventory/apply-chosen",dict(provider="unifi",connection="dome",proof=r["batch"],reason="Checked",chosen=[dict(ref=k,action="create") for k in r["offers"]]))

assert plain_name(dict(name="Star box 0b:02",mac="02:00:00:00:0b:02")) == "Star box" and plain_name(dict(name="0200000000AA 00:aa",mac="02:00:00:00:00:aa")) == ""
others = {o["name"]:o for o in scan()["wired"]["others"]}
assert len(others) == 5 and others["Star box 0b:02"]["label"] == "Star box" and [n for n,o in others.items() if o["virtual"]] == ["bc:24:11:00:00:01"] and others["bc:24:11:00:00:01"]["label"] == ""
def add(*devices, code=200, by="guide"):
    return call("POST","/inventory/add-devices",dict(provider="unifi",connection="dome",reason="As reported",devices=list(devices)),code,by)
one = lambda *names,**v:dict(ids=[others[n]["id"] for n in names],**(dict(name="Sky camera",category="Connected device",kind="Camera")|v))

# Not for everyone, only what the source reports, each once, and never a second item with a known name.
before = state()["revision"]
add(one("Sky camera"),code=403,by="helper"); add(dict(one("Sky camera"),ids=["x"]),code=409); add(one("Sky camera"),one("Sky camera",name="Again"),code=409)
for bad in (dict(category="Business service"),dict(category="Network segment"),dict(category="Nothing"),dict(name="   ")): add(one("Sky camera",**bad),code=422)
add(one("Sky camera",name="Dome switch"),code=409); add(one("Sky camera"),one("Star box",name="sky CAMERA"),code=409)
assert state()["revision"] == before

# A box with two network cards is one device. Item, record and connection come in one step, and the source is asked once.
asked.clear(); x = add(one("Sky camera"),one("Star box","Star box 0b:02",name="Star box",category="Storage system",kind="")); assert len(asked) == 1 and x["added"] == 2 and x["connected"] == 4, x
s = state(); camera, box = x["items"]; switch = next(k for k,i in s["item"].items() if i["name"] == "Dome switch"); net = next(k for k,i in s["item"].items() if i["name"] == "Dome")
edges = {(e["subject"],e["target"]):e.get("ports",[]) for e in s["relation"].values() if e["active"]}
assert edges[(camera,switch)] == [3] and edges[(box,switch)] == [1,2] and (camera,net) in edges and (box,net) in edges
assert s["item"][camera]["resolved"]["address"]["value"] == "192.0.2.33" and s["item"][camera]["resolved"]["device_kind"]["value"] == "Camera" and s["item"][camera]["category"] == "Connected device"
assert camera in json.dumps(call("GET","/inventory/impact/"+switch)) and camera not in json.dumps(call("GET","/inventory/impact/"+box))
# Nothing about the others is saved, and what was added is not asked again.
assert "visitor-laptop" not in json.dumps(s) and "192.0.2.99" not in json.dumps(s) and "0b:99" not in json.dumps(s)
r = scan(); assert r["placements"] == [] and {o["name"] for o in r["wired"]["others"]} == {"bc:24:11:00:00:01","visitor-laptop"}, r["wired"]
add(one("Sky camera",name="Second"),code=409)
# All of them can be assets.
owned = {a["item"]:a["kind"] for a in call("GET","/owned/suggested")["assets"]}; assert owned[camera] == "Sensor or controller" and owned[box] == "Storage"
print("PASS devices on a cable are picked by a person, with their record and their connection")
private.cleanup()
