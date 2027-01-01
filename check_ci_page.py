"""An invented music club. Each class leads with its own facts, and only what a person can say counts as missing."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Altair="reader").items()}))
import agent_read
import ci_page
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(**body):
    return call("POST","/inventory",dict(dict(reason="Checked",revision=call("GET","/inventory")["revision"]),**body)).get("ref")


def missing(ref, **who):
    return [r["what"] for r in call("GET","/inventory/missing/"+ref,**who)]


# The list of a class is in the model. A class of its own takes the one above it, and a class without facts leads with none.
camera = save(kind="class",name="Club camera",parent="Connected device")
d = call("GET","/inventory")
assert d["lead"]["Virtual machine"][:3] == ["address","domains","cpu_count"] and d["lead"][camera] == d["lead"]["Connected device"]
assert d["lead"]["Network device"][:2] == ["address","model"] and "version" in d["lead"]["Application"] and d["lead"]["Business service"] == []
for wrong in (["address","nothing"],["address"]*2,["address","mac","serial","version","vlan","port","model"]):
    try:
        ci_page.checked({"host":dict(label="Host",lead=wrong)},ci_page.LISTED)
        raise AssertionError(wrong)
    except ValueError:
        pass

# A word is no purpose, and what a tool wrote is none either.
assert [ci_page.described(t) for t in ("ok","",None,"As reported by the gate","Plays music in the hall")] == [False,False,False,False,True]
host = save(kind="item",name="Dome computer",category="Host",reason="ok",fields=dict(address="192.0.2.9",serial="DX-1",processor="Eight cores"))
box = save(kind="item",name="Music box",category="Virtual machine",reason="Plays music in the hall")
player = save(kind="item",name="Star player",category="Application instance",reason="As reported by a tool")
club = save(kind="item",name="Club music",category="Business service",reason="Members listen to music")
for a,name,b in ((box,"runs-on",host),(player,"runs-on",box),(club,"depends-on",player)):
    save(kind="relation",subject=a,name=name,target=b)
listed = call("GET","/inventory")["item"]; assert {"No location","No purpose"} <= set(listed[host]["lacks"]) and "No purpose" not in listed[box]["lacks"], "the filter of the list"
assert missing(host) == ["purpose","owner","place","copy"] and missing(box) == ["owner","stands","copy"]
assert next(r for r in call("GET","/inventory/missing/"+box) if r["what"] == "stands")["item"] == host, "leads to the machine that carries it"
# A program stands nowhere and is copied with its machine. A service has no copy.
assert missing(player) == ["purpose","owner"] and missing(club) == ["owner"]
assert missing(host,by="Altair") == [] and call("GET","/inventory/missing/nothing",code=404)

# Each answer closes its line.
hall = save(kind="place",name="Hall")
save(kind="item",ref=host,name="Dome computer",category="Host",reason="Opens and turns the dome",place=hall,fields=dict(address="192.0.2.9",serial="DX-1",processor="Eight cores"))
assert missing(host) == ["owner","copy"]
robin = call("POST","/directory",dict(kind="user",name="Robin"))["id"]
call("POST","/graph/records",dict(type="relationship",name="accountable for",source="directory:"+robin,target="item:"+host,evidence="Agreed",authority="Club",origin="declared"))
assert missing(host) == ["copy"]
save(kind="item",action="life",ref=host,life="retired",anyway=True)
assert missing(host) == []

save(kind="item",action="life",ref=host,life="active",reason="Back"); assert "stands" not in missing(box)

# An assistant reads the leading facts first, too.
with connect() as db:
    assert [f["name"] for f in agent_read.item(db,tenant,host)["facts"]] == ["address","processor","serial"]
print("PASS the leading facts of a class, and what is still missing")
