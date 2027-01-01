"""One invented gallery. Every client must get this same answer about a failure."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:nobody", APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({"guide":dict(tenant=tenant,token=token,role="administrator"),
                                       "visitor":dict(tenant=tenant,token=token,role="reader"),
                                       "guest":dict(tenant="other-"+tenant,token=token,role="administrator")}))
from core import extensions, impact
from api import app, connect
from core import inventory
client = TestClient(app)
client.auth = ("guide",token)


def save(kind, expected=200, **values):
    revision = client.get("/inventory").json()["revision"]
    response = client.post("/inventory",headers={"X-Rooksaga":"1"},json=dict(revision=revision,kind=kind,reason="Checked",**values))
    assert response.status_code == expected, response.text
    return response.json().get("ref")


def item(name, category):
    return save("item",name=name,category=category)


def link(subject, name, target, **values):
    return save("relation",subject=subject,name=name,target=target,**values)


def ask(ref):
    response = client.get("/inventory/impact/"+ref)
    assert response.status_code == 200, response.text
    return response.json()


def names(rows):
    return [row["name"] for row in rows]


host, machine = item("Rack host","Host"), item("Gallery machine","Virtual machine")
album, booking = item("Star album","Technical service"), item("Booking","Technical service")
watcher, proxy, helper = item("Watcher","Application instance"), item("Front door","Application instance"), item("Helper","Application instance")
segment, lonely, old = item("Dome network","Network segment"), item("Spare host","Host"), item("Old album","Technical service")
link(machine,"runs on",host)
link(album,"depends on",machine)
link(booking,"depends on",album)
link(album,"depends on",booking)  # a circle
link(old,"depends on",machine)
link(watcher,"monitors",machine)
link(helper,"supports",album)
link(proxy,"routes to",album)
gone = link(lonely,"depends on",host)
link(lonely,"depends on",host,action="undo")
link(host,"part of",segment)
save("item",action="life",ref=old,life="retired",anyway=True)

answer = ask(host)
assert answer["status"] == "affected" and names(answer["affected"]) == ["Gallery machine","Star album","Booking"]
assert [step["name"] for step in answer["affected"][2]["path"]] == ["runs-on","depends-on","depends-on"]
assert all(step["revision"] and step["link"] for row in answer["affected"] for step in row["path"])
assert names(answer["unclear"]) == ["Dome network","Front door"] or names(answer["unclear"]) == ["Front door","Dome network"]
assert ask(host) == answer
assert names(ask(album)["affected"]) == ["Booking"]
# Planned and not in use yet: it is named, and it changes no answer about today. Its connections are recorded already.
box, notes = item("Cellar box","Host"), item("Star notes","Technical service")
before = {k:ask(k) for k in (host,album,booking,machine)}; dots_ = {r["item"]:r["stops"] for l in client.get("/inventory/landscape").json()["layers"] for r in l["rows"]}
for ref in (box,notes): save("item",action="life",ref=ref,life="planned")
link(album,"depends on",box); link(notes,"depends on",machine)
same = lambda a,b:all(a[k] == b[k] for k in ("status","note","affected","unclear"))
assert all(same(ask(k),v) for k,v in before.items() if k not in (host,machine)) and names(ask(machine)["affected"]) == names(before[machine]["affected"]), ask(machine)
assert ask(machine)["later_note"] == ask(host)["later_note"] == "Planned, not in use yet: Star notes." and not ask(album)["later_note"]
said = ask(box); assert said["status"] == "planned" and said["affected"] == [] and "nothing stops with it today" in said["note"] and names(said["later"]) == ["Star album","Booking"], said
assert said["later_note"] == "Once it is in use, it is needed by Star album, Booking."
def rows(ref, way): return {x["name"]:x["effect"] for l in client.get(f"/inventory/layers/{ref}?way={way}").json()["layers"] for x in l["rows"]}
assert rows(album,"needs")["Cellar box"] == "later" and rows(album,"needs")["Rack host"] == "yes" and rows(machine,"affects")["Star notes"] == "later" and rows(notes,"needs")["Rack host"] == "yes"
assert client.get(f"/inventory/layers/{album}?way=needs").json()["later"] == "Planned, not in use yet: Cellar box."
now = {r["item"]:r["stops"] for l in client.get("/inventory/landscape").json()["layers"] for r in l["rows"]}; assert {k:now[k] for k in dots_} == dots_ and now[box] == 0
# The restart page, a planned outage and an assistant say the same.
if "restart" in extensions.features():
    r = client.get("/restart/"+box).json(); assert r["services"] == [] and r["now"]["verdict"] == "yes" and "planned and not in use yet" in r["later"] and "Star album" in r["later"], r
    r = client.get("/restart/"+host).json(); assert {s["name"] for s in r["services"]} == {"Star album","Booking"} and r["later"] == "Planned, not in use yet: Star notes.", r
from core import hours, planned
from datetime import datetime, timedelta, timezone
with connect() as db:
    state = inventory.snapshot(db,tenant); inventory.resolve(state); who = planned.told(db,tenant,state)
start = datetime.now(timezone.utc); touched = planned.effect(state,[box],start,start+timedelta(hours=1),who)
assert touched["services"] == [] and touched["later"] == "Planned, not in use yet: Cellar box." and box not in hours.needed(state,album) and machine in hours.needed(state,notes), touched
from agent_read import item as read
with connect() as db: found = read(db,tenant,box)["if_it_fails"]
assert found["affected"] == [] and "Star album" in found["planned"], found
# In use now: from this moment it counts like everything else.
save("item",action="life",ref=box,life="active"); assert names(ask(box)["affected"]) == ["Star album","Booking"] and not ask(box)["later"] and rows(album,"needs")["Cellar box"] == "yes"
for ref in (box,notes): save("item",action="life",ref=ref,life="retired",anyway=True)

# The same links in layers, in both directions. Every record appears once, and help is not mistaken for a need.
def around(ref, way, code=200):
    r = client.get(f"/inventory/layers/{ref}?way={way}"); assert r.status_code == code, r.text
    return {l["name"]:[(x["name"],x["effect"]) for x in l["rows"]] for l in r.json()["layers"]} if code == 200 else None
assert around(booking,"needs") == {"Technical services":[("Star album","yes")],"Applications":[("Front door","unclear")],"Virtual machines":[("Gallery machine","yes")],"Machines":[("Rack host","yes")]}, around(booking,"needs")
# What is only part of a needed machine, or a group that a needed CI belongs to, is named and not drawn. On its own map it stands.
aside = lambda ref,way="needs":[(x["name"],x["part"],x["whole"]) for x in client.get(f"/inventory/layers/{ref}?way={way}").json()["left"]]
flat = lambda ref:{n for rows in around(ref,"needs").values() for n,_ in rows}
card, prints, first, second = item("Drawing card","Hardware component"), item("Print shop","Technical service"), item("Print shop north","Technical service"), item("Print shop south","Technical service")
link(card,"part of",host); link(first,"part of",prints); link(second,"part of",prints)
poster = item("Poster","Business service"); link(poster,"depends on",prints); link(poster,"depends on",machine)
assert aside(booking) == [("Dome network","Rack host","Dome network"),("Drawing card","Drawing card","Rack host")] and aside(booking,"affects") == [], aside(booking)
assert {"Print shop north","Print shop south"} <= flat(poster) and "Drawing card" not in flat(poster), "one of several members can do the work"
assert {"Drawing card","Dome network"} <= flat(host) and aside(host) == [], "its own map shows everything"
# A pool lies in its device, so it stops with it, and so does what lies on it. The other way round nothing is said, and a pool that is not needed is named and not drawn.
box, pool, spare, files = item("Store","Storage system"), item("Fast pool","Storage pool"), item("Spare pool","Storage pool"), item("Star files","Data set")
link(pool,"part of",box); link(spare,"part of",box); link(files,"stored on",pool); shown = item("Exhibition","Business service"); link(shown,"depends on",files)
assert sorted(names(ask(box)["affected"])) == ["Exhibition","Fast pool","Spare pool","Star files"] and not ask(box)["unclear"], ask(box)
assert sorted(names(ask(pool)["affected"])) == ["Exhibition","Star files"] and names(ask(pool)["unclear"]) == [], ask(pool)
assert {"Fast pool","Store"} <= flat(shown) and "Spare pool" not in flat(shown) and aside(shown) == [("Spare pool","Spare pool","Store")], (flat(shown),aside(shown))
for x in (shown,files,pool,spare,box): save("item",action="life",ref=x,life="retired",anyway=True)
wall = item("Wall","Business service"); link(wall,"depends on",first); assert "Print shop" not in flat(wall) and aside(wall) == [("Print shop","Print shop north","Print shop")]
draw = link(poster,"depends on",card); assert "Drawing card" in flat(poster) and "Drawing card" not in {x[0] for x in aside(poster)}, "what is needed is drawn"
for x in (card,prints,first,second,poster,wall): save("item",action="life",ref=x,life="retired",anyway=True)
assert aside(booking) == [("Dome network","Rack host","Dome network")], "what is retired is not named"

assert ("Helper","no") in around(album,"needs")["Applications"] and around(helper,"affects") == {"Technical services":[("Star album","no")]}
assert around(host,"affects") == {"Technical services":[("Star album","yes"),("Booking","yes")],"Applications":[("Front door","unclear")],"Virtual machines":[("Gallery machine","yes")],"Network":[("Dome network","unclear")]}
path = next(x for l in client.get(f"/inventory/layers/{booking}?way=needs").json()["layers"] for x in l["rows"] if x["name"] == "Rack host")["path"]
assert [s["label"] for s in path] == ["depends on","depends on","runs on"]
assert "not proof" in client.get(f"/inventory/layers/{lonely}?way=needs").json()["note"] and around(lonely,"needs") == {}
every = client.get("/inventory/landscape").json()["layers"]; boxes = {r["name"]:r for l in every for r in l["rows"]}
assert [l["name"] for l in every] == [n for n in impact.ORDER if n in {l["name"] for l in every}] and len(boxes) == sum(len(l["rows"]) for l in every) and "Old album" not in boxes
where = {r["name"]:l["name"] for l in every for r in l["rows"]}; assert where["Gallery machine"] == "Virtual machines" and where["Rack host"] == "Machines" and where["Star album"] == "Technical services", where
assert all(r["stops"] == len(ask(r["item"])["affected"]) for r in boxes.values()) and boxes["Rack host"]["stops"] == 3 and not boxes["Rack host"].get("outages")
around(host,"sideways",422); around("unknown","needs",404)
# Where people open something stands with the application, written the way people know it. What no tool sees any more is left out.
from core import dots
opens = dots.opened(dict(item={"a":dict(fields=dict(web_addresses="b.example.org, xn--mne-ula.example.org")),"b":dict(fields={})}),
                    {"a":[dict(attribute="web_addresses",value=v,state=s) for v,s in (("b.example.org","seen"),("a.example.org","seen"),("old.example.org","unseen"))]+[dict(attribute="domains",value="c.example.org",state="seen")]})
assert opens == {"a":["a.example.org","b.example.org","måne.example.org"]}, opens
save("item",ref=proxy,name="Front door",category="Application instance",fields=dict(web_addresses="door.example.org"))
assert next(r for l in client.get("/inventory/landscape").json()["layers"] for r in l["rows"] if r["name"] == "Front door")["opens"] == ["door.example.org"]
assert next(r for l in client.get(f"/inventory/layers/{album}?way=needs").json()["layers"] for r in l["rows"] if r["name"] == "Gallery machine")["opens"] == [] and client.get(f"/inventory/layers/{proxy}?way=needs").json()["opens"] == ["door.example.org"]
# The way of the visitors goes to its beginning: the proxy in front of the machine, and the content network in front of that.
net, edge = item("Outer net","Technical service"), item("Outer gate","Application instance")
link(net,"routes to",proxy); link(edge,"routes to",net)
front = lambda ref:{n for rows in around(ref,"needs").values() for n,e in rows if e == "unclear"} & {"Front door","Outer net","Outer gate"}
assert front(booking) == {"Front door","Outer net","Outer gate"} and front(proxy) == {"Outer net","Outer gate"} and front(net) == {"Front door","Outer gate"} and not front(host), (front(booking),front(proxy),front(net),front(host))
path = next(x for l in client.get(f"/inventory/layers/{booking}?way=needs").json()["layers"] for x in l["rows"] if x["name"] == "Outer net")["path"]
assert [s["label"] for s in path] == ["depends on","routes to","routes to"]
with connect() as db:
    state = inventory.snapshot(db,tenant)
shown = lambda ref,alone:{r["name"] for l in impact.layers(state,ref,"needs",alone=alone)["layers"] for r in l["rows"]}
assert "Outer net" not in shown(booking,{album,booking}) and "Front door" in shown(booking,{album}) and "Outer net" in shown(proxy,{proxy}), "a CI whose names lead past the network does not show it"
link(proxy,"routes to",net); assert front(booking) >= {"Front door","Outer net"}, "a circle has an end"
link(proxy,"routes to",net,action="undo"); save("item",action="life",ref=net,life="retired",anyway=True); assert front(booking) == {"Front door"}
# What a needed proxy passes on to others is not part of the chain. Around the proxy itself it is.
door = item("Open door","Business service"); link(door,"depends on",proxy)
seen = lambda ref:{n for rows in around(ref,"needs").values() for n,_ in rows}
assert "Front door" in seen(door) and not seen(door) & {"Star album","Booking"} and "Star album" in seen(proxy), (seen(door),seen(proxy))
save("item",action="life",ref=door,life="retired",anyway=True)
# Which port a CI is plugged into. A link without a port says nothing, and neither does one to a retired device.
row = lambda life="active":dict(name="Switch",life=dict(state=life))
cable = lambda a,b,*ports,active=True:dict(subject=a,target=b,active=active,name="depends-on",ports=list(ports))
wires = dict(item=dict(a=row(),b=row(),s=row(),old=row("retired")),relation=dict(enumerate([cable("a","s",12,3),cable("b","s"),cable("b","old",4),cable("b","s",9,active=False)])))
assert impact.plugged(wires) == {"a":[dict(item="s",name="Switch",ports=[3,12])]}, impact.plugged(wires)
import public_names
ways = [dict(name=n,item=i,cdn=c) for n,i,c in (("a.example.org","a","yes"),("b.example.org","a","no"),("c.example.org","b","no"),("d.example.org","c",""),("xn--mne-ula.example.org","a","yes"))]
assert public_names.alone(ways) == {"b"} and public_names.through({"x":["https://a.example.org/start","b.example.org","måne.example.org"],"y":["c.example.org"]},ways) == {"x":["https://a.example.org/start","måne.example.org"]}
# The articles about a CI stand on its box, the overdue ones first. What applies to a whole class, a draft and rules for assistants are not counted.
from datetime import date, timedelta
def article(title, when, status="published", kind="item", ref=None, **values):
    r = client.post("/knowledge/articles",headers={"X-Rooksaga":"1"},json=dict(revision=0,status=status,title=title,markdown="Open the dome first.",steward=str(who),links=[dict(kind=kind,ref=ref or lonely)],review_on=str(date.today()+timedelta(days=when)),**values))
    assert r.status_code == 200, r.text
who = client.post("/directory",headers={"X-Rooksaga":"1"},json=dict(kind="user",name="Vega")).json()["id"]
article("Later",90); article("Sooner",20); article("Not ready",5,status="draft"); article("Every host",5,kind="class",ref="Host")
told = lambda:next(r["articles"] for l in client.get("/inventory/landscape").json()["layers"] for r in l["rows"] if r["item"] == lonely)
assert [(a["title"],a["overdue"]) for a in told()] == [("Sooner",False),("Later",False)] and client.get(f"/inventory/layers/{lonely}?way=needs").json()["articles"] == told(), told()
import quality
late = dict(article="a",title="Old",review_on=date(2001,1,1),overdue=True,expired=False,links=[dict(kind="item",ref="x")],scope=None,type="article")
class Rows:
    def execute(self,*_): return self
    def fetchall(self): return [late|dict(article="b",title="New",review_on=date(2001,1,2),overdue=False),late|dict(article="c",title="No date",review_on=None,overdue=False),late|dict(article="d",title="Rule",type="rules"),late]
assert [a["title"] for a in quality.explaining(Rows(),"t",{})["x"]] == ["Old","New","No date"]
# Nothing here may sound like permission to switch something off.
assert ask(lonely)["status"] == "none recorded" and "not proof" in ask(lonely)["note"] and not ask(lonely)["affected"]
network = ask(segment)
assert network["status"] == "not modelled" and not network["affected"] and names(network["unclear"]) == ["Rack host"]
child = save("class",name="Guest network",parent="Network segment")
assert ask(item("Visitor network",child))["status"] == "not modelled"
assert ask(old)["status"] == "retired" and not ask(old)["affected"]
link(watcher,"x-reads-from",lonely)
assert names(ask(lonely)["unclear"]) == ["Watcher"]
planned = save("item",name="New album",category="Technical service",life="planned")
link(planned,"depends on",lonely)
assert not ask(lonely)["affected"] and ask(lonely)["later"][0]["state"] == "planned" and ask(lonely)["later_note"] == "Planned, not in use yet: New album."

# One location of the map: what is there, and what it needs from elsewhere. A service is where the things are that it needs.
hill = save("place",name="Hill"); dome = save("place",name="Dome",parent=hill); cellar = save("place",name="Cellar")
def at(name, category, place=""):
    return save("item",name=name,category=category,place=place)
def shown(place):
    d = client.get("/inventory/landscape",params=dict(place=place)).json()
    return d, {r["name"]:r["away"] for l in d["layers"] for r in l["rows"]}
lens, tape, post, forgotten = at("Lens box","Host",dome), at("Tape box","Host",cellar), at("Pigeon mail","Technical service","outside"), at("Lost box","Host")
stars, letters, app_ = item("Star show","Business service"), item("Letters","Business service"), item("Star player","Application instance")
link(app_,"runs on",lens); link(app_,"depends on",tape); link(app_,"depends on",post); link(stars,"depends on",app_); link(letters,"depends on",post)
state = client.get("/inventory").json(); where = {k:state["item"][k]["where"] for k in (app_,stars,letters,post,forgotten)}
assert where == {app_:[dome],stars:[dome],letters:["outside"],post:["outside"],forgotten:[]}, where
d, rows = shown(hill); assert rows["Lens box"] is rows["Star player"] is rows["Star show"] is False and rows["Tape box"] is rows["Pigeon mail"] is True and not {"Letters","Lost box"} & set(rows), rows
assert all(not any(a["away"] and not b["away"] for a,b in zip(l["rows"],l["rows"][1:])) for l in d["layers"]), "what is needed from elsewhere stands last"
places = {p["id"]:p for p in d["places"]}; assert places[hill]["n"] == places[dome]["n"] == 3 and places[dome]["name"] == "Hill / Dome" and places[cellar]["n"] == 1 and places["outside"]["n"] == 2 and d["places"][-1]["name"] == "Location missing"
_, rows = shown("outside"); assert rows == {"Pigeon mail":False,"Letters":False}, rows
_, rows = shown("missing"); assert rows["Lost box"] is False and not any(rows.values()) and not {"Letters","Pigeon mail","Star show"} & set(rows) and len(rows) == places["missing"]["n"], rows
d, rows = shown("gone"); assert d["place"] == "" and not any(rows.values()) and {"Lost box","Lens box","Letters"} <= set(rows)
boxes = {r["name"]:r["at"] for l in d["layers"] for r in l["rows"]}; assert (boxes["Lens box"],boxes["Star show"],boxes["Letters"],boxes["Lost box"]) == ("Dome","Dome","Outside","")
chain = client.get("/inventory/layers/"+stars,params=dict(way="needs",place=dome)).json(); assert chain["place"] == dome and {r["name"]:r["away"] for l in chain["layers"] for r in l["rows"]} == {"Star player":False,"Lens box":False,"Tape box":True,"Pigeon mail":True}
# “Outside” is built in. Nobody renames it, and nothing lies inside of it.
save("place",422,ref="outside",name="Abroad"); save("place",422,name="Far away",parent="outside")

client.auth = ("visitor",token)
assert ask(host)["affected"] == answer["affected"]
client.auth = ("guest",token)
assert client.get("/inventory/impact/"+host).status_code == client.get("/inventory/impact/unknown").status_code == 404
around(host,"needs",404)
client.auth = None
assert client.get("/inventory/impact/"+host).status_code == 401
print("PASS impact is calculated once and never calls an unknown safe")
