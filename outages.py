"""What was out of service in the past, so that somebody notices what fails again and again.

A tool that watches machines writes down when one was silent. Once an hour it is asked for what ended lately. Only the part in
which the CI was meant to run counts: rest, planned outages and the time to start are cut out (hours.py, planned.py).

What goes on right now is not kept here, the page asks the tools for it (live.py). Nobody writes an outage by hand, and none
of them leads to a task, a message or an incident."""
from datetime import datetime, timedelta, timezone
import logging
import os
import time

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb

import dots
import hours
from impact import reasons, ways
import live

log = logging.getLogger("rooksaga.outages")
EVERY = 3600                       # Seconds between two looks.
BACK = timedelta(days=7)           # What a tool is asked for each time, so a day without Rooksaga loses nothing.
SHORT = timedelta(minutes=5)       # Less than this is a restart.
SHOWN, MOST = 90, 200
STILL = ("planned","dormant","archived","retired")
_last = {}


def out(state, ref, starts, ends):
    """The parts of a silence in which it was meant to run."""
    if hours.on_demand(state,ref):
        return []
    meant = hours.spans(state,ref,starts,ends)
    under = set(hours.needed(state,ref))
    spans = hours.without([(starts,ends)] if meant is None else meant,
                          [(w["starts"],w["ends"]) for w in state.get("windows",()) if not w["off"] and under & set(w["items"])])
    # Its hours began and it was still starting. That is as usual, for as long as nobody is called either.
    allowed = max(hours.GRACE,hours.startup(state,ref) or hours.GRACE)
    return [(a,b) for a,b in spans if b-a >= (SHORT if a == starts else allowed)]


def judged(state, said):
    """From the list of a tool to what is kept. said: for each CI the silences that are over."""
    from inventory import lifecycle
    found = []
    for ref,rows in said.items():
        if lifecycle(state["item"][ref]) in STILL:
            continue
        for row in rows:
            starts, ends = hours.moment(row.get("starts")), hours.moment(row.get("ends"))
            if not starts or not ends or starts >= ends or not row.get("number"):
                continue
            if spans := out(state,ref,starts,ends):
                found.append(dict(item=ref,number=str(row["number"])[:200],starts=spans[0][0],ends=spans[-1][1],
                                  seconds=round(sum((b-a).total_seconds() for a,b in spans))))
    return found


def keep(db, tenant, source, watched, found):
    where = (tenant,source["provider"],source["connection"])
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('outages'))",(tenant,))
    before = db.execute("SELECT items FROM outage_watch WHERE tenant=%s AND provider=%s AND connection=%s ORDER BY id DESC LIMIT 1",where).fetchone()
    if not before or before["items"] != watched:
        db.execute("INSERT INTO outage_watch(tenant,provider,connection,items) VALUES (%s,%s,%s,%s)",(*where,Jsonb(watched)))
    for r in found:
        db.execute("""INSERT INTO outage(tenant,provider,connection,number,item,starts,ends,seconds) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING""",(*where,r["number"],r["item"],r["starts"],r["ends"],r["seconds"]))


def able(db, tenant):
    return [s for s in live.able(db,tenant,True) if hasattr(live.APPS[s["provider"]],"silences")]


def look(connect, tenant):
    """Asks every tool that keeps such a list. One that does not answer changes nothing, and is asked again the next time."""
    from inventory import resolve, snapshot
    with connect() as db:
        asked = able(db,tenant)
        if not asked:
            return
        state, more = snapshot(db,tenant), dots.more(dots.stored(db,tenant))
        resolve(state)
    for source in asked:
        app, provider, connection = live.APPS[source["provider"]], source["provider"], source["connection"]
        wanted = {k:live.about(state,provider,connection,k,more.get(k,())) for k in state["item"] if live.machine(state,k)}
        try:
            # No transaction is open while a tool is asked.
            said = app.silences(app.config(connection) if hasattr(app,"connections") else None,wanted,BACK.days)
            found = judged(state,said)
        except Exception as exc:
            # Only the type. A message can repeat an address or an answer.
            log.warning("Outages not read: %s, %s",provider,type(exc).__name__)
            continue
        with connect() as db:
            keep(db,tenant,source,sorted(said),found)


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    if tenant and time.monotonic()-_last.get(tenant,-EVERY) >= EVERY:
        _last[tenant] = time.monotonic()
        look(connect,tenant)


def about(db, tenant, state, ref, now=None):
    """The outages of a CI, the newest first. Nobody watches a service itself, so for that stand those of the machines it needs."""
    now = now or datetime.now(timezone.utc)
    start, own = now-timedelta(days=SHOWN), live.machine(state,ref)
    machines = [k for k in hours.reached(state,ref) if live.machine(state,k)]
    # One question for what is watched and one for what happened, however much it needs.
    seen = {}
    for r in db.execute("SELECT provider,connection,items,recorded_at FROM outage_watch WHERE tenant=%s ORDER BY id",(tenant,)).fetchall():
        for k in r["items"]:
            seen.setdefault(k,r["recorded_at"]-BACK)
    current = {(s["provider"],s["connection"]):s["title"] for s in able(db,tenant)}
    watched = {k for r in db.execute("""SELECT DISTINCT ON (provider,connection) provider,connection,items FROM outage_watch WHERE tenant=%s
        ORDER BY provider,connection,id DESC""",(tenant,)).fetchall() if (r["provider"],r["connection"]) in current for k in r["items"]}
    rows = db.execute("SELECT * FROM outage WHERE tenant=%s AND item=ANY(%s) AND ends>%s ORDER BY starts DESC,id DESC LIMIT %s",(tenant,machines,start,MOST)).fetchall()
    name = lambda k:state["item"][k]["name"]
    # A second tool that saw the same silence tells of the same outage.
    listed, last = [], {}
    for r in sorted(rows,key=lambda r:(r["starts"],-r["seconds"])):
        if r["item"] in last and r["starts"] < last[r["item"]]["ends"]:
            continue
        last[r["item"]] = r
        listed.append(r)
    mine = [r for r in reversed(listed) if not own or r["item"] == ref]
    way = ways(state)
    down = lambda r:{o["item"] for o in listed if o["starts"] < r["ends"] and r["starts"] < o["ends"]}
    result = [dict(item=r["item"],name=name(r["item"]),starts=r["starts"],ends=r["ends"],seconds=r["seconds"],
                   tool=current.get((r["provider"],r["connection"]),live.LABELS.get(r["provider"],r["provider"])),
                   along=[dict(item=k,name=name(k)) for k in reasons(state,way,r["item"],down(r))][:5]) for r in mine]
    subject = {ref} if own else set(machines)
    known = [seen[k] for k in subject if k in seen]
    return dict(own=own,watched=bool(subject & watched),since=max(start,min(known)) if known else None,days=SHOWN,
                count=len(result),seconds=sum(r["seconds"] for r in result),rows=result)


def often(db, tenant):
    """How many outages each CI had itself, for all of them at once. What two tools saw at the same time counts once."""
    count, last = {}, {}
    for r in db.execute("SELECT item,starts,ends FROM outage WHERE tenant=%s AND ends>now()-%s ORDER BY starts,ends DESC",(tenant,timedelta(days=SHOWN))).fetchall():
        if r["item"] not in last or r["starts"] >= last[r["item"]]:
            count[r["item"]] = count.get(r["item"],0)+1
            last[r["item"]] = r["ends"]
    return count


def for_agent(db, tenant, state, ref):
    d = about(db,tenant,state,ref)
    if not d["rows"] and not d["watched"]:
        return dict(note="No connected tool watches it, so nothing is known about earlier outages.")
    return dict(since=d["since"],count=d["count"],hours_in_all=round(d["seconds"]/3600,1),note="Only times in which it was meant to run. What is happening right now is not in it."+(
                "" if d["own"] else " Nobody watches this CI itself: these are outages of the machines it needs."),
                newest=[dict(ci=dict(id=r["item"],name=r["name"]),starts=r["starts"],ends=r["ends"],minutes=round(r["seconds"]/60),noticed_by=r["tool"],
                             also_silent_and_needed=[a["name"] for a in r["along"]]) for r in d["rows"][:10]])


def register_outages(app, identity, connect):
    from inventory import resolve, snapshot

    @app.get("/outages.js")
    def script(user=Depends(identity)):
        return FileResponse("outages.js",media_type="text/javascript")

    @app.get("/outages/{ref}")
    def show(ref:str,user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            resolve(state)
            return about(db,user.tenant,state,ref)
