"""An invented observatory. What runs on something stands where that stands. It is written down once and right after every move."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({"chair":dict(tenant=tenant,token=login,role="administrator")}))
import inventory
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200):
    r = web.request(method,path,auth=("chair",login),json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(code=200, **body):
    return call("POST","/inventory",dict(dict(reason="Checked",revision=call("GET","/inventory")["revision"]),**body),code).get("ref")


def link(a, name, b, **more):
    save(kind="relation",subject=a,name=name,target=b,**more)


def item(name, category="Virtual machine", place="", **more):
    return save(kind="item",name=name,category=category,place=place,**more)


def at(ref):
    """Where it stands, from what that is known, and what is recorded on it."""
    i = call("GET","/inventory")["item"][ref]
    return i["place"], i["through"], i["placed"]


def stored(ref):
    with connect() as db:
        return db.execute("SELECT body->>'place' AS place FROM inventory_revision WHERE tenant=%s AND kind='item' AND ref=%s ORDER BY revision DESC LIMIT 1",(tenant,ref)).fetchone()["place"]


dome, harbour, garden = (save(kind="place",name=n,parent="") for n in ("Dome","Harbour house","Garden"))
club, other = item("Dome computer","Host",dome), item("Harbour computer","Host",harbour)
# The machine was recorded with a copy of the location before anybody said what it runs on.
guest, player = item("Star clock",place=harbour), item("Star player","Application instance")
link(guest,"runs on",club); link(player,"runs on",guest)
assert at(guest) == (dome,club,harbour) and at(player) == (dome,guest,""), "through two steps, and an old copy says nothing"

# Saving never writes a copy, and clears one that is there. Another location belongs to the host.
item("Star clock",place=dome,ref=guest); assert stored(guest) == "" and at(guest) == (dome,club,"")
item("Star clock",place=garden,ref=guest,code=422); item("Star clock",ref=guest); assert stored(guest) == ""
assert stored(item("Star clock 2",ref=guest,place=dome)) == "" and at(club) == (dome,"",dome)

# After a move everything on it is right without another entry.
link(guest,"runs on",club,action="undo"); assert at(guest) == ("","","") == at(player)
link(guest,"runs on",other); assert at(guest) == (harbour,other,"") and at(player)[0] == harbour
# Two hosts in two places: nobody claims one of them, and a person can say it.
link(guest,"runs on",club); assert at(guest) == ("","","")
item("Star clock 2",ref=guest,place=garden); assert at(guest) == (garden,"",garden) == (at(player)[0],"",garden)
link(guest,"runs on",other,action="undo"); assert at(guest) == (dome,club,garden)

# A part stands where the whole stands, unless somebody said something else about it.
eye, rain = item("Sky eye","Hardware component"), item("Rain sensor","Hardware component",garden)
link(eye,"part of",club); link(rain,"part of",club); assert at(eye) == (dome,club,"") and at(rain) == (garden,"",garden)
item("Sky eye","Hardware component",dome,ref=eye); assert stored(eye) == ""
item("Sky eye","Hardware component",harbour,ref=eye); assert at(eye) == (harbour,"",harbour)
item("Sky eye","Hardware component","",ref=eye); assert at(eye) == (dome,club,"")

# A circle ends, a retired host counts no more, and a change of state copies nothing.
state = dict(item={k:dict(place="") for k in "abc"},relation={n:dict(active=True,name="runs-on",subject=s,target=t) for n,(s,t) in enumerate(("ab","bc","ca"))})
inventory.stands(state); assert {i["place"] for i in state["item"].values()} == {""}
state["item"]["b"]["place"] = "x"; inventory.stands(state); assert state["item"]["a"]["place"] == "x"
save(kind="item",ref=player,action="care",care=dict(use="test")); assert stored(player) == ""
save(kind="item",ref=guest,action="life",life="planned"); assert at(guest) == (dome,club,garden), "what was recorded stays until it is saved"
item("Star clock 2",ref=guest)

# A backup beside the original is noticed, although neither of the two machines has a location of its own.
box = item("Storage box","Storage system",dome); store, vault = item("Backup server"), item("Second server")
link(store,"runs on",box); link(vault,"runs on",other)
plan = lambda target:call("POST","/backups",dict(what="machine",hours=24,reason="Set up by the club",target=guest,store=target))["record"]
said = lambda:" ".join(s["text"] for s in call("GET","/backups/item/"+guest)["said"])
plan(store); assert "same place" in said(), said()
plan(vault); assert "same place" not in said(), said()

# An export says it once, and the library of a location has what is about its machines.
out = call("POST","/knowledge/exchange",dict(profile="export",namespace="https://example.org/club")); rows = {i["id"]:i for i in out["items"]}
assert rows[club]["location"] == dome and not [k for k in (guest,player,store,eye) if "location" in rows[k]]
print("PASS a location is written down once, and what runs there or is part of it inherits it")
