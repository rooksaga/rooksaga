"""Devices get new names in an invented observatory. Each stays one CI, and its earlier names still find it."""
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

def called(name, answer="accept", **more):
    return say(card(name),answer,**more)


def living():
    return [i["name"] for i in state()["item"].values() if (i.get("life") or {}).get("state") != "retired"]


rows[:] = [record("unifi_devices",n,mac=m,version="7.1.0") for n,m in (("north-ap","02:00:00:00:00:03"),("pond-ap","02:00:00:00:00:04"),("gate-ap","02:00:00:00:00:05"))]
for r,mac in zip(rows,("a","b","c")):
    r.update(ref=digest(["dev",mac]),external=mac)
scan(); task = card("“north-ap”")["task"]; found = [c for c in cards().values() if c["what"] == "new"]
call("POST","/tasks/answer",dict(task=task,replies=[dict(card=c["id"],version=c["version"],answer="accept") for c in found])); count = len(living())

# One new name: one question, one press. The number of CIs stays the same.
rows[0]["name"] = "attic-ap"; scan(); c = card("attic-ap")
assert c["what"] == "renamed" and c["question"] == "UniFi · dome calls “north-ap” now “attic-ap”. Take the new name?" and c["sure"] and "MAC address" in c["how"] and c["lines"] == [["Name","north-ap","attic-ap"]], c
start = world(); a = say(c); it = item("attic-ap"); assert a["said"] == "“north-ap” is called “attic-ap” now." and len(living()) == count and it["earlier"] == ["north-ap"] and not item("north-ap")
undo(a); assert world() == start and item("north-ap"); a = called("attic-ap"); scan(); assert not cards()
assert state()["source"][rows[0]["ref"]]["known_by"] == dict(by="its MAC address",weak=False)
# A source that lost the name repeats the address. That is no new name, and nobody is asked. The name comes back without a question too.
for lost in (rows[0]["fields"]["mac"],rows[0]["fields"]["mac"].upper()):
    rows[0]["name"] = lost; scan(); assert not cards() and state()["source"][rows[0]["ref"]]["name"] == "attic-ap", lost
# A question that an earlier version stored about it is gone at once, and not only after the next reading.
with patch("core.named.nameless",return_value=False):
    scan(); assert cards()
assert not cards() and call("GET","/inventory/findings")["sources"][0]["findings"]; scan(); assert not call("GET","/inventory/findings")["sources"][0]["findings"]
rows[0]["name"] = "attic-ap"; scan(); assert not cards()
# The search and an assistant know the earlier name.
assert [r["name"] for r in call("GET","/find?text=north-ap")["items"]["rows"]] == ["attic-ap"]
import agent_read
with connect() as db:
    assert agent_read.item(db,tenant,item("attic-ap")["id"])["earlier_names"] == ["north-ap"]
# Keep: the name stays, and the question is over until there is a third name.
rows[1]["name"] = "lake-ap"; scan(); a = called("lake-ap","no"); assert a["said"] == "“pond-ap” keeps its name." and item("pond-ap") and len(living()) == count
scan(); assert not cards(); undo(a); assert card("lake-ap"); called("lake-ap","no"); scan(); assert not cards()
rows[1]["name"] = "sea-ap"; scan(); c = card("sea-ap"); assert c["what"] == "renamed" and not c["sure"] and "Until now it was called “lake-ap” there, and “pond-ap” here." == c["doubt"], c
# The name changed again after the page was opened: nothing is saved.
rows[1]["name"] = "bay-ap"; say(c,code=409); scan(); say(c,code=409); say(card("bay-ap")); assert item("bay-ap")["earlier"] == ["pond-ap"]
# Several at once are one list with one yes.
rows[0]["name"], rows[2]["name"] = "roof-ap", "door-ap"; scan(); many = [card(n) for n in ("roof-ap","door-ap")]; assert len({c["task"] for c in many}) == 1 and all(c["sure"] for c in many)
a = call("POST","/tasks/answer",dict(task=many[0]["task"],replies=[dict(card=c["id"],version=c["version"],answer="accept") for c in many])); assert item("roof-ap")["earlier"] == ["north-ap","attic-ap"] and item("door-ap") and len(living()) == count
# A person who renames the CI first is not asked again. The name before is kept all the same.
i = item("door-ap"); save("item",ref=i["id"],name="arch-ap",category=i["category"],fields=i["fields"]); rows[2]["name"] = "arch-ap"; scan()
assert item("arch-ap")["earlier"] == ["gate-ap","door-ap"] and not [c for c in cards().values() if c["what"] == "renamed"], cards()

# A log server that still sends the earlier name is understood.
import containers
from core import live
roof = item("roof-ap")["id"]; pi = save("item",name="roof-pi",category="Virtual machine",fields={}); old = state()["item"][pi]
save("item",ref=pi,name="tower-pi",category="Virtual machine",fields={})
def heard(*names):
    from core.inventory import snapshot
    with connect() as db:
        return containers.machines(snapshot(db,tenant),list(names),"loki")
assert heard("roof-pi") == {"roof-pi":pi}
# Both names in its list are the same machine, so none of them is called unknown.
assert heard("roof-pi","tower-pi") == {"roof-pi":pi,"tower-pi":pi}
# Another CI has that name now. Then the earlier one says nothing any more, and never leads to the wrong CI.
new = save("item",name="roof-pi",category="Virtual machine",fields={}); assert heard("roof-pi") == {"roof-pi":new} and heard("roof-pi","tower-pi") == {"roof-pi":new,"tower-pi":pi}
# Two CIs had it: it says nothing either.
for key in (new,save("item",name="spare-pi",category="Virtual machine",fields={})):
    save("item",ref=key,name="roof-pi",category="Virtual machine",fields={}); save("item",ref=key,name="own-"+key[:4],category="Virtual machine",fields={})
assert heard("roof-pi") == {}
# Back to an earlier name: it is the name again and no earlier one.
save("item",ref=pi,name="roof-pi",category="Virtual machine",fields={}); assert state()["item"][pi]["earlier"] == ["tower-pi"]
# A place in the source that holds another machine now says nothing about the old one, also not in the facts that are read by themselves.
from core import dots
from apps import unifi
from core.inventory import snapshot
with connect() as db:
    s = snapshot(db,tenant)
ref, first, second = rows[0]["ref"], *("0b5c7d1e-1111-4222-8333-00000000000"+n for n in "12"); s["source"][ref]["raw"] = dict(s["source"][ref]["raw"],uuid=first)
said = lambda uuid:{f["value"] for f in dots.follow(s,[(dict(app=unifi,title="Sky"),[dict(rows[0],fields=dict(uuid=uuid,version="9.9"))])])["facts"][roof]}
assert "9.9" in said(first) and "9.9" not in said(second)
import logging
heard_ = []; watch = logging.Handler(); watch.emit = lambda r:heard_.append(r.getMessage()); logging.getLogger("rooksaga.dots").addHandler(watch)
with patch("apps.unifi.dots",lambda settings:json.loads(json.dumps(rows))):
    assert dots.refresh(connect,tenant) and not heard_, heard_
# Only administrators decide.
rows[0]["name"] = "north-ap"; scan(); say(card("north-ap"),code=403,by="helper"); say(card("north-ap"),code=403,by="visitor")
private.cleanup()

# Afterwards: the tools agree on another name than the CI has. Two of them are needed, and a domain makes no other name.
from core import named
def told(own, *said):
    return named.elsewhere(dict(item={"m":dict(name=own,category="Host")},link={str(i):dict(target="m") for i in range(len(said))},source={str(i):dict(name=n,feed=f) for i,(f,n) in enumerate(said)}))
assert told("dome",("Gate","north-dome"),("Watch","north-dome"),("Plan","dome"),("Plan","north-dome")) == {"m":dict(name="north-dome",by=["Gate","Plan","Watch"])}
assert told("dome",("Gate","north-dome"),("Watch","dome")) == told("dome",("Gate","dome.example.org"),("Watch","dome.example.org")) == told("dome",("Gate","a"),("Watch","b")) == {}
assert told("dome",("Gate","north-dome"),("Watch","north-dome"),("Plan","dome"),("Shed","dome")) == {}
print("PASS a new name stays one CI, is asked about once, and earlier names still find it")
