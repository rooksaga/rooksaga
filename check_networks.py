"""An invented observatory with two houses. The address of a device says in which one it stands, if its network has a location."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in (("chair","administrator"),("guest","reader"))}))
from api import app

web = TestClient(app)


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(**body):
    return call("POST","/inventory",dict(dict(kind="item",reason="Checked by the club"),**body,revision=call("GET","/inventory")["revision"])).get("ref")


def device(name, address, place="", category="Host"):
    return save(name=name,category=category,place=place,fields=dict(address=address) if address else {})


where = lambda by="chair":{r["name"]:r for r in call("GET","/inventory/where",by=by)["places"]}
line = lambda ref:next((r for r in call("GET","/inventory/missing/"+ref) if r["what"] == "place"),None)
item = lambda ref:call("GET","/inventory")["item"][ref]
say = lambda *rows,code=200,by="chair",**v:call("POST","/inventory/where",dict(items={r["item"]:r["mark"] for r in rows},**v),code,by)

land = save(kind="place",name="Land"); hill, lake = save(kind="place",name="Hill",parent=land), save(kind="place",name="Lake",parent=land); dome = save(kind="place",name="Dome",parent=hill)
net = lambda name,text,place="":save(name=name,category="Network segment",place=place,fields=dict(address_range=text))
north, south, wide = net("north net","192.0.2.0/25",hill), net("south net","198.51.100.0/24",lake), net("wide net","203.0.113.0/24")

# A new device gets the location of the one network that its address fits, as a suggestion. Nothing is saved by itself.
camera = device("Camera","192.0.2.7"); assert item(camera)["place"] == "" and "north net" in line(camera)["says"] and "Hill" in line(camera)["says"]
r = where()["Camera"]; assert (r["kind"],r["place"]) == ("new",hill) and list(where()) == ["Camera"] and where("guest") == {}
say(r,code=403,by="guest"); say(dict(r,mark="0"*64),code=409); say(r,code=409,answer="right"); assert item(camera)["place"] == ""
before = item(camera); assert say(r) == dict(saved=1); now = item(camera); assert now["place"] == hill and line(camera) is None and where() == {}
assert (now["reason"],now["fields"],now["category"]) == (before["reason"],before["fields"],before["category"]); say(r,code=409)

# No location at the network, an address that fits two networks, an address outside of all, or none: nothing is guessed.
small = net("small net","198.51.100.0/28",lake)
for name,address in (("Radio","203.0.113.5"),("Clock","198.51.100.3"),("Far lamp","233.252.0.9"),("Quiet box",""),("Named box","box.example.org")):
    ref = device(name,address); assert "network" not in line(ref)["says"], name
assert where() == {}

# Recorded somewhere else: one line names both, and a person decides. A room of the same house is no contradiction.
inside = device("Dome computer","192.0.2.8",dome); assert line(inside) is None
lamp = device("Lamp","198.51.100.99",hill); said = line(lamp); assert all(w in said["says"] for w in ("Hill","south net","Lake")) and said["where"]["kind"] == "other"
say(where()["Lamp"],answer="right"); assert line(lamp) is None and where() == {} and item(lamp)["place"] == hill, "it does not come back"
i = item(lamp); save(ref=lamp,name="Lamp",category=i["category"],place=dome,fields=i["fields"]); assert line(lamp), "another place is a new question"
say(where()["Lamp"]); assert item(lamp)["place"] == lake and line(lamp) is None

# What runs on a host stands where the host stands. The question belongs to the host.
guest = device("Guest","198.51.100.50",category="Virtual machine"); save(kind="relation",subject=guest,name="runs on",target=inside); assert item(guest)["through"] == inside and line(guest) is None and where() == {}
# Several at once: all of them or none.
a, b = device("Mast","192.0.2.20"), device("Pump","198.51.100.60"); rows = where(); say(rows["Mast"],dict(rows["Pump"],mark="x"),code=409); assert item(a)["place"] == item(b)["place"] == ""
assert say(*rows.values()) == dict(saved=2) and (item(a)["place"],item(b)["place"]) == (hill,lake)
print("PASS a network with one location tells where its devices stand, and a person decides")
