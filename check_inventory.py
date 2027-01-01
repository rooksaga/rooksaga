"""Run only with an isolated migrated test database."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from apps.node64.records import normalize

tenant = uuid4().hex
token = uuid4().hex
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:guide", APP_STORE_TENANT=tenant,
                  NODE64_URL="https://observatory.invalid", OPENROUTER_API_KEY=uuid4().hex,
                  ACCOUNTS=json.dumps({n:{"tenant":tenant if n!="guest" else "other","token":token,"role":"reviewer"}
                                      for n in ("guide","guest","viewer")}))
from api import app
client = TestClient(app)
client.auth = ("guide",token)
headers = {"X-Rooksaga":"1"}


def state():
    return client.get("/inventory").json()


def post(path, body, expected=200):
    response = client.post(path, headers=headers,json=body)
    assert response.status_code == expected, (path, response.status_code)
    return response.json()


def save(kind, expected=200, **values):
    return post("/inventory",dict(revision=state()["revision"],kind=kind,**values),expected).get("ref")


# Only discovery gets invented records. For the reading that connects the dots, the server is not there, so nothing changes these lists.
patch("apps.node64.dots",side_effect=OSError()).start()
site = save("place", name="Observatory")
room = save("place", name="Dome",parent=site)
save("place",422,name="Observatory",parent=room,ref=site)
category = save("class",name="Telescope controller",parent="Host")
child = save("class",name="Camera controller",parent=category)
save("class",422,name="Loop",parent=child,ref=category)
host = save("item",name="Moon",category=child,place=room,reason="Controls the camera",
            fields={"address":"192.0.2.1"})
service = save("item",name="Stargazing",category="Technical service",reason="View the sky")
edge = save("relation",subject=service,name="depends on",target=host,reason="Camera connection")
assert state()["relation"][edge]["active"]
save("relation",subject=service,name="depends on",target=host,reason="Correction",action="undo")
assert not state()["relation"][edge]["active"]
post("/inventory",{"kind":"item","revision":0},409)
client.auth = ("guest",token)
assert not state()["item"]
assert client.get("/inventory/history/item/"+host).json()==[]
client.auth = ("viewer",token)
save("place",403,name="Denied")
post("/inventory/discover",{},403)
client.auth = ("guide",token)
post("/inventory/discover",{},422)
post("/apps/node64/install",{"revision":0})
revision = next(a["revision"] for a in client.get("/apps").json()["apps"] if a["id"]=="node64")
post("/apps/node64/enable",{"revision":revision})
origin = os.environ["NODE64_URL"]
rows = list(normalize("monitor64_overview",{"hosts":[{"id":"7","name":"Moon","address":"192.0.2.2",
                                                     "group":"Sky","unreach":"excluded"}]},origin))
assert "unreach" not in rows[0]["fields"]
routes = list(normalize("proxy_hosts",{"hosts":[{"id":7,"names":["moon.invalid"],"target":"https://moon.invalid:443/path?q=x"}]},origin))
with patch("apps.node64.discover",return_value=(routes+rows,{"proxy_hosts":"1","monitor64_overview":"1"})):
    result=post("/inventory/discover",{})
    site=result["websites"]["candidates"][0]
    assert site["name"]=="moon.invalid" and site["routes"][0]["port"]==443
    stored=client.get("/inventory/findings").json()["sources"][0]["websites"]
    assert stored["waiting"] and stored["candidates"]==[], "a web name waits for nobody"
assert routes[0]["fields"]["port"]==443 and rows[0]["ref"]!=routes[0]["ref"]
assert not list(normalize("dns64_config",{"records":[{"type":"TXT"}]},origin))
save("mapping",ref="hosts",category=child,place=room,fields={"group":"team"})
with patch("apps.node64.discover",return_value=(rows,{})):
    before=state()["revision"]
    p=post("/inventory/discover",{})["rows"][0]
    assert p["matches"]==[host] and p["place"]==room and state()["revision"]==before
    link=dict(ref=p["ref"],target=host,action="link",reason="Reviewed camera label")
    save("link",409,proof="stale",**link)
    save("link",proof=p["proof"],**link)
    assert post("/inventory/discover",{})["rows"][0]["unchanged"]
    values=state()["item"][host]["resolved"]
    assert values["address"]["conflict"] and values["address"]["value"]=="192.0.2.1"
    assert values["team"]["value"]=="Sky" and values["team"]["provisional"]
    save("policy",name="address",category="Host",target="Node64 / Monitor64")
    assert state()["item"][host]["resolved"]["address"]["value"]=="192.0.2.2"
    save("link",ref=p["ref"],action="undo")
    assert "team" not in state()["item"][host]["resolved"]
    assert len(client.get("/inventory/history/link/"+p["ref"]).json())==2
post("/inventory/service/"+service,{},422)
with patch("core.inventory.current",return_value={"enabled":True,"settings":{}}), patch("core.textmodel.current",return_value={"enabled":True,"settings":{}}), patch("apps.openrouter.generate",return_value="What needs power?") as ask:
    assert post("/inventory/service/"+service,{})["suggestion"]
    assert "Moon" not in ask.call_args.args[1] and "Stargazing" not in ask.call_args.args[1]
print("PASS inventory")

reference = state()
assert set(reference["relations"]) == {"depends on", "runs on", "supports", "routes to", "monitors", "part of", "stored on"}
builtin = [row for row in reference["class"].values() if "revision" not in row]
assert len(builtin)==27
for entry in [r["guide"] for r in builtin] + list(reference["relations"].values()):
    assert len(entry)==3 and all(value.strip() for value in entry)
description = ["Observatory equipment", "Use for optical equipment", "A guide telescope"]
custom = save("class",name="Optics",guide=description)
assert state()["class"][custom]["guide"]==description
save("class",422,name="Missing example",guide=["a","b"," "])
save("class",name="Club optics",ref=custom)
assert state()["class"][custom]["guide"]==description

# Node64 cannot create a machine or overwrite another feeder's fields.
save("mapping",ref="hosts",category="Host",fields={})
stars=list(normalize("monitor64_overview",{"hosts":[
    {"id":"88","name":"Nebula","group":"Observers","address":"192.0.2.88"}]},origin))
status={"monitor64_overview":"1"}
with patch("apps.node64.discover",return_value=(stars,status)):
    ref=stars[0]["ref"]
    def simulation():
        return post("/inventory/discover",{})
    first=simulation()
    assert first["plan"][ref][0]=="review"
    save("link",ref=ref,action="create",proof=first["rows"][0]["proof"],reason="Club telescope")
    stars[0]["fields"]["group"]="Stargazers"
    assert simulation()["plan"][ref][0]=="review"
    save("policy",name="group",category="Host",target="Node64 / Monitor64")
    status["monitor64_overview"]="1 (partial)"
    assert simulation()["plan"][ref][0]=="review"
    status["monitor64_overview"]="1"
    result=simulation()
    assert result["plan"][ref][0]=="refresh"
    assert post("/inventory/apply-discovery",dict(provider="node64",proof=result["batch"],
                reason="Reviewed telescope group"))["applied"]==1
    assert simulation()["plan"][ref][0]=="unchanged"
    stars[0]["fields"]["address"]="192.0.2.89"
    assert simulation()["plan"][ref][0]=="review"
print("PASS Node64 batch authority")

# An item can be retired and restored. Nothing is deleted.
gallery = save("item",name="Gallery machine",category="Virtual machine",reason="Shows star photos",fields={"address":"192.0.2.50"})
rack = save("item",name="Rack host",category="Host",reason="Carries the gallery")
album = save("item",name="Star album",category="Technical service",reason="Share photos")
runs = save("relation",subject=gallery,name="runs on",target=rack,reason="Placement checked")
needs = save("relation",subject=album,name="depends on",target=gallery,reason="Photos come from here")
def life(ref,target,expected=200,**more):
    return save("item",expected,action="life",ref=ref,life=target,**{"anyway":target=="retired","reason":"Replaced after the winter",**more})
life(gallery,"retired",422,reason=" ")
life(gallery,"gone",422)
life(gallery,"active",422)
life("missing","retired",422)
save("item",422,ref=gallery,name="Gallery machine",category="Virtual machine",reason="Sneaky",life="planned")
save("item",422,name="Old",category="Host",reason="Never here",life="retired")
client.auth = ("viewer",token)
life(gallery,"retired",403)
client.auth = ("guide",token)
refused = client.post("/inventory",headers=headers,json=dict(revision=state()["revision"],kind="item",action="life",ref=gallery,life="retired",reason="Old"))
assert refused.status_code==422 and "Star album still depends on it." in refused.text and "on purpose" in refused.text
life(gallery,"retired")
now = state()
assert now["item"][gallery]["life"]=={"state":"retired","reason":"Replaced after the winter","left":["Star album still depends on it."]}
assert now["item"][gallery]["reason"]=="Shows star photos" and now["item"][gallery]["fields"]=={"address":"192.0.2.50"}
for ref in (runs,needs):
    assert not now["relation"][ref]["active"] and now["relation"][ref]["suspended"]
assert not now["relation"][edge]["suspended"], "An undone link is not suspended"
graph = client.get("/graph").json()
assert graph["nodes"]["item:"+gallery]["active"] is False and graph["nodes"]["item:"+rack]["active"] is True
assert not [e for e in graph["edges"] if e["relation"] in ("runs on","depends on") and "item:"+gallery in (e["source"],e["target"])]
assert len(client.get("/inventory/history/item/"+gallery).json())==2
save("relation",422,subject=rack,name="supports",target=gallery,reason="Too late")
# Editing keeps the state. The retired twin is offered as a match, never created again silently.
save("item",ref=gallery,name="Gallery machine",category="Virtual machine",reason="Shows star photos",fields={"address":"192.0.2.50"})
assert state()["item"][gallery]["life"]["state"]=="retired"
twin=list(normalize("monitor64_overview",{"hosts":[{"id":"90","name":"Gallery machine","address":"192.0.2.50","group":"Observers"}]},origin))
with patch("apps.node64.discover",return_value=(twin,{"monitor64_overview":"1"})):
    row=post("/inventory/discover",{})["rows"][0]
    assert row["matches"]==[gallery]
    save("link",ref=row["ref"],target=gallery,action="link",proof=row["proof"],reason="Same machine")
    twin[0]["fields"]["group"]="Stargazers"
    plan=post("/inventory/discover",{})["plan"][row["ref"]]
    assert plan[0]=="review" and "retired" in plan[1]
life(gallery,"active",reason="Needed for one more season")
now = state()
assert now["relation"][runs]["active"] and now["relation"][needs]["active"] and not now["relation"][edge]["active"]
history = client.get("/inventory/history/item/"+gallery).json()
assert [h["body"].get("life",{}).get("state") for h in history]==["active","retired","retired",None]
# A link can be undone while one side is retired. It then stays undone.
life(rack,"retired")
save("relation",subject=gallery,name="runs on",target=rack,reason="Moved away",action="undo")
life(rack,"active")
assert not state()["relation"][runs]["active"]
planned = save("item",name="New dome",category="Host",reason="Arrives in spring",life="planned")
assert state()["item"][planned]["life"]["state"]=="planned"
# Maintenance and Dormant end on a date, and somebody looks again.
from datetime import date, timedelta
def plan(ref):
    return {p["part"]:p["value"] for p in state()["item"][ref]["plan"]}
robin = post("/directory",dict(kind="user",name="Robin"))["id"]
soon = (date.today()+timedelta(days=90)).isoformat()
assert plan(gallery)==dict(runs="yes",updates="yes",monitored="yes",backup="yes")
for wrong in (dict(),dict(until=soon),dict(party=robin),dict(until=date.today().isoformat(),party=robin),dict(until="2999-01-01",party=robin),
              dict(until="spring",party=robin),dict(until=soon,party="nobody")):
    life(gallery,"dormant",422,**wrong)
life(gallery,"active",422); life(rack,"retired",422,until=soon,party=robin); life(gallery,"archived",422,until=soon,party=robin)
life(gallery,"dormant",until=soon,party=robin)
assert state()["item"][gallery]["life"]==dict(state="dormant",reason="Replaced after the winter",until=soon,party=robin)
assert plan(gallery)==dict(runs="no",updates="no",monitored="no",backup="yes")
# Its connections still count, unlike those of a retired item.
assert state()["relation"][needs]["active"] and client.get("/graph").json()["nodes"]["item:"+gallery]["active"]
later = (date.today()+timedelta(days=200)).isoformat()
life(gallery,"dormant",until=later,party=robin,reason="Still winter")
def look(ref,expected=200,use="",unique=False,**exceptions):
    return save("item",expected,action="care",ref=ref,care=dict(use=use,unique=unique,exceptions=exceptions))
look(gallery,422,use="hobby"); look("missing",422); look(gallery,422,updates=dict(value="no",reason=" "))
look(gallery,422,runs=dict(value="yes",reason="x")); look(gallery,422,backup=dict(value="maybe",reason="x"))
look(gallery,use="development")
assert state()["item"][gallery]["life"]["until"]==later and state()["item"][gallery]["fields"]=={"address":"192.0.2.50"}
assert plan(gallery)["backup"]=="optional"
# A cable or a camera holds no data. A person can still say that a copy is needed.
from core import care
assert [care.holds(k) for k in (["Host","Compute"],["Connected device","Compute"],["Network device","Network"],["Business service","Service"])] == [True,False,False,False]
quiet=dict(care=dict(use="production")); assert [next(p["value"] for p in care.plan(i,data=False) if p["part"]=="backup") for i in (quiet,dict(care=dict(unique=True)))] == ["optional","yes"]
life(gallery,"active")
assert "until" not in state()["item"][gallery]["life"]
# Fewer alarms, not less protection. What exists nowhere else is copied.
assert plan(gallery)==dict(runs="yes",updates="yes",monitored="optional",backup="optional")
look(gallery,use="development",unique=True,monitored=dict(value="yes",reason="Shown on Fridays"))
assert plan(gallery)==dict(runs="yes",updates="yes",monitored="yes",backup="yes")
save("item",ref=gallery,name="Gallery machine",category="Virtual machine",reason="Shows star photos",fields={"address":"192.0.2.50"})
life(gallery,"maintenance",422,until=soon,party=robin); life(gallery,"dormant",until=soon,party=robin)
kept = state()["item"][gallery]
assert kept["care"]["exceptions"]["monitored"]["reason"]=="Shown on Fridays" and kept["care"]["unique"]
assert plan(gallery)["monitored"]=="yes" and plan(gallery)["runs"]=="no"
client.auth = ("viewer",token)
life(gallery,"active",403); look(gallery,403)
client.auth = ("guide",token)
life(gallery,"active")
life(planned,"retired"); look(planned,422,use="test")
print("PASS lifecycle and care")

# Relationship names: keys are stored, labels shown, older label rows behave the same.
from types import SimpleNamespace
from api import connect
from apps.kit import digest
from core.inventory import write

dome = save("item",name="Dome computer",category="Host",reason="Runs the club software")
roster = save("item",name="Observer roster",category="Application instance",reason="Lists members")
address = save("item",name="Dome address",category="IP address",reason="Reach the dome")
link = dict(subject=roster,target=dome,reason="Club records")
before = state()["revision"]
for name in ("needs","x-","x- two words","depends_on"):
    save("relation",422,name=name,**link)
assert state()["revision"] == before

# Labels and keys in any letter case make one link with the same ref as before.
ref = save("relation",name="Depends On",**link)
assert ref == digest([roster,"depends on",dome])
assert save("relation",name="depends-on",**link) == ref
row = state()["relation"][ref]
assert (row["name"],row["label"]) == ("depends-on","depends on")
assert client.get("/inventory/history/relation/"+ref).json()[0]["body"]["name"] == "depends-on"
extension = save("relation",name="x-borrows",**link)
assert state()["relation"][extension]["label"] == "x-borrows"
save("relation",name="x-borrows",action="undo",**link)


def stored(name,subject,target):
    """A row as an earlier version wrote it."""
    key = digest([subject,name.casefold(),target])
    with connect() as db:
        write(db,SimpleNamespace(tenant=tenant,subject="guide"),"relation",key,
              dict(subject=subject,name=name,target=target,active=True,reason="Older record"))
    return key


old = stored("runs on",roster,dome)
odd = stored("Depends On",dome,roster)
stray = stored("looks after",dome,roster)
rows = state()["relation"]
assert (rows[old]["name"],rows[old]["label"]) == ("runs-on","runs on")
for key,name in ((odd,"Depends On"),(stray,"looks after")):
    assert rows[key]["active"] and rows[key]["name"] == rows[key]["label"] == name
shown = [e["relation"] for e in client.get("/knowledge/graph").json()["edges"] if e.get("ref") in (ref,old,stray)]
assert sorted(shown) == ["depends on","looks after","runs on"]
assert save("relation",name="runs on",subject=roster,target=dome,reason="Checked again") == old
assert len(client.get("/inventory/history/relation/"+old).json()) == 2
for key in (old,odd,stray):
    row = state()["relation"][key]
    assert save("relation",name=row["name"],subject=row["subject"],target=row["target"],
                reason="Remove",action="undo") == key
    assert not state()["relation"][key]["active"]
save("relation",422,name="looks after",subject=dome,target=roster,reason="New again")

# Clearly wrong class pairs are refused, also through custom subclasses.
dial = save("class",name="Dial-in address",parent="IP address")
line = save("item",name="Modem line",category=dial,reason="Old link")
for name,subject,target in (("runs on",roster,address),("runs on",address,dome),
                            ("runs on",roster,line),("monitors",address,dome)):
    save("relation",422,name=name,subject=subject,target=target,reason="Wrong")
save("relation",name="monitors",subject=dome,target=address,reason="Ping check")
print("PASS relationship names")
