"""One decision on one card, in an invented observatory: what it shows is what is saved, a correction by a person wins, and everything can be taken back."""
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login, private = uuid4().hex, uuid4().hex, tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,UNIFI_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","reviewer"),("visitor","reader"))}))
from core import autopilot, schedule
from api import app, connect
from apps.kit import digest

client = TestClient(app)
DOME = dict(provider="unifi",connection="dome")


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:500])
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=state()["revision"]),code).get("ref")


def record(source, name, **fields):
    return dict(ref=digest([source,name]),provider="UniFi",instance="dome",source=source,external=name,name=name,fields=fields)


rows, reads = [], [0]


def read(settings):
    reads[0] += 1
    return json.loads(json.dumps(rows)), {s:str(sum(r["source"] == s for r in rows)) for s in ("unifi_devices","unifi_networks")}, []


def scan():
    return call("POST","/inventory/discover?provider=unifi&connection=dome",{})


def cards(by="guide"):
    return {c["id"]:dict(c,task=t["key"]) for t in call("GET","/tasks",by=by)["tasks"] for c in t.get("cards",())}


def card(word):
    found = [c for c in cards().values() if word in c["question"]]
    assert len(found) == 1, (word,[c["question"] for c in cards().values()])
    return found[0]


def say(c, answer="accept", code=200, by="guide", **more):
    return call("POST","/tasks/answer",dict(task=c["task"],replies=[dict(card=c["id"],version=c["version"],answer=answer,**more)]),code,by)


def undo(answer, code=200, by="guide"):
    return call("POST","/tasks/undo",dict(answers=answer["answers"]),code,by)


def item(name):
    s = state()
    return next((dict(i,id=k) for k,i in s["item"].items() if i["name"] == name and (i.get("life") or {}).get("state") != "retired"),None)


def now(name):
    return {k:v["value"] for k,v in item(name)["resolved"].items()}


def world():
    """The inventory as a person sees it, without who wrote it when."""
    s = state()
    return dict(items={k:(i["name"],i["category"],i["place"],i["fields"],{f:v["value"] for f,v in i["resolved"].items()}) for k,i in s["item"].items() if (i.get("life") or {}).get("state") != "retired"},
                links={k:v["target"] for k,v in s["link"].items() if v["target"]},edges={(e["subject"],e["name"],e["target"]) for e in s["relation"].values() if e["active"]})


patch("apps.unifi.read",read).start()
call("POST","/apps/unifi/install",dict(revision=0))
revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "unifi")["revision"]
call("POST","/apps/unifi/connect",dict(endpoint="https://gate.invalid",cluster="dome",secret="k"*40,replace=False,revision=revision))

# Something new. The card shows each value before it is saved, and exactly that is saved.
rows[:] = [record("unifi_devices","north",mac="02:00:00:00:00:03",version="7.1.0",maker="Ubiquiti",model="Sky AP"),record("unifi_networks","Pond",vlan=60)]
scan()
c, start = card("Add “north”"), world()
assert c["what"] == "new" and {v["attribute"]:v["after"] for v in c["values"]} == dict(mac="02:00:00:00:00:03",version="7.1.0",maker="Ubiquiti",model="Sky AP") and all(v["before"] is None for v in c["values"]), c
assert c["by"] == "UniFi · dome" and c["on"] and c["category"] == "Network device"
say(c,code=403,by="helper"); say(c,code=403,by="visitor"); assert "cards" not in json.dumps(call("GET","/tasks",by="visitor"))
say(dict(c,version="0"*32),code=409); say(c,answer="perhaps",code=422); say(c,values=dict(colour="red"),code=422); assert world() == start
a = say(c); assert a["said"] == "“north” is in your inventory." and now("north") == {v["attribute"]:v["after"] for v in c["values"]}
assert not [x for x in cards().values() if "north" in x["question"]]; say(c,code=409)
# Undo brings back the state from before, and the question.
assert undo(a)["said"].startswith("Taken back") and world() == start; undo(a,409)
c = card("Add “north”"); assert c["what"] == "new" and scan() and card("Add “north”")["what"] == "new"
# Changed on the card: name, class and a value. The person is right, and what the source says stays visible.
a = say(c,name="North wall",category="Wireless access point" if "Wireless access point" in state()["class"] else "Network device",values=dict(model="Sky AP Pro",version="7.1.0"))
assert a["said"].endswith("1 value as you said."), a
i = item("North wall"); model = i["resolved"]["model"]; assert model["value"] == "Sky AP Pro" and {f["value"] for f in model["facts"]} == {"Sky AP Pro","Sky AP"} and i["corrected"] == ["model"] and now("North wall")["version"] == "7.1.0"

# New details of a CI that is known. What changes, from what to what.
rows[0]["fields"].update(version="7.2.0"); scan()
c = card("Update “North wall”"); assert c["question"] == "Update “North wall” with 1 change?" and c["values"] == [dict(attribute="version",before="7.1.0",after="7.2.0")], c
start = world(); a = say(c); assert now("North wall")["version"] == "7.2.0"; undo(a); assert world() == start and card("Update “North wall”")
# A person corrects the value, also where the source usually leads. The next reading does not take it away.
a = say(card("Update “North wall”"),values=dict(version="7.2.1")); v = item("North wall")["resolved"]["version"]
assert v["value"] == "7.2.1" and v["priority"] == "Manual" and "7.2.0" in {f["value"] for f in v["facts"]}
rows[0]["fields"].update(version="7.3.0"); scan(); c = card("Update “North wall”")
assert c["values"] == [dict(attribute="version",before="7.2.1",after="7.2.1",reported="7.3.0")], c["values"]
# No: it stays, and is not asked again until the source says something else. That can be taken back too.
start = world(); a = say(c,"no"); assert world() == start and "stays as it is" in a["said"] and not cards().keys() & {c["id"]}; scan(); assert c["id"] not in cards()
undo(a); assert c["id"] in cards(); say(card("North wall"),"no"); rows[0]["fields"].update(version="7.4.0"); scan(); assert c["id"] in cards()
# The source says something else than the card: nothing is saved.
c = card("North wall"); rows[0]["fields"].update(version="7.5.0"); start = world(); said = say(c,code=409); assert world() == start and "This is how it is now" in said["detail"]
# The card says it by itself then. Nobody has to read the source again first.
reads[0] = 0; fresh = card("North wall"); assert not reads[0] and fresh["version"] != c["version"] and [v.get("reported",v["after"]) for v in fresh["values"]] == ["7.5.0"], fresh["values"]
a = say(fresh); save("item",ref=item("North wall")["id"],name="North wall",category=item("North wall")["category"],fields=item("North wall")["fields"]); undo(a)
assert item("North wall")

# Leaving out something new, and taking that back.
c = card("Add “Pond”"); a = say(c,"no"); assert not item("Pond") and c["id"] not in cards(); scan(); assert c["id"] not in cards(); undo(a); assert card("Add “Pond”")
# Something that is there already: linked, or another CI, or something new after all.
gate = save("item",name="Gate",category="Network device",fields=dict(mac="02-00-00-00-00-09")); other = save("item",name="Spare gate",category="Network device",fields={})
rows.append(record("unifi_devices","gw-1",mac="02:00:00:00:00:09",version="1.0")); scan()
c = card("Is “gw-1” your “Gate”?"); assert c["sure"] and c["target"] == gate and [v["attribute"] for v in c["values"]] == ["version"] and "MAC" in c["how"], c
start = world(); a = say(c); assert state()["link"][rows[-1]["ref"]]["target"] == gate and now("Gate")["version"] == "1.0"; undo(a); assert world() == start
a = say(card("gw-1"),target=other); assert state()["link"][rows[-1]["ref"]]["target"] == other; undo(a)
a = say(card("gw-1"),target="",name="Second gate"); assert item("Second gate") and item("Gate"); undo(a); assert world() == start and not item("Second gate")
# Two could be it: nothing is suggested, the person chooses.
save("item",name="Twin",category="Network device",fields=dict(mac="02:00:00:00:00:09")); scan()
c = card("Which CI is “gw-1”?"); assert c["what"] == "choose" and len(c["matches"]) == 2 and not c["sure"]; say(c,code=422); say(c,target=gate); assert state()["link"][rows[-1]["ref"]]["target"] == gate

# Several clear ones at once: all or nothing, and one Undo for all.
rows += [record("unifi_networks",n,vlan=v) for n,v in (("Attic",50),("Cellar",51))]; scan()
many = [card(f"Add “{n}”") for n in ("Attic","Cellar")]; start = world(); task = many[0]["task"]
replies = [dict(card=c["id"],version=c["version"],answer="accept") for c in many]
call("POST","/tasks/answer",dict(task=task,replies=[replies[0],dict(replies[1],version="x")]),409); call("POST","/tasks/answer",dict(task=task,replies=[replies[0]]*2),409); assert world() == start
reads[0] = 0; a = call("POST","/tasks/answer",dict(task=task,replies=replies)); assert a["said"] == "2 decisions are saved." and reads[0] == 1 and item("Attic") and item("Cellar")
undo(a); assert world() == start
# Used in the meantime: it is not taken away behind somebody's back.
a = say(card("Add “Attic”")); save("relation",subject=gate,target=item("Attic")["id"],name="depends on"); undo(a,409); assert item("Attic")

# A relationship: both ends, what follows from it, and another end if the tool is wrong.
host = save("item",name="Dome host",category="Host",fields=dict(node_name="dome-1")); rack = save("item",name="Rack host",category="Host",fields={})
camera = save("item",name="Camera computer",category="Virtual machine",fields=dict(virtualization_node="dome-1"))
c = card("Camera computer"); assert c["what"] == "connection" and c["ends"]["target"] == host and "is off, " in c["says"], c
start = world(); say(c,code=403,by="helper"); a = say(c); edge = (camera,"runs-on",host); assert edge in world()["edges"]; undo(a); assert world() == start and card("Camera computer")
a = say(card("Camera computer"),"no"); assert world() == start and "Camera computer" not in json.dumps(list(cards().values())); undo(a); assert card("Camera computer")
a = say(card("Camera computer"),target=rack); assert (camera,"runs-on",rack) in world()["edges"] and edge not in world()["edges"] and "Camera computer" not in json.dumps(list(cards().values())); undo(a)
assert world() == start and card("Camera computer")

# Autopilot does not do what a person refused or took back.
undo(say(card("Update “North wall”"))) if any("Update “North wall”" in c["question"] for c in cards().values()) else None
plan = call("GET","/inventory/schedule?provider=unifi&connection=dome"); call("POST","/inventory/schedule",dict(DOME,action="on",minutes=60,revision=plan["revision"]))
call("POST","/inventory/autopilot",dict(DOME,action="on",revision=call("GET","/inventory/autopilot?provider=unifi&connection=dome")["revision"]))
rows[0]["fields"].update(version="8.0"); scan(); undo(say(card("Update “North wall”"))); start = now("North wall")
with connect() as db:
    db.execute("""INSERT INTO discovery_run(tenant,provider,connection,actor,started_at,finished_at,outcome,counts,missing,trigger)
        VALUES (%s,'unifi','dome','schedule',now(),now()-interval '30 hours','complete','{}','[]','schedule')""",(tenant,))
schedule.tick(connect); assert now("North wall") == start and card("Update “North wall”")
# Gone: one press retires what a tool no longer returns, and what still uses it was visible before.
dome = record("unifi_devices","Old camera",mac="02:00:5e:00:11:77"); rows.append(dome); scan(); say(card("Old camera")); old = item("Old camera")["id"]
assert "gone:"+dome["ref"] not in cards(); rows.remove(dome); scan(); scan(); c = card("Is “Old camera” gone?")
assert c["task"] == "missing:"+dome["ref"] and c["what"] == "gone" and c["points"] == [] and c["how"] == "Missing in 2 readings since" and "UniFi" in c["by"] and not c["doubt"], c
start = world(); say(c,code=403,by="helper"); save("relation",name="depends-on",subject=item("North wall")["id"],target=old)
said = say(c,code=409); assert item("Old camera"); c = card("Is “Old camera” gone?"); assert c["points"] == ["North wall still depends on it."], c
start = world(); a = say(c); life = state()["item"][old]["life"]
assert life["state"] == "retired" and life["left"] == c["points"] and "UniFi" in life["reason"] and not [x for x in cards().values() if x["what"] == "gone"], life
undo(a); assert world() == start; c = card("Is “Old camera” gone?")
# It is still there: not asked again for the same disappearance, but for the next one.
a = say(c,"no"); assert item("Old camera"); scan(); scan(); gone = lambda:[x for x in cards().values() if x["what"] == "gone"]
assert not gone(); undo(a); assert gone(); say(card("Is “Old camera” gone?"),"no")
rows.append(dome); scan(); assert not gone(); rows.remove(dome); scan(); assert len(gone()) == 1 and gone()[0]["how"] == "Missing in 1 reading since"
# Many at once: rather the connection than the machines.
many = [record("unifi_devices",f"Lamp {n}",mac=f"02:00:5e:00:12:0{n}") for n in range(3)]; rows += many; scan()
for n in range(3): say(card(f"Lamp {n}"))
assert not gone()[0]["doubt"]; rows[:] = [r for r in rows if r not in many]; scan(); assert len(gone()) == 4 and all("3 others are missing" in x["doubt"] for x in gone()); rows += many; scan()
# No tool reports it. A person says so on its page, and only an administrator can.
desk = save("item",name="Paper desk",category="Host",fields={}); see = lambda by="guide":call("GET","/inventory/leaving/"+desk,by=by)["card"]
assert see("helper") is None and see()["question"] == "Is “Paper desk” gone?"; body = dict(version=see()["version"]); leave = lambda code=200,by="guide",**b:call("POST","/inventory/leaving/"+desk,b or body,code,by)
leave(403,"helper"); leave(409,version="something else"); call("POST","/inventory/leaving/none",body,404); a = leave(); assert state()["item"][desk]["life"]["state"] == "retired" and see() is None; leave(409)
undo(a); assert item("Paper desk") and see()
# What was decided lately stands on the page, for administrators.
assert call("GET","/tasks")["lately"] and not call("GET","/tasks",by="helper")["lately"]
private.cleanup()
print("PASS a card shows what is saved, a person can correct it, and Undo brings back the state from before")
