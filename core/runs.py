"""Remember each discovery run and notice linked records that a source no longer returns.

Nothing here changes the inventory. A record that is missing stays active until a person decides."""
from collections import Counter
import logging

from psycopg.types.json import Jsonb

from core.reconcile import LINK_ONLY, WRITTEN

log = logging.getLogger("rooksaga.runs")
# (connect, tenant, actor, provider): called after a source was read, by a person or on schedule. api.py brings them.
AFTER = []


def follow(connect, tenant, actor, provider):
    """What other parts do with a source that was just read. A problem there never spoils the reading, which is saved already."""
    for then in AFTER:
        try:
            then(connect,tenant,actor,provider)
        except Exception as exc:
            log.error("Not done after reading %s: %s",provider,type(exc).__name__)


def instance(rows, provider, connection):
    """The name under which the records of this connection are saved."""
    return connection or next((row["instance"] for row in rows), "")


def expected(state, provider, name):
    """Linked records of items in use that this connection should return."""
    def used(ref):
        target = state["link"].get(ref,{}).get("target")
        return target and state["item"][target].get("life",{}).get("state")!="retired"
    return {ref:row for ref,row in state["source"].items()
            if row["source"] not in LINK_ONLY and row["source"] not in WRITTEN and row.get("provider","").casefold()==provider and row.get("instance")==name and used(ref)}


def judge(state, provider, connection, rows, status):
    """Outcome of one run, the reason if it was incomplete, and the linked records that were not returned."""
    failed = [key for key,value in status.items() if not str(value).isdigit()]
    if not status or failed:
        return "partial", "Not everything could be read. " + ", ".join(sorted(failed)), []
    known = expected(state, provider, instance(rows, provider, connection))
    found = {row["ref"] for row in rows}
    present = {row["source"] for row in rows}
    # A whole kind of record that disappears at once points to a lost permission, not to deleted machines.
    lost = sorted({row["source"] for row in known.values()} - present)
    if lost or not rows:
        return "partial", "No records of a kind that was linked before. Check the permissions, or retire the CIs if they are gone. " + ", ".join(lost), []
    return "complete", "", sorted(set(known) - found)


def summary(plan):
    """How many records had each outcome. Never which ones."""
    return dict(Counter(action for action,_ in plan.values()))


def record(db, user, provider, connection, started, outcome, problem, counts, missing,
           trigger="person", basis="", plan=None):
    return db.execute("""INSERT INTO discovery_run(tenant,provider,connection,actor,started_at,outcome,problem,counts,missing,
                                            trigger,basis,plan)
                  VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
               (user.tenant,provider,connection,user.subject,started,outcome,problem[:300],Jsonb(counts),Jsonb(missing),
                trigger,basis,Jsonb(plan or {}))).fetchone()["id"]


def history(db, tenant, provider, connection, limit=20):
    return db.execute("""SELECT id,actor,trigger,plan,started_at,finished_at,outcome,problem,counts,jsonb_array_length(missing) AS missing
        FROM discovery_run WHERE tenant=%s AND provider=%s AND connection=%s ORDER BY id DESC LIMIT %s""",
        (tenant,provider,connection,limit)).fetchall()


def absent(db, tenant, state, provider, connection):
    """Records missing from the latest complete run, how often in a row, and when they were last returned."""
    latest = db.execute("""SELECT missing FROM discovery_run WHERE tenant=%s AND provider=%s AND connection=%s
        AND outcome='complete' AND trigger<>'agent' ORDER BY id DESC LIMIT 1""",(tenant,provider,connection)).fetchone()
    result, gone = [], set(latest["missing"] if latest else [])
    # The same source still returns the CI, only under another name. Then the earlier record is no news.
    still = {(state["link"][ref]["target"],row["source"]) for ref,row in state["source"].items() if ref not in gone and state["link"].get(ref,{}).get("target")
             and row.get("provider","").casefold()==provider and row.get("instance")==(connection or row.get("instance"))}
    for ref in sorted(gone):
        target = state["link"].get(ref,{}).get("target")
        if not target or state["item"][target].get("life",{}).get("state")=="retired" or (target,state["source"][ref]["source"]) in still:
            continue
        seen = db.execute("""SELECT id,finished_at FROM discovery_run WHERE tenant=%s AND provider=%s AND connection=%s
            AND outcome='complete' AND trigger<>'agent' AND NOT missing ? %s ORDER BY id DESC LIMIT 1""",
            (tenant,provider,connection,ref)).fetchone()
        missed = db.execute("""SELECT count(*) AS n FROM discovery_run WHERE tenant=%s AND provider=%s AND connection=%s
            AND outcome='complete' AND trigger<>'agent' AND missing ? %s AND id>%s""",
            (tenant,provider,connection,ref,seen["id"] if seen else 0)).fetchone()["n"]
        source = state["source"][ref]
        # Without an earlier run, the day it was reviewed is the last time it was certainly there.
        result.append(dict(ref=ref,name=source["name"],external=source["external"],source=source["source"],item=target,
                           missed=missed,last_seen=max(source["observed"],seen["finished_at"]) if seen else source["observed"]))
    return sorted(result,key=lambda row:(-row["missed"],row["name"]))
