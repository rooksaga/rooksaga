"""An invented club switches its picture store off at night. The times come from anywhere, and what needs the store follows it."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from core import hours, live
from api import app
from core.attributes import gate

at = lambda text:datetime.fromisoformat(text).astimezone(timezone.utc)
WEEK = "Mon-Fri 17:00-23:00, Sat-Sun 04:00-23:00 (Europe/Copenhagen)"
# One way of writing, whoever wrote it. What nobody can read is refused with an example.
for said in (WEEK,"mon-fri 17:00–23:00, sat 4:00-23:00, Sun 04:00-23:00 (Europe/Copenhagen)","Sat-Sun 04:00-23:00, Mon-Fri 17:00-20:00, Mon-Fri 19:30-23:00 (Europe/Copenhagen)"):
    assert gate(dict(operating_times=said)) == (dict(operating_times=WEEK),[]), said
for bad in ("Mon-Fri 17:00-23:00","Mon 25:00-26:00 (UTC)","Mon 10:00-10:00 (UTC)","at night (UTC)","Daily 10:00-11:00 (Moon/Base)","Mon 10:61-11:00 (UTC)"):
    assert "Mon-Fri 17:00" in gate(dict(operating_times=bad))[1][0][1], bad
# The clock on the wall counts, also in the night when it changes. A span over midnight belongs to the day it starts on.
one = lambda text:dict(item={"a":dict(name="Store",fields=dict(operating_times=text))},relation={})
for day in ("2026-03-28","2026-03-29","2026-03-30","2026-10-24","2026-10-25","2026-10-26"):
    zone = "+01:00" if day in ("2026-03-28","2026-10-25","2026-10-26") else "+02:00"
    assert hours.meant(one("Daily 17:00-23:00 (Europe/Copenhagen)"),"a",at(day+"T12:00"+zone))["until"] == at(day+"T17:00"+zone), day
late = one("Fri 22:00-02:00 (UTC)"); assert hours.meant(late,"a",at("2026-12-26T01:59+00:00"))["on"] and not hours.meant(late,"a",at("2026-12-26T02:00+00:00"))["on"] and not hours.meant(late,"a",at("2026-12-25T01:00+00:00"))["on"]
always = hours.meant(one("Daily 00:00-24:00 (UTC)"),"a",at("2026-12-23T12:00+00:00")); assert always["on"] and always["until"] is None or always["until"]-at("2026-12-23T12:00+00:00") > timedelta(days=7)

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),code).get("ref")


store = save("item",name="Picture store",category="Storage system",fields=dict(operating_times="mon-fri 17:00-23:00, Sat-Sun 4:00-23:00 (Europe/Copenhagen)"))
vault, copies = save("item",name="Copy vault",category="Virtual machine"), save("item",name="Night copies",category="Technical service")
desk, lamp = save("item",name="Front desk",category="Host"), save("item",name="Dome lamp",category="Connected device")
save("relation",subject=vault,name="runs on",target=store); save("relation",subject=copies,name="depends on",target=vault); save("relation",subject=desk,name="monitors",target=store)
save("item",422,name="Other",category="Host",fields=dict(operating_times="whenever"))
state = call("GET","/inventory"); assert state["item"][store]["resolved"]["operating_times"]["value"] == WEEK
off, starting, missed, running = (at(f"2026-12-23T{t}+01:00") for t in ("15:00","17:10","17:20","18:00"))
# What needs the store follows it, over any number of steps and for every class. What only watches it does not.
for ref in (store,vault,copies):
    m = hours.meant(state,ref,off); assert not m["on"] and m["says"] == "Off as planned, starts 2026-12-23T16:00Z" and [b["item"] for b in m["by"]] == [store], ref
    assert hours.meant(state,ref,missed)["missed"] == "Should be running since 2026-12-23T16:00Z" and hours.meant(state,ref,missed)["late"] and not hours.meant(state,ref,starting)["late"]
assert hours.meant(state,desk,off) is None and hours.meant(state,lamp,off) is None
assert hours.meant(state,vault,at("2026-12-23T23:30+01:00"))["says"] == "Off as planned, starts 2026-12-24T16:00Z" and hours.meant(state,vault,at("2026-12-25T23:30+01:00"))["says"] == "Off as planned, starts 2026-12-26T03:00Z"
# Times of its own: available only while both run.
save("item",ref=copies,name="Night copies",category="Technical service",fields=dict(operating_times="Daily 22:00-02:00 (Europe/Copenhagen)")); state = call("GET","/inventory")
m = hours.meant(state,copies,at("2026-12-23T22:30+01:00")); assert m["on"] and m["until"] == at("2026-12-23T23:00+01:00"); m = hours.meant(state,copies,at("2026-12-23T23:30+01:00")); assert not m["on"] and m["off"] == [store]
save("item",ref=copies,name="Night copies",category="Technical service")

# Any tool: silent or off is compared, a problem on something that runs stays one.
silent, broken, works = live.answer("problem",says="No answer",silent=True), live.answer("problem",says="Disk full"), live.answer("working")
state = call("GET","/inventory")
assert hours.compared(state,store,silent,off)["state"] == "off" and hours.compared(state,store,silent,off)["says"].startswith("Off as planned") and hours.compared(state,store,live.answer("off"),missed) ["says"] == "Should be running since 2026-12-23T16:00Z"
assert hours.compared(state,store,broken,off) == broken and hours.compared(state,store,works,off) == works and hours.compared(state,lamp,silent,off) == silent and hours.compared(state,store,silent,starting)["says"] == "Starting since 2026-12-23T16:00Z"
# Countable: silent since last Thursday night, through five times of operation. Resting now does not make that good.
gone = live.answer("problem",since="2026-12-17T22:02:33Z",says="No answer",silent=True); r = hours.compared(state,store,gone,off)
assert (r["state"],r["says"],r["missed_hours"]) == ("problem","Did not run when it should, 56 operating hours missed",56) and hours.weekly(WEEK) == 68, r
assert hours.compared(state,store,gone,running)["says"] == "Should be running since 2026-12-23T16:00Z, 57 operating hours missed" and hours.compared(state,store,gone,running)["missed_hours"] == 57 and hours.compared(state,vault,gone,off)["missed_hours"] == 56
# Silent since last night at 23:00 is as it should be, and so is a tool that does not say since when, or something without times.
for since in ("2026-12-22T22:00:40Z","soon",None):
    assert hours.compared(state,store,live.answer("problem",since=since,silent=True),off)["planned"] is True, since
assert hours.missed(state,lamp,at("2026-01-01T00:00+00:00"),off) == timedelta(0) and hours.missed(state,store,at("2020-01-01T00:00+00:00"),off) < timedelta(days=90)
# It takes time until everything can be used. Along the chain the times add up, beside each other the longest counts.
save("item",ref=store,name="Picture store",category="Storage system",fields=dict(operating_times=WEEK,startup_seconds=900)); save("item",ref=vault,name="Copy vault",category="Virtual machine",fields=dict(startup_seconds=600))
side = save("item",name="Side lamp",category="Host",fields=dict(startup_seconds=60)); save("relation",subject=copies,name="depends on",target=side); state = call("GET","/inventory")
assert [hours.startup(state,k) for k in (store,vault,copies,side,lamp)] == [timedelta(minutes=15),timedelta(minutes=25),timedelta(minutes=25),timedelta(minutes=1),None]
assert hours.compared(state,vault,silent,missed)["says"] == "Starting, ready about 2026-12-23T16:25Z" and hours.compared(state,store,silent,missed)["says"] == "Should be running since 2026-12-23T16:00Z" and hours.compared(state,vault,silent,at("2026-12-23T17:26+01:00"))["planned"] is False
ring = dict(item={k:dict(name=k,fields=dict(startup_seconds=60)) for k in "ab"},relation={n:dict(active=True,name="depends-on",subject=x,target=y) for n,(x,y) in enumerate(("ab","ba"))}); assert hours.startup(ring,"a") == timedelta(minutes=2), "a circle ends"
save("item",422,name="Slow",category="Host",fields=dict(startup_seconds=-5)); save("item",ref=vault,name="Copy vault",category="Virtual machine"); save("item",ref=store,name="Picture store",category="Storage system",fields=dict(operating_times=WEEK)); state = call("GET","/inventory")
source, keys, said = dict(provider="node64",connection="",title="Any tool"), [store,vault,copies,desk,lamp], {store:silent,vault:silent,lamp:silent}
real = hours.meant
for now,expected in ((off,(2,[("Dome lamp",[])])),(missed,(0,[("Dome lamp",[]),("Picture store",["Copy vault"])]))):
    with patch.object(live,"question",lambda t,s,w:(now,said,"")), patch.object(hours,"meant",lambda s,r,n=None:real(s,r,now)):
        r = live.whole(tenant,state,keys,source); assert (r["expected"],sorted((x["name"],x["along"]) for x in r["rows"])) == expected, r
        if now == missed:
            row = next(x for x in r["rows"] if x["item"] == store); assert row["says"] == "Should be running since 2026-12-23T16:00Z" and "Night copies" in row["services"]
        # A machine with a trouble of its own stands for itself, also if the store under it is silent.
        with patch.object(live,"question",lambda t,s,w:(now,said | {vault:broken},"")):
            assert "Copy vault" in {x["name"] for x in live.whole(tenant,state,keys,source)["rows"]}
        one_ = live.ask(tenant,state,vault,source); assert one_["item"]["state"] == ("off" if now == off else "problem") and ("Look there first" in one_["hint"]) == (now == missed)
# The page of each CI gets it, also of a service that no tool can be asked about.
assert call("GET","/inventory/dots/"+copies,by="visitor")["meant"]["by"][0]["name"] == "Picture store" and call("GET","/inventory/dots/"+lamp)["meant"] is None
# On demand: no hours, and being off is no outage at any time. One way of writing, and never together with a week or as a permission.
for text in ("On demand","on demand","ON-DEMAND","ondemand","on demand (Europe/Copenhagen)"):
    assert gate(dict(operating_times=text)) == (dict(operating_times="On demand"),[]), text
assert "or On demand" in gate(dict(operating_times="On demand, Mon 10:00-12:00 (UTC)"))[1][0][1] and gate(dict(maintenance_window="On demand"))[1] and "On demand" not in gate(dict(maintenance_window="On demand"))[1][0][1]
from core import planned
game = save("item",name="Game corner",category="Virtual machine",fields=dict(operating_times="on demand")); stream = save("item",name="Game stream",category="Container"); save("relation",subject=stream,name="runs on",target=game)
state = call("GET","/inventory"); snap = lambda **s:hours.compared(state,s["ref"],s["said"],off,s.get("runs",()))
r = snap(ref=game,said=gone); assert (r["state"],r["says"],r["planned"],r["since"]) == ("off","No answer since 2026-12-17T22:02Z, runs on demand",True,None) and "missed_hours" not in r
assert snap(ref=game,said=live.answer("off"))["says"] == "Off, runs on demand" and snap(ref=game,said=broken) == broken and snap(ref=game,said=works) == works
# What needs it is excused as long as nobody sees the thing itself running. Everything else is judged as before.
assert snap(ref=stream,said=silent)["planned"] and snap(ref=stream,said=silent,runs={game}) == silent and snap(ref=game,said=silent,runs={game})["planned"] and snap(ref=lamp,said=silent) == silent
assert hours.meant(state,game,off) is None and hours.meant(state,stream,off) is None and hours.spans(state,game,off,off+timedelta(days=1)) is None and hours.missed(state,stream,at("2026-12-01T00:00+00:00"),off) == timedelta(0)
for answers,rows,rest in (({game:gone,stream:silent,lamp:silent},{"Dome lamp"},2),({game:broken,stream:silent},{"Game corner","Game stream"},0),({game:works,stream:silent},{"Game stream"},0)):
    with patch.object(live,"question",lambda t,s,w:(off,answers,"")):
        r = live.whole(tenant,state,[game,stream,lamp],source); assert ({x["name"] for x in r["rows"]},r["expected"]) == (rows,rest), r
        assert (live.ask(tenant,state,stream,source)["item"]["state"] == "off") == (rest == 2) and not live.ask(tenant,state,game,source)["hint"]
assert planned.should(state,off)[game] == planned.should(state,off)[stream] == dict(state="on-demand",until=None,says="Runs on demand") and game not in {l["item"] for l in call("GET","/planned?start=2026-12-21T00:00:00Z&end=2026-12-28T00:00:00Z")["lanes"]}
assert call("GET","/inventory/dots/"+stream,by="visitor")["demand"] == [dict(item=game,name="Game corner")] and call("GET","/inventory/dots/"+lamp)["demand"] == []
work = state | {"windows":[dict(record="w",starts=off-timedelta(hours=1),ends=off+timedelta(hours=1),off=None,open=False,items=[game],why="New fan")]}
assert hours.compared(work,game,silent,off)["says"].startswith("In maintenance") and planned.should(work,off)[game]["state"] == "maintenance"
from model.validate import CATALOG
assert {v["state"] for v in planned.should(work,off).values()} <= set(CATALOG["now"])
# No tool, no class and no kind of device is named, and nothing is ever started or stopped.
text = open("core/hours.py").read().casefold(); assert not [w for w in ("proxmox","unifi","node64","storage","virtual","host\"","nas","httpx","subprocess") if w in text]
print("PASS operating times for everything, from every source, and what needs it follows")
