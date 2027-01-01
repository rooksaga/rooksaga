"""An invented observatory reports what does not work. Nobody chooses a priority or a team, an assistant decides nothing, and a closed record stays as it is."""
from datetime import date, datetime, timedelta, timezone
import json
import os
import threading
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Vega="reviewer",Altair="reader",Mira="reader").items()}))
import incidents
from core import live
import mcp_server
import questions
from core.callers import Caller
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(**v):
    return call("POST","/inventory",dict(reason=v.pop("why","Checked"),revision=call("GET","/inventory")["revision"])|v)["ref"]


item = lambda name,category="Business service",why="Checked":save(kind="item",name=name,category=category,why=why)
needs = lambda a,b,name="depends on":save(kind="relation",subject=a,name=name,target=b)
person = {n:call("GET","/auth/me",by=n)["person"]["id"] for n in ("chair","Robin","Kim","Vega","Altair","Mira")}


def helps(party, by, *items):
    made = call("POST","/handover",dict(items=list(items),party=party,duty="support"))
    if not made["yours"]:
        call("POST","/handover/"+str(made["id"]),dict(answer="yes"),by=by)


def rules(rest, first=None):
    call("POST","/assign",dict(revision=call("GET","/assign")["revision"],first=first,lines=[],rest=dict(party=rest)))


radio, booking, news = item("Club radio",why="Members hear the night sky talk"), item("Telescope booking"), item("Club news")
stream, power, page = item("Stream program","Application"), item("Shelf power supply","Host"), item("News page","Application")
needs(radio,stream); needs(stream,power,"runs on"); needs(booking,power); needs(news,page)
helps(person["Robin"],"Robin",radio,stream); helps(person["Kim"],"Kim",power); rules(person["Vega"])

SAID = [dict(title="Watcher",error="",item=None,around=[dict(item=power,name="Shelf power supply",needed=True,state="off",says="No answer",since="2026-01-02T18:40:00+00:00"),dict(item=stream,name="Stream program",needed=True,state="problem",says="Stopped",since="2026-01-02T18:41:00+00:00")])]
soon = {(radio,"missing"):dict(value="week"),(booking,"missing"):dict(value="hour")}
for p in (patch.object(live,"sources",lambda *a:["Watcher"]),patch.object(live,"ask_all",lambda *a:SAID),patch.object(questions,"told",lambda rows:soon)): p.start()


def report(said, service="", by="Altair", code=200, **v):
    r = call("POST","/incidents",dict(said=said,service=service)|v,code,by)
    for t in threading.enumerate():
        if t.name == "incident":
            t.join(10)
    return r["id"] if code == 200 else r


see = lambda key,by="chair",code=200:call("GET","/incidents/"+key,None,code,by)
def step(key, kind, by="chair", code=200, **v):
    return call("POST",f"/incidents/{key}/step",dict(seen=see(key)["step"],kind=kind)|v,code,by)
tasks = lambda by:{t["title"]:t for t in call("GET","/tasks",by=by)["tasks"] if t["mine"] and t["kind"] == "incident"}
listed = lambda by:[r["id"] for r in call("GET","/incidents",by=by)["incidents"]]

# The form: the words name the service, by what it is for as well. Nothing else is asked, and a priority cannot even be sent.
look = lambda by="Altair",**v:call("POST","/incidents/look",v,by=by)
assert look(said="the night sky talk is silent")["service"] == radio and look(said="xyzzy")["service"] == "" and {s["name"] for s in look()["services"]} == {"Club radio","Telescope booking","Club news"}
# A word of a name counts before what a service needs. Two names that fit equally well are left to the person.
assert look(said="the booking has no stream")["service"] == booking and look(said="the club is dark")["service"] == "" and look(said="the club news are old")["service"] == news
report("Silent",radio,code=422,priority="High"); report("Silent",power,code=422); report(" ",radio,code=422)
report("Silent",radio,code=422,since=(datetime.now(timezone.utc)+timedelta(days=1)).isoformat())

# The time of the person stays beside the one of the tool. What the tools said is kept, and the cause is only suggested.
said_at = datetime.now(timezone.utc)-timedelta(hours=3)
first = report("The club radio is silent",radio,since=said_at.isoformat()); r = see(first)
assert datetime.fromisoformat(r["since"]) == said_at and r["seen"]["rows"][0]["since"].startswith("2026-01-02T18:40") and r["cause"] is None
assert [x["id"] for x in r["likely"]] == [power], "what only stands still because of it is no cause"
# What stands still comes first. A machine that runs with something critical on it can be behind it as well, so it is named after that.
with connect() as db:
    desk = incidents.Desk(db,tenant); row = lambda k,state,**v:dict(item=k,state=state,planned=False)|v
    guess = lambda *rows:desk.likely(dict(seen=dict(rows=list(rows))))
    assert guess(row(power,"warning",severe=True),row(stream,"off")) == [stream,power] and guess(row(power,"warning",severe=True)) == [power]
    # What a tool calls critical is kept with the report, and not worked out again later.
    with patch.dict(SAID[0],around=[dict(SAID[0]["around"][0],state="warning",says="Needs a look",severe=True)]), patch.object(incidents,"add") as kept:
        incidents.look(connect,tenant,first,radio)
    assert [(r["item"],r["state"],r["severe"]) for r in kept.call_args.kwargs["rows"]] == [(power,"warning",True)], kept.call_args
    assert guess(row(power,"warning"),row(stream,"working")) == [] and guess(row(power,"problem"),row(stream,"problem"),row(page,"warning",severe=True)) == [power,page]
assert r["seen"]["asked"] == ["Watcher"] and {c["name"] for c in r["seen"]["changed"]} >= {"Club radio","Shelf power supply"}
# Without first help it goes to who repairs the service. That is found by the usual rules.
assert r["has"]["level"] == 2 and "Robin" == r["has"]["name"] and "The club radio is silent" in tasks("Robin") and not tasks("Kim") and not tasks("Altair")
# The priority says where it comes from. It is worked out, so it follows the cause: the booking stops too, and that hurts sooner.
assert r["priority"]["value"] == "Low" and "Club radio can be missing for a week" in r["priority"]["why"], r["priority"]
assert see(report("Paper is missing"))["priority"]["why"].startswith("Nobody knows yet which service")
# Who reports it reads the record, without the ways and choices of those who repair. Nobody else who only reads sees it.
mine = see(first,"Altair"); assert mine["you"] and not mine["helper"] and mine["ways"] == mine["choices"] == mine["likely"] == [] and mine["contact"] == "Robin"
see(first,"Mira",404); assert first not in listed("Mira") and first in listed("Altair") and look(by="Mira",service=radio)["open"][0]["said"] == ""
step(first,"cause","Altair",403,item=power); step(first,"repaired","Altair",403); step(first,"note","Mira",404,said="x")

# The cause goes to its own person, with everything that was tried.
step(first,"tried","Robin",said="Restarted the stream program"); step(first,"cause","Robin",item=power); r = see(first,"Kim")
assert r["has"]["name"] == "Kim" and "The club radio is silent" in tasks("Kim") and not tasks("Robin") and any(s["said"].startswith("Restarted") for s in r["steps"]) and r["service"]["id"] == radio
assert r["priority"]["value"] == "High" and "Telescope booking" in r["priority"]["why"], r["priority"]
# An answer about the part itself counts as well, also when nobody said it for the service on top.
hurts = soon.pop((booking,"missing")); soon[power,"missing"] = dict(value="hour"); r = see(first)
assert r["priority"]["value"] == "High" and "Shelf power supply can be missing" in r["priority"]["why"], r["priority"]
del soon[power,"missing"]; soon[booking,"missing"] = hurts
# A person changes it with a reason, and from then on nothing works it out again.
step(first,"priority","Kim",422,value="Normal"); step(first,"priority","Kim",value="Normal",said="The booking is closed in winter"); soon[radio,"missing"] = dict(value="hour")
p = see(first)["priority"]; assert (p["value"],p["would_be"]) == ("Normal","High") and p["why"] == "The booking is closed in winter"

# Without a source there is no way. Each one that is there names its own, and an administrator also sees the spare one.
assert see(first,"Kim")["ways"] == []
asset = lambda name,**v:call("POST","/owned/assets",dict(name=name,kind="Computer",maker="Polar Optics",model="PX-5")|v)["record"]
old, spare = asset("Old power supply",warranty_until=(date.today()+timedelta(days=90)).isoformat(),warranty_from="receipt"), asset("Spare power supply")
call("POST",f"/owned/assets/{old}/use",dict(use=0,item=power,since=date.today().isoformat()))
care = call("POST","/owned/contracts",dict(name="Power care",provider="Polar Optics",kind="support",renewal="none",pays_for=[dict(kind="item",ref=power)],
    support=dict(channels=[dict(how="phone",address="+1 555 0100",when="Always")],may_contact=[person["chair"]],ask_for="Serial number",promise="best effort",hours="",times=[])))["record"]
ways = see(first)["ways"]; assert {w["kind"] for w in ways} == {"asset","contract"} and {w["ref"] for w in ways} >= {spare,care} and all(w["name"] and w["ref"] for w in ways), ways
few = see(first,"Kim")["ways"]; assert [w["ref"] for w in few] == [care] and "555 0100" not in json.dumps(see(first,"Kim"))
step(first,"tried","Kim",422,way="asset:"+spare); step(first,"tried","Kim",422)
step(first,"reported","Kim",way="contract:"+care); assert see(first)["has"]["level"] == 3 and "Waits for Polar Optics" in tasks("Kim")["The club radio is silent"]["ask"]

# The same trouble once more: one record. Somebody whose service stops with it finds it, too.
again = report("I cannot book",booking,"Mira",same=first); assert again == first and see(first)["reports"] == 2 and look(by="Mira",service=booking)["open"][0]["said"]
other = report("No sound",radio,"Mira"); step(other,"cause",item=power); assert first in {o["id"] for o in see(other)["same"]}
step(other,"merged",into=other,code=422); step(other,"merged",into=first); assert see(other)["closed"] and see(other)["into"] == first

# A question goes to who reported it, and comes back with the answer.
step(first,"asked","Kim",said="Is the lamp on?"); t = tasks("Altair")["The club radio is silent"]; assert "Is the lamp on?" in t["ask"] and see(first)["has"]["waits"] == "reporter"
step(first,"answered","Altair",said="No"); assert not see(first)["asked"] and not tasks("Altair")

# It works again over a way around: the repair stays with its person, and it can wait longer. Who reported it says whether that is true.
step(first,"returned","Kim"); step(first,"tried","Kim",said="An old adapter",helped=True); r = see(first)
assert r["works"] and r["detour"] and not r["closed"] and r["priority"]["value"] == "Normal" and "Does it work again?" in tasks("Altair")["The club radio is silent"]["ask"]
step(first,"still","Altair"); assert not see(first)["works"] and see(first)["has"]["name"] == "Kim"
step(first,"works","Kim"); step(first,"confirmed","Altair"); r = see(first); assert not r["closed"] and r["has"]["name"] == "Kim" and "repair is still open" in tasks("Kim")["The club radio is silent"]["ask"]
step(first,"repaired","Kim"); assert see(first)["closed"] and not tasks("Kim") and not tasks("Altair")
# Closed: nothing changes it. A note needs words. One sentence goes to who can use it.
step(first,"cause",code=409,item=stream); step(first,"still","Altair",409); step(first,"note",code=422); step(first,"note",said="The adapter is in the drawer")
learned = call("POST",f"/incidents/{first}/lesson",dict(said="Change the power supply")); assert learned["name"] and "It helped in an incident: Change the power supply" in json.dumps(call("GET","/feedback"))
call("POST",f"/incidents/{first}/lesson",dict(said="x"),404,"Altair")

# Two people at once: the second one sees what the first one did.
call("POST",f"/incidents/{other}/step",dict(seen=0,kind="note",said="x"),409)

# First help is one person: they have it until they hand it over, and stay the contact. Nobody waits for one who is not set.
rules(person["Vega"],dict(kind="party",id=person["Mira"])); second = report("News are old",news); r = see(second)
assert (r["has"]["level"],r["has"]["name"],r["contact"]) == (1,"Mira","Mira") and "News are old" in tasks("Mira"); step(second,"handed","Mira",422)
step(second,"handed","Mira",said="The page does not load"); r = see(second); assert (r["has"]["level"],r["has"]["name"],r["contact"]) == (2,"Vega","Mira"); step(second,"handed",code=409,said="x")
unknown = report("Something hums"); assert see(unknown)["has"]["name"] == "Mira"; step(second,"closed",code=422); step(second,"closed",said="It was the wrong page"); assert see(second)["closed"]
rules(person["Vega"]); assert see(unknown)["has"]["name"] == "Vega" and "Something hums" in tasks("Vega"), "without first help it goes to the last line of the rules"

# An assistant reports in the name of its person. The service is a guess until a person says so, and it can decide and close nothing.
class Ctx(SimpleNamespace): pass
altair = Caller(tenant,"assistant:basic:Altair","Altair","key","personal",True,subject="Altair",role="reader",program="Desk")
assert mcp_server.may(altair,"report_incident") and not mcp_server.may(Caller(**(altair.__dict__|dict(limited=True))),"add_to_incident") and mcp_server.may(Caller(**(altair.__dict__|dict(limited=True))),"list_incidents")
told = incidents.report(connect,mcp_server.person(altair),incidents.New(said="Booking is down",service=booking),"Desk")["id"]
[t.join(10) for t in threading.enumerate() if t.name == "incident"]; r = see(told); assert not r["sure"] and r["service"]["id"] == booking
from fastapi import HTTPException
def through(user, agent, kind, **v):
    try:
        incidents.step(connect,tenant,user,told,incidents.Step(seen=see(told)["step"],kind=kind,**v),"" if agent else "Desk",agent); return 200
    except HTTPException as wrong:
        return wrong.status_code
boss = SimpleNamespace(tenant=tenant,subject="chair",display_name="chair",role="administrator")
for kind in ("service","cause","works","repaired","confirmed","closed","merged","priority","took","reported","extent"):
    assert kind not in incidents.ASSISTANT and through(boss,"",kind,said="x",item=booking,value="Low") == 403, kind
assert through(boss,"","maybe",item=power) == 200 and see(told)["maybe"]["id"] == power and see(told)["cause"] is None
step(told,"service",item=booking); assert see(told)["sure"]

# An agent for first help has it at first. It sees only that, does what is written here, and is passed over when it says nothing.
who = call("POST","/graph/records",dict(type="entity",kind="Agent",name="Star helper",evidence="Club decision",authority="Club"))["id"]
group = call("POST","/agents/groups",dict(name="Helpers",profile="consult"))["group"]; call("POST","/agents/members",dict(agent=who,group=group)); call("POST","/agents/charge",dict(agent=who,party=person["Vega"]))
rules(person["Vega"],dict(kind="agent",id=who)); assert see(told)["has"]["name"] == "Star helper" and not tasks("Vega").get("Booking is down")
assert through(None,"someone else","note",said="x") == 404 and through(None,who,"closed",said="x") == 403 and through(None,who,"works") == 403
assert through(None,who,"tried",said="Looked at the page",helped=True) == 200 and not see(told)["works"], "only a person says that it works"
assert see(told)["steps"][-1]["agent"] == "Star helper"
with connect() as db:
    assert {i["id"] for i in incidents.listed(db,tenant,None,who)} >= {told} and incidents.listed(db,tenant,None,"someone else") == []
with patch.object(incidents,"AGENT",timedelta(0)):
    assert see(told)["has"]["level"] == 2 and "Booking is down" in tasks("Vega")
assert through(None,who,"handed",said="It is the power supply") == 200 and see(told)["has"]["level"] == 2 and see(told)["contact"] == "Star helper"
# The record itself is never changed or removed by the application.
with connect() as db:
    assert {r["privilege_type"] for r in db.execute("SELECT privilege_type FROM information_schema.role_table_grants WHERE table_name IN ('incident','incident_step') AND grantee=current_user").fetchall()} <= {"SELECT","INSERT"}
print("PASS incidents")
