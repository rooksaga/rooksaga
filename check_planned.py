"""An invented club plans to replace a disk. The clock changes the state, at the start and at the end, and nobody has to."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="administrator")}))
from core import hours, live, planned
from api import app, connect
from core.inventory import lifecycle, resolve, snapshot
from core import week

client = TestClient(app)
now = datetime.now(timezone.utc).replace(microsecond=0)
at = lambda h:(now+timedelta(hours=h)).isoformat()


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"},**({} if method != "GET" else {}))
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"]),code).get("ref")


def plan(first, last, items_, code=200, by="guide", **more):
    return call("POST","/planned",dict(starts=at(first),ends=at(last),items=items_,why="Replace a disk") | more,code,by)


def page(by="guide", a=-24, b=24*6):
    from urllib.parse import quote
    return call("GET",f"/planned?start={quote(at(a))}&end={quote(at(b))}",by=by)


def seen(when):
    """The snapshot as it is at another moment. Nothing is written in between."""
    with connect() as db:
        state = snapshot(db,tenant)
        for i in state["item"].values():
            i.pop("window",None)
        planned.attach(state,planned.read(db,tenant),now+timedelta(hours=when)); resolve(state)
        return state


def rows():
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM inventory_revision WHERE tenant=%s",(tenant,)).fetchone()["n"]


store = save("item",name="Picture store",category="Storage system"); vault = save("item",name="Copy vault",category="Virtual machine"); album = save("item",name="Album",category="Business service"); lamp = save("item",name="Lamp",category="Host")
save("relation",subject=vault,name="runs on",target=store); save("relation",subject=album,name="depends on",target=vault)
# Before saving: whom it touches. Only administrators plan, and only what makes sense.
look = call("POST","/planned/look",dict(starts=at(2),ends=at(4),items=[store])); assert look == dict(services=["Album"],later="",others=["Copy vault"],rests=False,allowed=None,may_use=dict(groups=[],unknown=["Album"]))
for bad in (dict(ends=at(1)),dict(starts=at(-9),ends=at(-8)),dict(ends=at(24*40)),dict(items=["nothing"]),dict(items=[]),dict(why=" "),dict(starts="2027-01-01T10:00"),dict(party="nobody")):
    plan(2,4,[store],422,**bad)
plan(2,4,[store],403,"visitor"); before = rows()
one = plan(2,4,[store,lamp]); w, = page("visitor")["windows"]
assert (w["state"],[i["name"] for i in w["items"]],w["services"],w["others"]) == ("planned",["Picture store","Lamp"],["Album"],["Copy vault"]) and page("far")["windows"] == []

# The state follows the clock. Nothing was written for it, before, during or after.
assert {lifecycle(seen(h)["item"][k]) for h in (0,3,5) for k in (store,vault,lamp)} == {"active"} and rows() == before, "the lifecycle never changes by the clock"
assert [k in (store,lamp) and "window" in seen(3)["item"][k] for k in (store,vault,lamp)] == [True,False,True] and not any("window" in seen(h)["item"][store] for h in (0,5))
should = lambda h:{k:v["state"] for k,v in planned.should(seen(h),now+timedelta(hours=h)).items()}
assert should(3) == {store:"maintenance",vault:"maintenance",album:"maintenance",lamp:"maintenance"} and should(0) == should(5) == {}
# What a tool sees is compared with it: silent is as planned inside of the window, and an outage after it.
silent, broken = live.answer("problem",says="No answer",since=at(2.1),silent=True), live.answer("problem",says="Disk full")
judge = lambda h,k,a:hours.compared(seen(h),k,a,now+timedelta(hours=h))
assert judge(3,vault,silent)["planned"] and judge(3,vault,silent)["says"].startswith("In maintenance until ") and judge(3,vault,broken) == broken and judge(5,vault,silent) == silent
# A person who saves the CI while the window runs does not save the state with it.
running = plan(-1,1,[vault]); assert call("GET","/inventory")["item"][vault]["window"]["why"] == "Replace a disk" and call("GET","/inventory")["should"][album]["state"] == "maintenance"
assert call("GET","/inventory/impact/"+store)["affected"][0]["state"] == "active" and {p["part"]:p["value"] for p in call("GET","/inventory")["item"][vault]["plan"]}["monitored"] == "muted"
row = next(r for r in call("GET","/overview?view=everything")["look_after"]["rows"] if r["id"] == vault) if "rows" in call("GET","/overview?view=everything")["look_after"] else None; assert row is None or row["now"].startswith("In maintenance until ")
save("item",ref=vault,name="Copy vault",category="Virtual machine",reason="New words")
with connect() as db:
    assert "life" not in db.execute("SELECT body FROM inventory_revision WHERE tenant=%s AND ref=%s ORDER BY revision DESC LIMIT 1",(tenant,vault)).fetchone()["body"]
near = call("GET","/inventory/dots/"+album)["window"]; assert near["running"] and near["of"] == ["Copy vault"] and near["why"] == "Replace a disk"
# A state that a person chose is stronger than the clock.
call("GET","/auth/me"); find = lambda:next(a for a in call("GET","/people/accounts") if a["account"] == "guide")
if find()["state"] != "linked":
    call("POST","/people/accounts",dict(account="guide",revision=find()["id"],action="new",name="guide"))
save("item",ref=lamp,action="life",life="dormant",reason="Winter",until=str((now+timedelta(days=60)).date()),party=str(find()["person"]))
assert lifecycle(seen(3)["item"][lamp]) == "dormant" and should(3)[lamp] == "maintenance", "two levels, side by side"

# While it runs, only the end changes. Done early means over now, and before the start it is called off. What is closed stays closed.
call("POST","/planned",dict(record=running["record"],revision=1,starts=at(-2),ends=at(3),items=[vault],why="Longer"),422); call("POST","/planned",dict(record=running["record"],revision=9,starts=at(-1),ends=at(3),items=[vault],why="Longer"),409)
call("POST","/planned",dict(record=running["record"],revision=1,starts=at(-1),ends=at(3),items=[vault],why="Longer")); assert next(w for w in page()["windows"] if w["record"] == running["record"])["why"] == "Longer"
assert call("POST",f"/planned/{running['record']}/stop",dict(revision=2))["state"] == "over" and "window" not in call("GET","/inventory")["item"][vault]
assert call("POST",f"/planned/{one['record']}/stop",dict(revision=1))["state"] == "called off" and page()["windows"] == []
call("POST",f"/planned/{one['record']}/stop",dict(revision=2),409); call("POST",f"/planned/{running['record']}/stop",dict(revision=3),409); call("POST",f"/planned/{uuid4()}/stop",dict(revision=1),404); call("POST",f"/planned/{one['record']}/stop",dict(revision=1),403,"far")
assert [w["state"] for w in call("GET","/planned/item/"+vault,by="visitor")["windows"]] == ["over"] and [w["state"] for w in call("GET","/planned/item/"+store)["windows"]] == ["called off"]

# A maintenance window is a permission. All that need the thing have to agree, it warns and forbids nothing, and it changes no state.
begin = (now+timedelta(days=2)).replace(hour=2,minute=0,second=0); day = week.DAYS[begin.weekday()]; o = lambda h:(begin+timedelta(hours=h)-now)/timedelta(hours=1)
look = lambda a,b,ref=store:call("POST","/planned/look",dict(starts=at(a),ends=at(b),items=[ref]))["allowed"]
assert look(2,3) is None; save("item",422,name="x",category="Host",fields=dict(maintenance_window="at night"))
save("item",ref=vault,name="Copy vault",category="Virtual machine",fields=dict(maintenance_window=f"{day} 02:00-06:00 (UTC)")); save("item",ref=album,name="Album",category="Business service",fields=dict(maintenance_window=f"{day} 04:00-08:00 (UTC)"))
assert look(o(2),o(4))["inside"] and {b["name"] for b in look(o(2),o(4))["by"]} == {"Copy vault","Album"}
r = look(o(0),o(2)); assert not r["inside"] and datetime.fromisoformat(r["next"]) == begin+timedelta(hours=2), r
assert look(o(2),o(5))["next"] is None and look(o(0),o(2),lamp) is None and look(o(5),o(6),album)["inside"], "too long, nobody said, and only what stands above counts"
plan(o(0),o(2),[store]); w = page()["windows"][0]; assert w["allowed"]["inside"] is False, "outside of it is said, not refused"
assert judge(o(3),vault,silent) == silent and "maintenance" not in {v["state"] for v in planned.should(seen(o(3)),now+timedelta(hours=o(3))).values()}, "an empty window is no outage"
call("POST",f"/planned/{w['record']}/stop",dict(revision=1)); save("item",ref=vault,name="Copy vault",category="Virtual machine"); save("item",ref=album,name="Album",category="Business service")

# The end is not known: somebody has to look again, it runs until it is ended, and on that day it is a task.
plan(-2,24*10,[vault],422,open=True); plan(-2,24*400,[vault],422,open=True,party=str(find()["person"]))
long_ = plan(-2,24*10,[vault],open=True,party=str(find()["person"]),why="Wait for a new board"); w = next(w for w in page()["windows"] if w["record"] == long_["record"])
assert w["open"] and w["state"] == "running" and call("GET","/inventory")["should"][vault] == dict(state="maintenance",until=None,says="In maintenance, the end is not known")
assert should(24*9)[vault] == should(24*30)[vault] == "maintenance" and judge(24*30,vault,silent)["planned"] and not [x for x in call("GET","/tasks")["tasks"] if "new board" in x["ask"]]
with connect() as db:
    db.execute("INSERT INTO outage_window(tenant,record,revision,starts,ends,why,party,items,open_end,actor) SELECT tenant,record,2,starts,now()-interval '1 minute',why,party,items,true,actor FROM outage_window WHERE tenant=%s AND record=%s",(tenant,long_["record"]))
assert [x["title"] for x in call("GET","/tasks")["tasks"] if "new board" in x["ask"]] == ["Copy vault"] and call("GET","/inventory")["should"][vault]["state"] == "maintenance"
assert call("POST",f"/planned/{long_['record']}/stop",dict(revision=2))["state"] == "over" and vault not in call("GET","/inventory")["should"] and not [x for x in call("GET","/tasks")["tasks"] if "new board" in x["ask"]]

# With operating times: rest is no outage, a window in the time of rest is noticed by nobody, and a window is no missed time.
hour = now.replace(minute=0,second=0); day = hour.strftime("%H:00"); stop = (hour+timedelta(hours=6)).strftime("%H:00")
save("item",ref=store,name="Picture store",category="Storage system",fields=dict(operating_times=f"Daily {day}-{stop} (UTC)"))
assert call("POST","/planned/look",dict(starts=at(10),ends=at(12),items=[store]))["rests"] is True and call("POST","/planned/look",dict(starts=at(2),ends=at(12),items=[store]))["rests"] is False
lane, = [l for l in page()["lanes"] if l["item"] == store]; assert lane["follow"] == ["Album","Copy vault"] and len(lane["runs"]) in (7,8) and not any(l["item"] == vault for l in page(a=24,b=48)["lanes"])
gone = datetime.fromisoformat(at(-48)); lost = lambda:hours.missed(seen(0),store,gone,now); full = lost(); assert timedelta(hours=11) < full < timedelta(hours=14), full
with connect() as db:
    db.execute("INSERT INTO outage_window(tenant,record,revision,starts,ends,why,items,actor) VALUES (%s,%s,1,%s,%s,'Moved it',%s,'guide')",(tenant,uuid4(),hour-timedelta(days=1),hour-timedelta(days=1)+timedelta(hours=4),[store]))
assert full-lost() == timedelta(hours=4) and planned.should(seen(8),now+timedelta(hours=8))[album]["state"] == "resting"
print("PASS the clock changes the state, rest is no outage, and nothing has to be switched back")
