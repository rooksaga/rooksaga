"""What connected sources reported and nobody has decided yet. Evidence, not inventory.

A finding is stored when it first appears and when something about it changes, not on every run.
Deciding happens in Inventory, where the source is read again first."""
from hashlib import sha256
import json

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb

from core import websites, runs
from core.providers import APPS, connections
from core.appstate import current
from core.rights import manager
from core.reconcile import STATE

DONE = "Decided, or no longer reported"


def facts(row):
    """The part worth keeping. Readings such as running or stopped change all the time and need no decision."""
    skip = STATE.get(row["source"],set())
    return dict(name=row["name"],external=row["external"],source=row["source"],feed=row["feed"],
                fields={k:v for k,v in row["raw"].items() if k not in skip})


def latest(db, tenant, provider, connection):
    return {row["ref"]:row for row in db.execute("""SELECT DISTINCT ON (ref) id,ref,action,reason,body,recorded_at
        FROM discovery_finding WHERE tenant=%s AND provider=%s AND connection=%s ORDER BY ref,id DESC""",
        (tenant,provider,connection)).fetchall()}


def keep(db, tenant, provider, connection, run_id, outcome, rows, plan, moved=((),{})):
    rows, plan = [*rows,*moved[0]], plan | moved[1]
    # Two runs of one connection must not both store the same finding.
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(tenant,"findings:"+provider+":"+connection))
    known = latest(db,tenant,provider,connection)

    def store(ref, action, reason, body):
        db.execute("""INSERT INTO discovery_finding(tenant,provider,connection,ref,run_id,action,reason,body)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(tenant,provider,connection,ref,run_id,action,reason,Jsonb(body)))

    open_now = set()
    for row in rows:
        action, reason = plan[row["ref"]]
        if action in ("unchanged","skipped","known"):
            continue
        open_now.add(row["ref"])
        old, body = known.get(row["ref"]), facts(row)
        if not old or old["action"] == "done" or old["body"] != body or (
                # An incomplete run says "incomplete" about everything. That is no news about a finding.
                outcome == "complete" and (old["action"],old["reason"]) != (action,reason)):
            store(row["ref"],action,reason,body)
    if outcome == "complete":
        for ref,old in known.items():
            if old["action"] != "done" and ref not in open_now:
                store(ref,"done",DONE,old["body"])


def renew(db, tenant, provider, connection, rows, plan):
    """The source was read again for an answer and says something else about these. They wait again, as they are now."""
    known = latest(db,tenant,provider,connection)
    for row in rows:
        old, (action,reason) = known.get(row["ref"]), plan[row["ref"]]
        if old and old["action"] != "done":
            decided = action in ("unchanged","skipped","known")
            db.execute("""INSERT INTO discovery_finding(tenant,provider,connection,ref,run_id,action,reason,body)
                SELECT tenant,provider,connection,ref,run_id,%s,%s,%s FROM discovery_finding WHERE id=%s""",
                ("done" if decided else action,DONE if decided else reason,Jsonb(facts(row)),old["id"]))


def settle(db, tenant, provider, connection, refs):
    """A person decided these where the source was read again."""
    for ref,old in latest(db,tenant,provider,connection).items():
        if ref in refs and old["action"] != "done":
            db.execute("""INSERT INTO discovery_finding(tenant,provider,connection,ref,run_id,action,reason,body)
                SELECT tenant,provider,connection,ref,run_id,'done',%s,body FROM discovery_finding WHERE id=%s""",(DONE,old["id"]))


def again(db, tenant, at, seen):
    """An answer was taken back, so the record waits again as it was shown. The next reading corrects it if needed."""
    for row in db.execute("""SELECT id,ref,body FROM discovery_finding WHERE tenant=%s AND provider=%s AND connection=%s AND ref=%s
            AND action<>'done' ORDER BY id DESC LIMIT 20""",(tenant,at["provider"],at["connection"],at["ref"])).fetchall():
        if seen in (mark([f := dict(row["body"],ref=row["ref"])]),called(f)):
            db.execute("""INSERT INTO discovery_finding(tenant,provider,connection,ref,run_id,action,reason,body)
                SELECT tenant,provider,connection,ref,run_id,action,reason,body FROM discovery_finding WHERE id=%s""",(row["id"],))
            return


def waiting(db, tenant, state, provider, connection):
    from core.cards import refused
    first = {row["ref"]:row["at"] for row in db.execute("""SELECT ref,min(recorded_at) AS at FROM discovery_finding
        WHERE tenant=%s AND provider=%s AND connection=%s GROUP BY ref""",(tenant,provider,connection)).fetchall()}
    result, no = [], refused(db,tenant)
    for ref,row in latest(db,tenant,provider,connection).items():
        source, link = state["source"].get(ref), state["link"].get(ref,{})
        decided = (source and link.get("target") and source["observed"] > row["recorded_at"] or
                   link.get("action") == "skip" and link["observed"] > row["recorded_at"])
        if row["action"] != "done" and not decided and ("finding:"+ref,mark([dict(row["body"],ref=ref)])) not in no:
            result.append(dict(row["body"],ref=ref,action=row["action"],reason=row["reason"],
                               first_seen=first[ref],changed=row["recorded_at"]))
    return sorted(result,key=lambda row:(row["name"].casefold(),row["ref"]))


def mark(rows):
    """A short sign for exactly these records and values. What a person did not see is never accepted."""
    return sha256(json.dumps(sorted([f["ref"],f["fields"]] for f in rows),sort_keys=True,default=str).encode()).hexdigest()[:32]


def called(f):
    """The same with the name of the record, where the name is what a person decides about."""
    return sha256((mark([f])+f["name"]).encode()).hexdigest()[:32]


def sources(db, user, state):
    """What each connected source reported and nobody has decided yet, and whether it is read by itself."""
    from core.schedule import latest
    result = []
    for provider in APPS:
        if not current(db,user.tenant,provider)["enabled"]:
            continue
        for connection in connections(provider):
            past, plan = runs.history(db,user.tenant,provider,connection,1), latest(db,user.tenant,provider,connection)
            result.append(dict(provider=provider,connection=connection,run=past[0] if past else None,regular=bool(plan and plan["state"] == "on"),
                                findings=waiting(db,user.tenant,state,provider,connection),
                                missing=[dict(row,item_name=state["item"][row["item"]]["name"])
                                         for row in runs.absent(db,user.tenant,state,provider,connection)]))
            if APPS[provider].manifest.get("joins_websites") and past:
                # The waiting list is a subset, not a reconstruction of a complete run.
                result[-1]["websites"] = websites.preview(result[-1]["findings"], False, state, waiting=True)
    return result


def register_findings(app, identity, connect):
    from core.inventory import snapshot

    @app.get("/sources.js")
    def script(user=Depends(identity)):
        return FileResponse("sources.js",media_type="text/javascript")

    @app.get("/inventory/findings")
    def show(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            return {"sources":sources(db,user,snapshot(db,user.tenant))}
