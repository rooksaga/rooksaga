"""Read a source again on its own, after an administrator allowed it. Off for every connection at first.

A scheduled run looks and reports. It never changes the inventory and never calls a model.
The database holds everything it needs, so a restart loses nothing and two workers never read
the same connection at the same time."""
import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core import autopilot, clock, dots, findings, runs
from core.providers import APPS, FIRST, LABELS, connections
from apps.kit import digest
from core.appstate import current
from core.rights import manager

INTERVALS = (60, 360, 1440)
TICK = 60
FRESH = timedelta(hours=24)
WORKER = "schedule"
log = logging.getLogger("rooksaga.schedule")
# (name, function): what Rooksaga does by itself. api.py brings it, and every minute each one is asked in this order.
WORK = []
# So long something may fail or take before a person hears about it. A server that restarts is back long before.
LONG = timedelta(hours=1)
# Name → since when it fails, the last try and the kind of error. And name → when it began, for what is being done right now.
# Only in memory: it is the state of this program, and after a start everything is tried anew.
FAILING, DOING = {}, {}


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    action: str
    minutes: int = 360
    revision: int = Field(ge=0)


def basis(state, config):
    """Fingerprint of everything an administrator relied on: the connection and the mapping. The order of the sources only says which
    value is shown, and an administrator sets it on purpose, so it is no part of it. Each change to an app or one of its connections raises its revision."""
    rules = sorted((kind,ref,row["revision"]) for kind in ("mapping",) for ref,row in state[kind].items())
    return digest([config["revision"], config["enabled"], rules])


def latest(db, tenant, provider, connection):
    return db.execute("""SELECT * FROM discovery_schedule WHERE tenant=%s AND provider=%s AND connection=%s
        ORDER BY id DESC LIMIT 1""",(tenant,provider,connection)).fetchone()


def last_runs(db, tenant, provider, connection):
    return db.execute("""SELECT id,trigger,basis,outcome,finished_at,problem,now() AS now FROM discovery_run
        WHERE tenant=%s AND provider=%s AND connection=%s AND trigger<>'agent' ORDER BY id DESC LIMIT 10""",
        (tenant,provider,connection)).fetchall()


def next_run(plan, history):
    """After failures the pause doubles, up to one day. A run by a person counts too, so a source is not read twice."""
    if not history:
        return plan["recorded_at"]
    failed = 0
    for run in history:
        if run["outcome"] != "failed":
            break
        failed += 1
    minutes = min(plan["minutes"] * 2**failed, max(1440, plan["minutes"]))
    return history[0]["finished_at"] + timedelta(minutes=minutes)


def write(db, tenant, provider, connection, state, minutes, mark, run_id, actor, reason=""):
    db.execute("""INSERT INTO discovery_schedule(tenant,provider,connection,state,minutes,basis,run_id,actor,reason)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(tenant,provider,connection,state,minutes,mark,run_id,actor,reason))


def simulated(db, tenant, provider, connection, mark):
    """The complete preview by a person that an approval is based on, if there is a recent one for these settings."""
    return db.execute("""SELECT id FROM discovery_run WHERE tenant=%s AND provider=%s AND connection=%s
        AND trigger='person' AND outcome='complete' AND basis=%s AND finished_at>now()-%s
        ORDER BY id DESC LIMIT 1""",(tenant,provider,connection,mark,FRESH)).fetchone()


def run_due(connect, tenant, provider, connection):
    """One scheduled run, if it is still due. Returns what happened."""
    from core.inventory import simulate, snapshot
    with connect() as lease:
        # The lock belongs to this database session. If the worker dies, it is free again.
        lease.autocommit = True
        if not lease.execute("SELECT pg_try_advisory_lock(hashtext(%s),hashtext(%s)) AS ok",
                             (tenant,"schedule:"+provider+":"+connection)).fetchone()["ok"]:
            return "busy"
        with connect() as db:
            plan = latest(db,tenant,provider,connection)
            history = last_runs(db,tenant,provider,connection)
            now = db.execute("SELECT now() AS now").fetchone()["now"]
            if not plan or plan["state"] != "on" or next_run(plan,history) > now:
                return "not due"
            state = snapshot(db,tenant)
            config = current(db,tenant,provider)
            if basis(state,config) != plan["basis"]:
                write(db,tenant,provider,connection,"stopped",plan["minutes"],plan["basis"],plan["run_id"],WORKER,
                      "The connection or a mapping changed. Preview again and turn it on.")
                return "stopped"
        user = SimpleNamespace(tenant=tenant,subject=WORKER)
        result = None
        # No transaction is open while the source is read.
        try:
            result = simulate(state,config,provider,connection)
            outcome, problem, missing = result["judged"]
            counts, summary = result["status"], runs.summary(result["plan"])
        except HTTPException as exc:
            outcome, problem, missing, counts, summary = "failed", str(exc.detail), [], {}, {}
        except Exception as exc:
            # Only the type. A message can repeat an address or an answer.
            log.error("Scheduled run failed: %s, %s", provider, type(exc).__name__)
            outcome, problem, missing, counts, summary = "failed", "Unexpected answer from the source.", [], {}, {}
        with connect() as db:
            run_id = runs.record(db,user,provider,connection,now,outcome,problem,counts,missing,
                                 trigger="schedule",basis=plan["basis"],plan=summary)
        if outcome != "failed":
            try:
                autopilot.settled(result,autopilot.after_run(connect,tenant,provider,connection,run_id,result,scheduled=True))
            except Exception as exc:
                # Nothing of it was saved. The findings wait for a person, as without autopilot.
                log.error("Autopilot failed: %s, %s", provider, type(exc).__name__)
        with connect() as db:
            if outcome != "failed":
                findings.keep(db,tenant,provider,connection,run_id,outcome,result["rows"],result["plan"],result["moved"])
        if outcome != "failed":
            runs.follow(connect,tenant,WORKER,provider)
            dots.later(connect,tenant)
        return outcome


def tick(connect):
    # App credentials belong to one organization, so only its schedules can run.
    tenant = os.getenv("APP_STORE_TENANT")
    if not tenant:
        return {}
    with connect() as db:
        plans = db.execute("""SELECT * FROM (SELECT DISTINCT ON (provider,connection) * FROM discovery_schedule
            WHERE tenant=%s ORDER BY provider,connection,id DESC) p WHERE state='on' ORDER BY id""",(tenant,)).fetchall()
    result = {}
    for plan in plans:
        provider, connection = key = plan["provider"], plan["connection"]
        # One connection must never stop the others.
        result[key] = attempt("Reading "+LABELS.get(provider,provider)+(" · "+connection if connection else ""),run_due,connect,tenant,*key)
    return result


def forget(connect):
    """Old calls of assistants and old words of guests go once a day. The database decides which, not this code."""
    with connect() as db:
        db.execute("SELECT forget_guest_words()")
        gone = db.execute("SELECT forget_agent_calls() AS n").fetchone()["n"]
    # What the administrator chose. Each step is small and saved on its own, so nobody waits for it.
    for _ in range(50):
        with connect() as db:
            n = db.execute("SELECT forget_history() AS n").fetchone()["n"]
        gone += n
        if not n:
            break
    return gone


def bring(name, work):
    """Adds work that goes on by itself. It is called once a minute with connect and decides itself whether there is something to do.
    What failed has to stay due. If it waited for its next turn, the calls in between would look as if it worked again."""
    if not callable(work) or name in dict(WORK):
        raise ValueError(f"“{name}” is no function, or it is there already.")
    WORK.append((name,work))


def attempt(name, work, *args):
    """One that fails is named in the log and never keeps the others from their work. That it fails is known until it works again."""
    DOING[name] = datetime.now(timezone.utc)
    try:
        result = work(*args)
    except Exception as exc:
        # Only the type. A message can repeat an address or an answer.
        log.error("%s failed: %s", name, type(exc).__name__)
        now = datetime.now(timezone.utc)
        since, last, _ = FAILING.get(name,(now,now,""))
        FAILING[name] = (since if now-last < LONG else now,now,type(exc).__name__)
        return "error"
    finally:
        # A second one may have done the same meanwhile, and found the source busy.
        DOING.pop(name,None)
    FAILING.pop(name,None)
    return result


def stuck(now=None):
    """What has not worked for a long time: (name, since when, the kind of error). Without a kind it began and does not end."""
    now = now or datetime.now(timezone.utc)
    # What nobody tries any more, such as a source whose reading was turned off, is no problem of today.
    found = [(name,since,kind) for name,(since,last,kind) in sorted(FAILING.items()) if now-since >= LONG and now-last < LONG]
    # Work can be part of other work. The one that began last is the one that does not end.
    return found+[(name,since,"") for name,since in [*DOING.items()][-1:] if now-since >= LONG]


def worker(connect):
    @asynccontextmanager
    async def lifespan(app):
        stop = threading.Event()

        def loop():
            done = set()

            def once_a_day(connect):
                if (today := clock.today()) not in done:
                    forget(connect)
                    done.add(today)

            while not stop.wait(TICK):
                for name,work in (("Forgetting what is old",once_a_day),*WORK):
                    attempt(name,work,connect)

        threading.Thread(target=loop,daemon=True,name="schedule").start()
        yield
        stop.set()
    return lifespan


def silent(db, tenant, state, provider, connection, run):
    """Why a connected source tells nothing new: nobody read it yet, a person read it once and nothing goes on, or its regular reading
    stopped. None if all is well or a person left it off."""
    plan = latest(db,tenant,provider,connection)
    if not run and not plan:
        return dict(why="new",mark="new",since=None,minutes=360)
    if not plan:
        # One reading is no decision about the next one. It is asked a day later, and a no is kept.
        old = db.execute("SELECT now()-%s>%s AS old",(run["finished_at"],FRESH)).fetchone()["old"]
        return dict(why="once",mark="once",since=run["finished_at"],minutes=360) if old else None
    if plan and (plan["state"] == "stopped" or plan["state"] == "on" and plan["basis"] != basis(state,current(db,tenant,provider))):
        return dict(why="stopped",mark=str(plan["id"]),since=plan["recorded_at"] if plan["state"] == "stopped" else None,minutes=plan["minutes"])


def view(db, tenant, provider, connection):
    from core.inventory import snapshot
    plan = latest(db,tenant,provider,connection)
    history = last_runs(db,tenant,provider,connection)
    mark = basis(snapshot(db,tenant),current(db,tenant,provider))
    state, reason = (plan["state"], plan["reason"]) if plan else ("off", "")
    if state == "on" and plan["basis"] != mark:
        state, reason = "stopped", "The connection or a mapping changed. Preview again and turn it on."
    return dict(state=state,reason=reason,revision=plan["id"] if plan else 0,
                minutes=plan["minutes"] if plan else 360,intervals=INTERVALS,
                actor=plan["actor"] if plan else "",recorded_at=plan["recorded_at"] if plan else None,
                ready=bool(simulated(db,tenant,provider,connection,mark)),
                next=next_run(plan,history) if state=="on" else None)


def register_schedule(app, identity, connect):
    from core.inventory import chosen, snapshot

    def check(user, provider, connection):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        if provider not in APPS:
            raise HTTPException(422,"Unknown provider.")
        connection = chosen(provider,connection)
        if connection not in connections(provider):
            raise HTTPException(422,"Choose one of the saved connections.")
        return connection

    @app.get("/inventory/schedule")
    def show(provider:str=FIRST,connection:str="",user=Depends(identity)):
        connection = check(user,provider,connection)
        with connect() as db:
            return view(db,user.tenant,provider,connection)

    @app.post("/inventory/schedule")
    def change(c:Schedule,user=Depends(identity)):
        connection = check(user,c.provider,c.connection)
        if c.action not in ("on","pause") or c.minutes not in INTERVALS:
            raise HTTPException(422,"Check the selected values")
        with connect() as db:
            # The same locks as a change to the inventory or to a connection.
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,c.provider))
            plan = latest(db,user.tenant,c.provider,connection)
            if (plan["id"] if plan else 0) != c.revision:
                raise HTTPException(409,"The schedule changed. Reload before deciding.")
            if c.action == "pause":
                if plan and plan["state"] not in ("on","stopped"):
                    raise HTTPException(409,"This schedule is not running.")
                # Without a plan it was never on. Then this keeps that a person left it off.
                kept = plan or dict(minutes=c.minutes,basis=basis(snapshot(db,user.tenant),current(db,user.tenant,c.provider)),run_id=None)
                write(db,user.tenant,c.provider,connection,"paused",kept["minutes"],kept["basis"],kept["run_id"],user.subject)
            else:
                mark = basis(snapshot(db,user.tenant),current(db,user.tenant,c.provider))
                run = simulated(db,user.tenant,c.provider,connection,mark)
                if not run:
                    raise HTTPException(409,"Run a complete preview of this connection first. It must be from the last 24 hours, with the current settings.")
                write(db,user.tenant,c.provider,connection,"on",c.minutes,mark,run["id"],user.subject)
            return view(db,user.tenant,c.provider,connection)
