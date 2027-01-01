"""An invented club switches its picture store off at night. The monitoring does not know it, and that becomes one task."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from features import alerts
from core import hours, live
from api import app, connect
from core.inventory import snapshot
from apps import node64

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(kind=kind,reason="Invented club",revision=call("GET","/inventory")["revision"],**body))["ref"]


at = lambda text:datetime.fromisoformat(text).astimezone(timezone.utc)
night, evening = at("2026-12-23T02:00+00:00"), at("2026-12-23T18:00+00:00")
store = save("item",name="Picture store",category="Storage system",fields=dict(operating_times="Daily 17:00-23:00 (UTC)"))
vault = save("item",name="Copy vault",category="Virtual machine"); save("relation",subject=vault,name="depends on",target=store)
game = save("item",name="Game corner",category="Virtual machine",fields=dict(operating_times="On demand"))
lamp = save("item",name="Dome lamp",category="Host")
silent, calm = live.answer("problem","2026-12-22T23:01:00+00:00",silent=True,in_maintenance=False), live.answer("unknown",silent=True,in_maintenance=True)
disk = live.answer("problem",says="Disk 2 fails",in_maintenance=False)
source = dict(provider="node64",connection="",title="Night watcher"); every = [store,vault,game,lamp]
state = lambda:call("GET","/inventory")
mine = lambda:{t["title"]:t for t in call("GET","/tasks")["tasks"] if t["kind"] == "alerts"}


def look(said, now, error=""):
    asked = []
    def question(t, s, wanted):
        asked.append(set(wanted)); return now, {} if error else {k:v for k,v in said.items() if k in wanted}, error
    with patch.object(live,"question",question), patch.object(live,"able",lambda db,t,wide=False:[source]):
        alerts.look(connect,tenant,now)
        return mine(), asked


# What rests is expected, with the moment it starts again, and is no problem. A measured problem stays one.
s, real = state(), hours.compared
def page(said, now, s=s):
    with patch.object(live,"question",lambda t,a,w:(now,said,"")), patch.object(hours,"compared",lambda x,k,a,n=None,runs=():real(x,k,a,now,runs)):
        return live.whole(tenant,s,every,source)
r = page({store:silent,vault:silent,game:silent,lamp:silent},night)
assert [x["name"] for x in r["rows"]] == ["Dome lamp"] and [x["name"] for x in r["planned"]] == ["Copy vault","Game corner","Picture store"] == sorted(x["name"] for x in r["planned"]) and r["expected"] == 3
assert "2026-12-23T17:00Z" in next(x for x in r["planned"] if x["item"] == store)["says"] and "on demand" in next(x for x in r["planned"] if x["item"] == game)["says"]
assert {x["name"] for x in page({store:disk},night)["rows"]} == {"Picture store"}
# Five minutes after the end of the plan and of the time to start, the same alert counts.
r = page({store:silent},at("2026-12-23T17:19+00:00")); assert not r["rows"] and r["planned"][0]["says"].startswith("Starting")
assert page({store:silent},at("2026-12-23T17:25+00:00"))["rows"][0]["state"] == "problem"
# In a planned outage silence belongs to it, a failing disk does not, and the page says that somebody works on it.
now = datetime.now(timezone.utc); work = s | {"item":json.loads(json.dumps(s["item"]))}
from core import planned
planned.attach(work,[dict(record="w",starts=now-timedelta(hours=1),ends=now+timedelta(hours=1),off=False,open=False,items=[lamp],why="New fan")])
r = page({lamp:disk},now,work); assert [(x["name"],x["work"]) for x in r["rows"]] == [("Dome lamp","New fan")] and not r["planned"]
r = page({lamp:silent},now,work); assert not r["rows"] and "In maintenance until" in r["planned"][0]["says"]
assert alerts.cause(work,lamp,now) is None

# By day nobody is asked about the store. At night only about what rests, never about the lamp.
found, asked = look({k:silent for k in every},evening); assert asked == [{game}] and set(found) == {"Game corner"}, (found,asked)
assert "runs on demand" in found["Game corner"]["ask"] and "Night watcher does not know" in found["Game corner"]["ask"]
found, asked = look({k:silent for k in every},night); assert asked == [{store,vault,game}] and set(found) == {"Game corner","Picture store"}, (found,asked)
assert "Daily 17:00-23:00 (UTC)" in found["Picture store"]["ask"] and "The same for Copy vault." in found["Picture store"]["ask"]
# Three nights lead to one task and not to three, and to no further row.
with connect() as db:
    count = lambda:db.execute("SELECT count(*) AS n FROM alert_gap WHERE tenant=%s",(tenant,)).fetchone()["n"]
    n = count()
    for day in (1,2):
        found, _ = look({k:silent for k in every},night+timedelta(days=day)); assert len(found) == 2
    assert count() == n == 2
# Just after the end of the hours the tool may not have noticed. A tool that failed or does not say how it is changes nothing.
assert not look({store:silent},at("2026-12-23T23:10+00:00"))[1][0] & {store,vault}
assert set(look({},night,"No answer")[0]) == {"Game corner","Picture store"} and set(look({store:live.answer("off"),game:live.answer("off")},night)[0]) == {"Game corner","Picture store"}
# By day the store is not asked about, and its task stays.
assert set(look({game:silent},evening)[0]) == {"Game corner","Picture store"}
# It goes away when the tool knows it, and comes back when it does not.
assert set(look({store:calm,vault:calm,game:silent},night)[0]) == {"Game corner"}
assert set(look({store:silent,vault:calm,game:silent},night)[0]) == {"Game corner","Picture store"}
# A tool that does not watch it any more needs nothing.
assert set(look({game:silent,lamp:silent} | {vault:calm},night)[0]) == {"Game corner"}
# "Leave it so" counts for good, and only from somebody who has the task.
key = found["Game corner"]["key"]
with patch.object(live,"able",lambda db,t,wide=False:[source]):
    call("POST","/tasks/alerts",dict(key=key),403,"visitor"); call("POST","/tasks/alerts",dict(key="alerts:node64::nothing"),409); call("POST","/tasks/alerts",dict(key=key)); assert not mine()
    call("POST","/tasks/alerts",dict(key=key),409)
assert not look({game:silent},night)[0]
# Without a plan there is nothing to enter.
look({store:silent},night); save("item",ref=store,name="Picture store",category="Storage system")
with patch.object(live,"able",lambda db,t,wide=False:[source]): assert not mine()
# The monitoring says itself whether it knows. A host that it does not watch says nothing about that.
host = dict(id=1,state="crit",unreachable=True,services=4)
assert node64.judged(host,"",[])["in_maintenance"] is False and node64.judged(host | dict(maintenance=True),"",[])["in_maintenance"] is True and node64.judged(host | dict(paused=True),"",[])["in_maintenance"] is None
# No tool is named, and nothing is ever written into one.
text = open("features/alerts/__init__.py").read().casefold(); assert not [w for w in ("proxmox","unifi","node64","httpx") if w in text]
print("PASS expected alerts are named, and monitoring that does not know the plan becomes one task")
