"""Scheduled checks of an invented observatory. They look and report, and never write to the inventory."""
import json
import logging
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

private = tempfile.TemporaryDirectory()
os.environ["NODE64_PRIVATE_DIR"] = private.name
import httpx
from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
roles = dict(guide="administrator",helper="reviewer",visitor="reader")
accounts = {name:dict(tenant=tenant,token=token,role=role) for name,role in roles.items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts),NODE64_URL="https://observatory.invalid")
from api import app, connect
from apps import openrouter
from apps.node64.records import normalize
from core import runs, schedule

client = TestClient(app)
client.auth = ("guide",token)
origin = "https://observatory.invalid"
hosts = [dict(id="1",name="Star camera",address="192.0.2.8",group="Dome"),dict(id="2",name="Moon clock",address="192.0.2.9",group="Dome")]
reads, behave = [], {}


def source(_=None):
    reads.append(time.time())
    if behave.get("slow"):
        time.sleep(behave["slow"])
    if behave.get("error"):
        raise behave["error"]
    rows = list(normalize("monitor64_overview",dict(hosts=hosts),origin))
    return rows, {"monitor64_overview":str(len(rows))+behave.get("note","")}


def post(path, body, code=200):
    response = client.post(path,headers={"X-Rooksaga":"1"},json=body)
    assert response.status_code == code, (path,response.status_code,response.text)
    return response.json()


def state():
    return client.get("/inventory").json()


def app_action(action, **settings):
    revision = next(a for a in client.get("/apps").json()["apps"] if a["id"]=="node64")["revision"]
    return post("/apps/node64/"+action,dict(revision=revision,settings=settings))


def show():
    response = client.get("/inventory/schedule?provider=node64")
    assert response.status_code == 200, response.text
    return response.json()


def turn(action, code=200, minutes=60, revision=None):
    return post("/inventory/schedule",dict(provider="node64",action=action,minutes=minutes,
                                          revision=show()["revision"] if revision is None else revision),code)


def scan(code=200):
    return post("/inventory/discover",{},code)


def past(hours, outcome="complete", trigger="schedule"):
    """An earlier run, so that no test has to wait."""
    with connect() as db:
        db.execute("""INSERT INTO discovery_run(tenant,provider,actor,started_at,finished_at,outcome,counts,missing,trigger)
            VALUES (%s,'node64','schedule',now(),now()-%s,%s,'{}','[]',%s)""",(tenant,timedelta(hours=hours),outcome,trigger))


def tick():
    return schedule.tick(connect).get(("node64",""))


def history():
    return client.get("/inventory/runs").json()["runs"]


patch("apps.node64.discover",source).start()
# The server is not there for the reading that connects the dots, so it neither counts as a read nor finds anything.
patch("apps.node64.dots",side_effect=OSError()).start()
no_model = patch.object(openrouter,"generate",side_effect=AssertionError("A schedule must not call a model")).start()

app_action("install")
def quiet(by="guide"):
    """The task that asks for a reading, if there is one."""
    client.auth = (by,token); found = [t for t in client.get("/tasks").json().get("tasks",[]) if t["kind"] == "source"]; client.auth = ("guide",token)
    assert len(found) < 2, found
    return found[0] if found else None


assert quiet() is None
app_action("enable")
# Connected and never read: an administrator is asked, nobody else.
assert quiet()["source"]["new"] and quiet()["mine"] and "was not read yet" in quiet()["title"] and quiet("helper") is quiet("visitor") is None
assert show()["state"] == "off" and not show()["ready"] and tick() is None and not reads

# Only after a complete preview by a person, with the settings of today.
turn("on",409)
behave["note"] = " (partial)"
scan()
assert quiet() is None, "Nobody is asked again right after a reading"
turn("on",409)
# A day later nobody knows what is new there. Then it is asked whether it goes on, and a no is kept.
regular = lambda: client.get("/inventory/findings").json()["sources"][0]["regular"]
past(20,trigger="person"); assert quiet() is None
past(30,trigger="person"); t = quiet(); assert not t["source"]["new"] and "only read when somebody asks" in t["title"] and not regular()
assert quiet("helper") is quiet("visitor") is None
turn("pause"); assert quiet() is None and show()["state"] == "paused" and not regular() and tick() is None
behave.clear()
scan()
assert show()["ready"]
turn("on",422,minutes=5)
turn("remove",422)
turn("pause",409)  # It is off already.
for name,code in (("helper",403),("visitor",403),("elsewhere",403)):
    client.auth = (name,token)
    assert client.get("/inventory/schedule").status_code == code
    post("/inventory/schedule",dict(provider="node64",action="on",minutes=60,revision=0),code)
client.auth = ("guide",token)
on = turn("on")
assert (on["state"],on["actor"],on["minutes"]) == ("on","guide",60) and regular()
turn("on",409,revision=0)
count = len(reads)
assert tick() == "not due" and len(reads) == count

# Due: it reads once, reports, and leaves the inventory as it is.
before = state()
past(2)
assert tick() == "complete" and len(reads) == count+1 and tick() == "not due"
run = history()[0]
assert (run["trigger"],run["actor"],run["plan"]) == ("schedule","schedule",{"review":2}) and run["id"]
assert "Star camera" not in json.dumps(run)
after = state()
assert after["revision"] == before["revision"] and after["item"] == before["item"] and after["source"] == before["source"]

# A linked record that disappears is counted, and its item stays.
row = next(r for r in scan()["rows"] if r["name"]=="Moon clock")
post("/inventory",dict(revision=state()["revision"],kind="link",ref=row["ref"],action="create",proof=row["proof"],reason="Shows the moon"))
gone = hosts.pop()
revision = state()["revision"]
for _ in range(2):
    past(2)
    assert tick() == "complete"
assert history()[0]["missing"] == 1 and state()["revision"] == revision
hosts.append(gone)

# Findings wait under Evidence until someone decides. Repeating a run stores nothing new.
def found(code=200):
    response = client.get("/inventory/findings")
    assert response.status_code == code, response.text
    return response.json()["sources"][0] if code == 200 else None


def stored():
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM discovery_finding WHERE tenant=%s",(tenant,)).fetchone()["n"]


def again(outcome="complete"):
    past(2)
    assert tick() == outcome


again()
assert [f["name"] for f in found()["findings"]] == ["Star camera"] and not found()["missing"]
star = found()["findings"][0]
assert star["fields"]["address"] == "192.0.2.8" and star["action"] == "review" and star["reason"]
count = stored()
again()
again()
assert stored() == count
hosts[0]["group"] = "Garden"
again()
changed = found()["findings"][0]
assert stored() == count+1 and changed["fields"]["group"] == "Garden" and changed["first_seen"] == star["first_seen"] < changed["changed"]
behave["note"] = " (partial)"
again("partial")
assert stored() == count+1 and found()["findings"][0]["reason"] == changed["reason"]
kept = hosts.pop(0)
again("partial")
assert len(found()["findings"]) == 1, "An incomplete run closes nothing"
behave.clear()
again()
assert not found()["findings"]
hosts.insert(0,kept)
again()
assert len(found()["findings"]) == 1
row = next(r for r in scan()["rows"] if r["name"]=="Star camera")
post("/inventory",dict(revision=state()["revision"],kind="link",ref=row["ref"],action="create",proof=row["proof"],reason="Sees stars"))
assert not found()["findings"], "Decided findings leave at once"
for name,code in (("helper",403),("visitor",403),("elsewhere",403)):
    client.auth = (name,token)
    found(code)
client.auth = ("guide",token)

# Failures wait longer each time, and never repeat what the source said.
behave["error"] = httpx.ConnectError("fixture-secret at https://observatory.invalid")
past(2)
assert tick() == "failed" and tick() == "not due"
moment = datetime.now(timezone.utc)
plan = dict(minutes=60,recorded_at=moment)
runs_ = lambda n: [dict(outcome="failed",finished_at=moment)]*n+[dict(outcome="complete",finished_at=moment)]
assert [(schedule.next_run(plan,runs_(n))-moment).total_seconds()/60 for n in (0,1,2,3,9)] == [60,120,240,480,1440]


class Capture(logging.Handler):
    messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


logging.getLogger("rooksaga.schedule").addHandler(Capture())
behave["error"] = AttributeError("fixture-secret")
past(3)
past(3)
assert tick() == "failed"
assert Capture.messages and "fixture-secret" not in str(Capture.messages)+json.dumps(history(),default=str)
behave.clear()

# Two workers, one read. A worker that died leaves nothing locked.
past(2)
behave["slow"] = 1
count = len(reads)
with ThreadPoolExecutor(2) as pool:
    results = sorted(pool.map(lambda _: tick(),range(2)))
assert results[1] in ("complete","not due") and "complete" in results and len(reads) == count+1, results
behave.clear()
past(2)
dead = connect()
dead.autocommit = True
dead.execute("SELECT pg_advisory_lock(hashtext(%s),hashtext(%s))",(tenant,"schedule:node64:"))
assert tick() == "busy"
dead.close()
for _ in range(20):
    result = tick()
    if result != "busy":
        break
    time.sleep(.1)
assert result == "complete"

# A person's preview counts, so the source is not read twice.
past(2)
scan()
assert tick() == "not due"

# Paused means paused.
turn("pause")
past(2)
count = len(reads)
assert tick() is None and show()["state"] == "paused" and show()["next"] is None and len(reads) == count

# A changed mapping or app ends the approval before the source is read.
scan()
turn("on")
post("/inventory",dict(revision=state()["revision"],kind="mapping",ref="hosts",category="Host"))
assert show()["state"] == "stopped" and "changed" in show()["reason"] and not show()["ready"]
past(2)
count = len(reads)
t = quiet(); assert not t["source"]["new"] and "not read by itself any more" in t["title"] and t["source"]["minutes"] == show()["minutes"]
assert tick() == "stopped" and tick() is None and len(reads) == count
assert quiet()["source"] == t["source"]
turn("on",409)
scan()
turn("on")
# The order of the sources only says which value is shown, so the check goes on.
post("/inventory",dict(revision=state()["revision"],kind="policy",category="Host",name="group",target="Manual"))
assert show()["state"] == "on"
app_action("disable")
past(2)
count = len(reads)
assert tick() == "stopped" and len(reads) == count

# Another organization's schedule is never run here, and one broken connection does not stop the check.
with connect() as db:
    schedule.write(db,"other-"+tenant,"node64","","on",60,"x",history()[0]["id"],"elsewhere")
assert tick() is None and not no_model.called
with patch.object(schedule,"run_due",side_effect=RuntimeError("fixture-secret")), connect() as db:
    schedule.write(db,tenant,"node64","","on",60,"x",history()[0]["id"],"guide")
    db.commit()
    assert tick() == "error"
assert "fixture-secret" not in str(Capture.messages)

# The worker starts with the application and ends with it.
started = []
with patch.object(schedule,"TICK",.05), patch.object(schedule,"WORK",[("Count",lambda c: started.append(1))]):
    with TestClient(app):
        time.sleep(.4)
    time.sleep(.1)
    count = len(started)
    time.sleep(.2)
    assert count and len(started) == count

# One that fails is named in the log and never keeps the others from their work, neither before nor after it. What is old goes once a day.
def broken(c):
    raise RuntimeError("fixture-secret")


def lap(forget):
    """What runs in the first minutes, with work that fails in the middle."""
    ran, forgot = [], []
    note = lambda name:lambda c:ran.append((name,c is connect))
    with patch.object(schedule,"TICK",.01), patch.object(schedule,"WORK",[("Lamp",note("Lamp")),("Moon",broken),("Backup",note("Backup"))]), \
            patch.object(schedule,"forget",lambda c:(forgot.append(1),forget(c))):
        with TestClient(app):
            for _ in range(300):
                if len(ran) >= 6:
                    break
                time.sleep(.01)
    assert ran[:6] == [("Lamp",True),("Backup",True)]*3, ran[:6]
    return len(forgot)


Capture.messages.clear()
assert lap(lambda c:None) == 1 and "Moon failed: RuntimeError" in Capture.messages and "fixture-secret" not in str(Capture.messages), Capture.messages[:3]
assert lap(broken) >= 3, "it tries again until it worked"

# Every name stands for one thing, so that the log is clear.
with patch.object(schedule,"WORK",[]):
    schedule.bring("Lamp",broken)
    for name,work in (("Lamp",broken),("Moon",None)):
        try:
            schedule.bring(name,work)
        except ValueError:
            continue
        raise AssertionError("brought: "+name)

# What follows a reading gets it from a person and from the schedule, and a problem there spoils neither.
told = []
with patch.object(runs,"AFTER",[lambda c,*said:told.append(said),lambda c,*said:broken(c),lambda c,*said:told.append("after")]):
    app_action("enable")
    scan()
    assert told == [(tenant,"guide","node64"),"after"], told
    turn("on")
    past(2)
    assert tick() == "complete" and told[2:] == [(tenant,"schedule","node64"),"after"], told
print("PASS scheduled checks look, report, stop and never write to the inventory")
