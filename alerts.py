"""Monitoring that does not know the plan. Something rests as it is meant to, and a tool raises an alert about it every time.

Such an alert is shown as expected (hours.py, live.py). Here it becomes one task: enter the times in that tool. Nobody may be
looking at night, so the tools are asked from time to time, but only about what rests right now. The answer itself is not kept,
only that the tool did not fit the plan. A planned outage happens once and leads to no task. Nothing is ever changed in a tool."""
from datetime import datetime, timedelta, timezone
import logging
import os
import time

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import clock
import dots
import hours
import live
import planned
import week
from rights import role

log = logging.getLogger("rooksaga.alerts")
EVERY = 1800      # Seconds between two looks.
_last = {}


def cause(state, ref, now):
    """What rests by a plan that comes back, so that this rests too: itself first, then what is nearest. None if nothing does."""
    if planned.about(state,ref,now):
        return None
    wanted = hours.on_demand(state,ref)
    if wanted:
        return wanted[0]
    def off(at):
        return {k for k,text in hours.weeks(state,ref) if not any(a <= at < b for a,b in hours.times(text,at))}
    # Stopping takes a while, and a tool may notice it late.
    resting = off(now) & off(now-hours.GRACE)
    return next((k for k in hours.needed(state,ref) if k in resting),None)


def gaps(state, said, now):
    """From the answers of one tool: for each thing that rests, what the tool raises an alert about all the same. Empty if it knows."""
    found, runs = {}, hours.awake(said)
    for key,a in said.items():
        # A tool that raises no alerts cannot fit or miss a plan.
        if a.get("in_maintenance") is None or not (why := cause(state,key,now)):
            continue
        if a["in_maintenance"]:
            found.setdefault(why,set())
        elif hours.compared(state,key,a,now,runs).get("planned"):
            found.setdefault(why,set()).add(key)
    return found


def latest(db, tenant):
    return {(r["provider"],r["connection"],r["item"]):r for r in db.execute("""SELECT DISTINCT ON (provider,connection,item) *
        FROM alert_gap WHERE tenant=%s ORDER BY provider,connection,item,id DESC""",(tenant,)).fetchall()}


def write(db, tenant, at, state, along, actor):
    db.execute("INSERT INTO alert_gap(tenant,provider,connection,item,state,along,actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",(tenant,*at,state,sorted(along),actor))


def keep(db, tenant, source, found, asked, known):
    """One row when something changes, not one for each night. What a person declined stays declined."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('alerts'))",(tenant,))
    asked, known = set(asked), set(known)
    where, before = (source["provider"],source["connection"]), latest(db,tenant)
    for key,names in found.items():
        was = before.get((*where,key))
        if was and was["state"] == "declined":
            continue
        old = set(was["along"]) if was and was["state"] == "open" else set()
        if names - old:
            write(db,tenant,(*where,key),"open",names | old,"monitoring")
        elif not names and old:
            write(db,tenant,(*where,key),"fits",(),"monitoring")
    for (provider,connection,key),was in before.items():
        # Asked about all of it, and the tool does not watch any of it any more. By day nobody asks, and that says nothing.
        if (provider,connection) == where and was["state"] == "open" and key not in found and known and set(was["along"]) <= asked-known:
            write(db,tenant,(*where,key),"fits",(),"monitoring")


def look(connect, tenant, now=None):
    """Asks every tool that raises alerts about what rests right now."""
    from inventory import snapshot
    now = now or datetime.now(timezone.utc)
    with connect() as db:
        state = snapshot(db,tenant)
        if not any(hours.plan_of(i) for i in state["item"].values()):
            return
        asked = [s for s in live.able(db,tenant,True) if getattr(live.APPS[s["provider"]],"ALERTS",False)]
        more = dots.more(dots.stored(db,tenant)) if asked else {}
    resting = [k for k in state["item"] if live.machine(state,k) and cause(state,k,now)]
    if not resting:
        return
    for source in asked:
        # No transaction is open while a tool is asked.
        _, said, error = live.question(tenant,source,{k:live.about(state,source["provider"],source["connection"],k,more.get(k,())) for k in resting})
        if not error:
            with connect() as db:
                keep(db,tenant,source,gaps(state,said,now),resting,said)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    if tenant and time.monotonic()-_last.get(tenant,-EVERY) >= EVERY:
        _last[tenant] = time.monotonic()
        look(connect,tenant)


def waiting(db, tenant, state):
    """What is open now. A plan that is gone needs nothing entered anywhere."""
    rows = [(at,r) for at,r in latest(db,tenant).items() if r["state"] == "open" and at[2] in state["item"] and hours.plan_of(state["item"][at[2]])]
    titles = {(s["provider"],s["connection"]):s["title"] for s in live.able(db,tenant,True)} if rows else {}
    result = []
    for (provider,connection,key),r in rows:
        if (provider,connection) not in titles:
            continue
        title, times = titles[provider,connection], hours.plan_of(state["item"][key])
        others = [state["item"][k]["name"] for k in r["along"] if k != key and k in state["item"]]
        ask = f"{title} does not know that it runs on demand. Stop the alert for “no answer” there." if times == week.ON_DEMAND else \
            f"{title} does not know that it rests, and raises an alert each time. Enter a maintenance there for the time outside of: {times}."
        result.append(dict(key=f"alerts:{provider}:{connection}:{key}",item=key,name=state["item"][key]["name"],since=clock.day_of(r["recorded_at"]),
                           ask=ask+(" The same for "+", ".join(others[:5])+(f" and {len(others)-5} more" if len(others) > 5 else "")+"." if others else "")+
                               " This task goes away by itself when the tool knows it."))
    return result


class Leave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1,max_length=300)


def register_alerts(app, identity, connect):
    import people
    import tasks

    @app.post("/tasks/alerts")
    def leave(l: Leave, user=Depends(identity)):
        """"Leave it so": the person who has the task does not want to be asked about this again."""
        if role(user) == "reader":
            raise HTTPException(403,"Your role can only read.")
        with connect() as db:
            people.lock(db,user.tenant)
            if not any(t["key"] == l.key and t["mine"] and t["kind"] == "alerts" for t in tasks.waiting(db,user)[0]):
                raise HTTPException(409,"This task changed or is already done. The list shows the current state.")
            provider, rest = l.key.removeprefix("alerts:").split(":",1)
            connection, item = rest.rsplit(":",1)
            write(db,user.tenant,(provider,connection,item),"declined",(),user.subject)
        return {"saved":True}
