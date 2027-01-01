"""How long history is kept, in an invented observatory: nothing goes without a choice, what is true now always stays, and the page says before what goes."""
import json
import os
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, other, login = uuid4().hex, uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=t,token=login,role=r) for n,t,r in (("guide",tenant,"administrator"),("helper",tenant,"reviewer"),("visitor",tenant,"reader"))}))
from core import dots
from features import keeping
from core import runs, schedule
from api import app, connect
from core.inventory import snapshot

client = TestClient(app)
NOW = datetime.now(timezone.utc)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:500])
    return r.json()


def put(table, days, t=tenant, at="recorded_at", back="id", **v):
    """One entry from so many days ago."""
    v = {k:Jsonb(x) if isinstance(x,(dict,list)) else x for k,x in v.items()}
    with connect() as db:
        return db.execute(f"INSERT INTO {table}(tenant,{','.join(v)},{at}) VALUES (%s,{','.join(['%s']*len(v))},now()-%s*interval '1 day') RETURNING {back} AS id",(t,*v.values(),days)).fetchone()["id"]


def left(table, t=tenant, key="id"):
    with connect() as db:
        return {r["id"] for r in db.execute(f"SELECT {key} AS id FROM {table} WHERE tenant=%s",(t,)).fetchall()}


def everything(t=tenant):
    return {n:left(n,t,"revision" if n == "inventory_revision" else "id") for n in keeping.PARTS | keeping.HISTORY}


def fill(t):
    """The same small past for two observatories. Returns what has to stay with 90 days and 2 years."""
    stay = {n:set() for n in keeping.PARTS | keeping.HISTORY}
    def add(table, days, keep, **v):
        ref = put(table,days,t,**v)
        if keep: stay[table].add(ref)
        return ref
    run = lambda days,keep,missing=(),outcome="complete",trigger="schedule",connection="dome":add("discovery_run",days,keep,at="finished_at",provider="unifi",connection=connection,
        actor="schedule",started_at=NOW,outcome=outcome,counts={},missing=list(missing),trigger=trigger)
    run(400,False); seen = run(300,True); run(250,False,["lamp"]); run(200,False,(),"failed"); run(180,False,(),"complete","agent"); first = run(170,True,["lamp"]); run(160,False,["lamp"]); run(20,True,["lamp"])
    # A connection that is off for a long time keeps its last good run, and its last one.
    run(500,False,connection="hut"); run(400,True,connection="hut"); run(390,False,(),"failed",connection="hut"); run(380,True,(),"failed",connection="hut")
    find = lambda days,keep,ref:add("discovery_finding",days,keep,provider="unifi",connection="dome",ref=ref,run_id=first,action="create",reason="New",body={})
    find(300,True,"camera"); find(200,False,"camera"); find(100,True,"camera"); find(300,True,"mast")
    look = lambda days,keep:add("fact_reading",days,keep,sources={"dome":3})
    a, b, c = look(300,True), look(200,False), look(200,True); look(190,False); look(5,True)
    fact = lambda days,keep,value,reading,state="seen":add("ci_fact",days,keep,item="camera",attribute="address",value=Jsonb(value),source="dome",how="itself",state=state,reading=reading)
    fact(300,True,"192.0.2.7",a,"gone"); fact(200,False,"192.0.2.8",b); fact(150,True,"192.0.2.8",c)
    for table, key, rest in (("name_answer","name",dict(body={})),("app_answer","name",dict(software="x",version="1")),("software_answer","product",dict(body={}))):
        say = lambda days,keep,problem="",name="stars":add(table,days,keep,problem=problem,**{key:name},**rest)
        say(300,False); say(200,True); say(150,False,"No answer"); say(120,True,"No answer"); say(300,False,name="moon"); say(3,True,name="moon")
    add("container_reading",200,False,source="logs",heard={},heard_at=NOW); add("container_reading",100,True,source="logs",heard={},heard_at=NOW)
    add("device_list",300,False,body=[["Altair","One"]]); add("device_list",200,True,body=[["Altair","Two"]]); add("device_list",150,False,problem="Off"); add("device_list",100,True,problem="Off")
    add("own_report",200,False,item="camera",actor="guide",body={}); add("own_report",100,True,item="camera",actor="guide",body={})
    ask = lambda days,keep:add("agent_call",days,keep,caller="Vega",name="Vega",way="token",profile="read",tool="find",target="",outcome="ok")
    ask(300,False); ask(200,False); ask(100,True)
    item = lambda days,keep,ref,name:add("inventory_revision",days,keep,back="revision",kind="item",ref=ref,body=dict(name=name,category="Host",place="",reason="Checked"),actor="guide")
    item(1500,False,"camera","Old camera"); item(1000,False,"camera","Camera"); item(900,True,"camera","Sky camera"); item(300,True,"camera","Dome camera"); item(2000,True,"mast","Mast")
    return stay


kept, foreign = fill(tenant), fill(other); before = everything(); theirs = everything(other)

# Only an administrator sees and decides it. Only the values of the list, and never less than 30 days or one year.
for who in ("helper","visitor"):
    call("GET","/settings/history",code=403,by=who); call("GET","/settings/history/would",code=403,by=who)
    call("POST","/settings/history",dict(logs=30,versions=None,revision=0),403,who)
for wrong in (dict(logs=1),dict(logs=0),dict(logs="90"),dict(versions=30),dict(versions=0),dict(tenant=other)):
    call("POST","/settings/history",dict(logs=None,versions=None,revision=0)|wrong,422)
call("GET","/settings/history/would?logs=7",code=422); call("GET","/settings/history/would?versions=90",code=422)
for row in (dict(logs=1,versions=None),dict(logs=None,versions=30)):
    try: put("keep_choice",0,actor="guide",**row)
    except psycopg.errors.CheckViolation: continue
    raise AssertionError("the database itself refuses less")

# Without a choice nothing goes, only calls of assistants after 90 days as always.
shown = call("GET","/settings/history"); assert shown["choice"] is None and shown["last"] is None and shown["whole"] > 0
assert shown["parts"]["discovery_run"]["n"] == 12 and shown["parts"]["inventory_revision"]["label"] and set(shown["parts"]) == set(before)
schedule.forget(connect); now = everything(); assert {k for k in now if now[k] != before[k]} == {"agent_call"} and now["agent_call"] == kept["agent_call"]

# The page says before what goes, and exactly this goes. Looking removes nothing.
would = call("GET","/settings/history/would?logs=90&versions=730")["parts"]
assert {k:v["count"] for k,v in would.items()} == {k:len(now[k]-kept[k]) for k in now if now[k]-kept[k]}, would
assert call("GET","/settings/history/would")["parts"] == {} and everything() == now
assert set(call("GET","/settings/history/would?versions=730")["parts"]) == {"inventory_revision"}, "each choice for itself"
with connect() as db: facts, stock, gone = dots.stored(db,tenant), snapshot(db,tenant), runs.absent(db,tenant,dict(link={"lamp":{"target":"x"}},item={"x":{"name":"Lamp"}},source={"lamp":dict(name="Lamp",external="1",source="dome",observed=NOW.replace(year=2020))}),"unifi","dome")
call("POST","/settings/history",dict(logs=90,versions=730,revision=0)); assert everything() == now, "saving itself removes nothing"
call("POST","/settings/history",dict(logs=30,versions=365,revision=0),409)
schedule.forget(connect); after = everything()
for k in after: assert after[k] == kept[k], (k,"too much" if kept[k]-after[k] else "too little",len(after[k]),len(kept[k]))
schedule.forget(connect); assert everything() == after, "a second time removes nothing"

# What is true now did not change, and the other observatory chose nothing.
with connect() as db:
    assert dots.stored(db,tenant) == facts and snapshot(db,tenant)["item"] == stock["item"]
    again = runs.absent(db,tenant,dict(link={"lamp":{"target":"x"}},item={"x":{"name":"Lamp"}},source={"lamp":dict(name="Lamp",external="1",source="dome",observed=NOW.replace(year=2020))}),"unifi","dome")
    assert [a["last_seen"] for a in again] == [a["last_seen"] for a in gone] and gone, "when it was seen last stays true"
assert {k:v for k,v in everything(other).items() if k != "agent_call"} == {k:v for k,v in theirs.items() if k != "agent_call"}

# It is written down who chose what, and what went. Forever keeps also the calls of assistants.
shown = call("GET","/settings/history"); assert shown["choice"]["actor"] == "guide" and (shown["choice"]["logs"],shown["choice"]["versions"]) == (90,730) and shown["last"]["count"] == sum(v["count"] for v in would.values())
with connect() as db: assert db.execute("SELECT settings FROM integration_event WHERE tenant=%s AND app_id='history'",(tenant,)).fetchone()["settings"] == dict(logs=90,versions=730)
call("POST","/settings/history",dict(logs=None,versions=None,revision=shown["revision"])); shown = call("GET","/settings/history"); assert shown["choice"]["logs"] is None
assert [(c["actor"],c["logs"],c["versions"]) for c in shown["choices"]] == [("guide",None,None),("guide",90,730)], "newest first, with who and when"
old = [put("agent_call",400+i,caller="Vega",name="Vega",way="token",profile="read",tool="find",target="",outcome="ok") for i in range(2)]
schedule.forget(connect); assert set(old) <= left("agent_call"); assert client.get("/keeping.js").status_code == 401
print("PASS history is kept as long as an administrator chose, and what is true now always stays")
