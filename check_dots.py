"""An invented observatory with invented tools: one knows the MAC address, the next one the IP address and the port, the third
the names. A fourth one comes later, and nothing in the program is changed for it."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"),("Kim","guest"))} | {"far":dict(tenant="far-"+tenant,token=login,role="reader")}))
import dots
import integrations
import live
from api import app
from apps import unifi

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def row(source, external, name, **fields):
    return dict(ref=f"{source}:{external}",provider="Tool",instance="dome",source=source,external=external,name=name,fields=fields)


def mac(n):
    return f"02:00:00:00:00:{n:02x}"


rack = save("item",name="Rack host",category="Host",fields=dict(mac=mac(1),address="192.0.2.1"))
camera = save("item",name="Camera computer",category="Virtual machine",fields=dict(mac=mac(2)))
gallery = save("item",name="Gallery machine",category="Virtual machine")            # Only a name. Its record is confirmed below.
twin_a = save("item",name="Twin A",category="Host",fields=dict(address="192.0.2.9")); twin_b = save("item",name="Twin B",category="Host",fields=dict(address="192.0.2.9"))
moved = save("item",name="Old weather machine",category="Host",fields=dict(mac=mac(7),address="192.0.2.7"))
clock = save("item",name="Dome clock",category="Host",fields=dict(serial="AB-1234"))
page = save("item",name="Star page",category="Service",fields=dict(address="192.0.2.2"))
save("relation",subject=camera,target=rack,name="runs on")

class Tool:
    """An app that the program has never heard of. It has a manifest and a list, nothing else."""
    def __init__(self, name, how, *rows):
        self.manifest, self.rows, self.asked = dict(name=name,dots=how,discovery={}), rows, 0

    def discover(self, settings):
        self.asked += 1
        if isinstance(self.rows,Exception):
            raise self.rows
        return list(self.rows), {}


names = Tool("Name board",dict(routes="leads_to",records="leads_to"),
    row("routes","1","sky",domains="sky.example.org, stars.example.org",backend="192.0.2.2",port=80),row("routes","2","g",domains="xn--gallry-dua.example.org",backend="gallery.lan",port=80),
    row("records","1","gallery.lan",type="A",value="192.0.2.3"),row("routes","3","twin",domains="twin.example.org",backend="192.0.2.9"),
    row("routes","4","none",domains="unknown.example.org",backend="192.0.2.99"),row("routes","5","self",domains="self.example.org",backend="127.0.0.1"))
cabinet = Tool("Cabinet",dict(pve_qemu="is"),row("pve_qemu","5","gallery",mac=mac(3),cpu_count=2),row("pve_qemu","6","Camera computer",mac="02:00:00:00:00:66"))
cables = [row("unifi_clients",mac(n),name,mac=mac(n),address=at,plugged_into="Dome switch, port 4",network="Dome network") for n,name,at in
    ((1,"rack","192.0.2.1"),(2,"anything","192.0.2.2"),(3,"else","192.0.2.3"),(8,"new weather machine","192.0.2.7"))]
wires = Tool("Cable plan",dict(unifi_clients="is"),*cables)
# The one that comes later: other data, matched by a serial number that only the inventory and this tool know.
workshop = Tool("Workshop",dict(repairs="is"),row("repairs","77","no name",serial="AB-1234",software="Star tracker",version="4.2",location="Shelf 3"))
tools = dict(names=names,cabinet=cabinet,wires=wires)


import inventory
plain = inventory.snapshot


def linked(db, who):
    """As if a person had confirmed the record of the gallery machine before it carried a MAC address."""
    state = plain(db,who)
    if who == tenant:
        state["source"]["pve_qemu:5"] = dict(row("pve_qemu","5","gallery"),feed="Proxmox"); state["link"]["pve_qemu:5"] = dict(target=gallery,reason="Checked")
    return state


with patch.object(integrations,"REGISTRY",tools), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)), patch.object(inventory,"snapshot",linked):
    before = call("GET","/inventory")["revision"]

    def facts(ref, by="visitor"):
        d = call("GET","/inventory/dots/"+ref,by=by)
        found = {}
        for f in d["facts"]:
            found.setdefault(f["attribute"],[]).append(f["value"]+(f" ({f['note']})" if f["note"] else "") if isinstance(f["value"],str) else f["value"])
        return found, d["unread"]

    # From a MAC address to an address, a port and two names. Nobody named these tools anywhere in the program.
    f, unread = facts(camera)
    assert not unread and f["address"] == ["192.0.2.2"] and f["plugged_into"] == ["Dome switch, port 4 (the cable of Rack host)"] and f["domains"] == ["sky.example.org","stars.example.org"]
    assert f["mac"] == [mac(2)] and list(f)[0] == "address" and list(f)[1] == "domains", "a record with the same name and another card is not used, and the model gives the order"
    # From nothing but a confirmed record, through all three tools, and through a name record.
    f, _ = facts(gallery)
    assert f["mac"] == [mac(3)] and f["address"] == ["192.0.2.3"] and len(f["domains"]) == 1 and "xn--" not in f["domains"][0] and f["cpu_count"] == [2]
    assert f["plugged_into"] == ["Dome switch, port 4 (the cable of its host)"] and [x.asked for x in tools.values()] == [1,1,1], "each tool is asked once for everybody"
    # Two machines claim one address, so it leads nowhere. The same address on another card is another machine.
    assert "domains" not in facts(twin_a)[0] and "plugged_into" not in facts(moved)[0]

    # A new integration is connected. Nothing is changed for it, and what it knows appears.
    assert "software" not in facts(clock)[0]; tools["workshop"] = workshop
    f, _ = facts(clock); assert f["software"] == ["Star tracker"] and f["version"] == ["4.2"] and f["location"] == ["Shelf 3"] and f["serial"] == ["ab-1234"]
    d = call("GET","/inventory/dots/"+clock)["facts"]; assert [x for x in d if x["attribute"] == "software"][0]["source"] == "Workshop" and all(not x["glance"] for x in d if x["attribute"] in ("software","version"))
    del tools["workshop"]; assert "software" not in facts(clock)[0]
    # A service has no cable. Rights are those of the inventory.
    assert call("GET","/inventory/dots/"+page)["facts"] == []
    call("GET","/inventory/dots/"+camera,code=404,by="far"); call("GET","/inventory/dots/"+camera,code=403,by="Kim"); call("GET","/inventory/dots/none",code=404)

    # What one tool adds helps the others to recognize the machine.
    wanted = {}
    with patch.object(unifi,"live",lambda s,w:wanted.update(w) or {}), patch.object(unifi,"config",lambda c:{}), \
         patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p == "unifi")), patch.object(live,"connections",lambda p:{"dome":{}}):
        live._kept.clear(); call("GET",f"/inventory/live/{camera}/unifi?connection=dome")
    assert ["IP address","192.0.2.2"] in wanted[camera]["signs"], "the inventory knows only its MAC address"

    # A tool that fails breaks the chain there and is named. Nothing of its message is shown.
    dots._told.clear(); wires.rows = ValueError("secret address")
    f, unread = facts(camera); assert unread == ["Cable plan"] and "address" not in f and "mac" in f and "secret" not in json.dumps(call("GET","/inventory/dots/"+camera))
    assert call("GET","/inventory")["revision"] == before, "connecting the dots stored something"

# A confirmed record of a connected machine does not hide the machine itself.
records = [["unifi_clients",mac(3)],["routes","1"]]
assert live.pick(dict(records=records,signs=[]),{("unifi_clients",mac(3)):"here"},[],("unifi_clients",)) == ("here","")
assert live.pick(dict(records=[["routes","1"]],signs=[["IP address","192.0.2.3"]]),{},[({("IP address","192.0.2.3")},"host")],("hosts",)) == ("host","IP address")
print("PASS from MAC address to IP address, port and domain names, each with its source, nothing stored")

# No tool has a name in the part that connects them, on the server and on the page.
for name in ("dots.py","live.js"):
    text = open(name).read().casefold(); assert not [w for w in ("proxmox","unifi","node64","ansible","pve_") if w in text], name
