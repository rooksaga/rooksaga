"""The program of an invented star club does things by itself. What fails for an hour, or never ends, is one task for the administrators."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("keeper","editor"),("helper","reviewer"),("visitor","reader"))}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=login,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(accounts))
from api import app
from core import schedule

client = TestClient(app)
START = datetime(2026,12,23,12,tzinfo=timezone.utc)
SECRET = "fixture-secret at 192.0.2.8"


class Clock(datetime):
    """The time of the schedule. Each step says how many minutes after the start it is."""
    minutes = 0

    @classmethod
    def now(cls, tz=None):
        return START+timedelta(minutes=cls.minutes)


patch.object(schedule,"datetime",Clock).start()


def broken(*_):
    raise RuntimeError(SECRET)


def run(minutes, work, *names):
    Clock.minutes = minutes
    return [schedule.attempt(n,work) for n in names]


def tasks(minutes=None, by="guide"):
    Clock.minutes = Clock.minutes if minutes is None else minutes
    r = client.get("/tasks",auth=(by,login))
    assert r.status_code == 200 and SECRET not in r.text and "192.0.2.8" not in r.text and not r.json()["missing"], r.text[:300]
    return [t for t in r.json()["tasks"] if t["kind"] == "timed"]


# Nothing fails. Then one fails at every try, and after an hour it is one task.
assert tasks() == [] and schedule.stuck() == []
for minute in range(60):
    assert run(minute,broken,"Moon phases") == ["error"]
assert tasks(59) == []
run(60,broken,"Moon phases")
task, = tasks()
assert task["title"] == "“Moon phases” does not work" and "RuntimeError" in task["ask"] and task["since"] == "2026-12-23" and task["mine"] and task["priority"] == "Normal", task
# It stays the same task, so what somebody put aside stays aside.
run(75,broken,"Moon phases")
assert tasks()[0]["version"] == task["version"]
# Only administrators of this organization get it.
assert not any(tasks(by=n) for n in ("keeper","helper","visitor","elsewhere"))

# It works again, and the task is gone. If it fails later, a new hour begins.
assert run(76,lambda:"seen","Moon phases") == ["seen"] and tasks() == []
run(80,broken,"Moon phases"); run(139,broken,"Moon phases")
assert tasks() == []
run(140,broken,"Moon phases")
assert tasks()[0]["version"] != task["version"]
# What nobody tries any more, such as a source that was turned off, is no problem of today. And its old failures do not count later.
assert len(tasks(199)) == 1 and tasks(200) == []
run(300,broken,"Moon phases")
assert tasks() == []
run(301,lambda:None,"Moon phases")

# Many that fail are one task that names them all.
five = ["Comets","Lamps","Orbits","Tides","Visitors"]
for minute in (400,430,460):
    run(minute,broken,*five)
task, = tasks()
assert task["title"] == "5 things that run by themselves do not work" and all(n+" (RuntimeError)" in task["ask"] for n in five) and task["count"] == 5, task
run(461,lambda:None,*five[1:])
assert tasks()[0]["title"] == "“Comets” does not work"
run(462,lambda:None,"Comets")
assert tasks() == [] == schedule.stuck()


# What began and does not end is named while it lasts, and only the part that hangs.
def inner():
    assert tasks(559) == []
    return tasks(560)


task, = run(500,lambda:schedule.attempt("Reading the north tower",inner),"Reading the towers")[0]
assert task["title"] == "“Reading the north tower” does not end" and "waits" in task["ask"], task
assert tasks() == [] and not schedule.DOING

# Two that do the same at the same moment never disturb each other.
assert schedule.attempt("Tides",lambda:schedule.attempt("Tides",lambda:"inner")) == "inner" and not schedule.DOING

# A source that breaks is named itself, because the others of the same work go on.
plans = [dict(provider="node64",connection=c) for c in ("north","south")]
seen = []


class Database:
    def __enter__(self): return self
    def __exit__(self, *_): pass
    def execute(self, *_): return self
    def fetchall(self): return plans


def due(connect, organization, provider, connection):
    seen.append(connection)
    return broken() if connection == "north" else "complete"


with patch.object(schedule,"run_due",due):
    for minute in (600,630,660):
        Clock.minutes = minute
        assert schedule.attempt("Reading the sources",schedule.tick,Database) == {("node64","north"):"error",("node64","south"):"complete"}
assert seen == ["north","south"]*3 and [n for n,_,_ in schedule.stuck()] == ["Reading Node64 · north"], schedule.stuck()
assert client.get("/timed.js",auth=("guide",login)).status_code == 200
print("PASS what runs by itself and keeps failing is one task for the administrators, and nobody else hears of it")
