"""How long history is kept. An administrator chooses, the database decides what is old and removes it (059.sql).
Without a choice nothing goes, except what always went: calls of assistants after 90 days."""
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from integrations import manager

LOGS, VERSIONS = (30,90,365), (365,730,1825)
# What a person calls each part. The first group are logs, the last one is the history of the inventory.
PARTS = {"discovery_run":"Checks of sources","discovery_finding":"What sources reported","fact_reading":"When all tools were read","ci_fact":"Earlier facts about machines",
         "agent_call":"Calls of assistants","name_answer":"Answers of the public name service","app_answer":"Answers of applications","software_answer":"End dates of software",
         "container_reading":"Containers found in logs","device_list":"Earlier device catalogues","own_report":"What computers told about themselves","outage":"Outages"}
HISTORY = {"inventory_revision":"Versions of CIs, connections and records"}


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    logs: Literal[30,90,365] | None
    versions: Literal[365,730,1825] | None
    revision: int


def chosen(db, tenant):
    return db.execute("SELECT id,logs,versions,actor,recorded_at AS at FROM keep_choice WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()


def would_go(db, tenant, logs, versions):
    """What the next step would remove with this choice, by part. The same rule as the step itself."""
    return {r["part"]:dict(count=r["n"],oldest=r["oldest"]) for r in db.execute(
        "SELECT part,count(*) AS n,min(at) AS oldest FROM old_history(%s,%s,%s) GROUP BY part",(tenant,logs,versions)).fetchall()}


def register_keeping(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/keeping.js")
    def script(user=Depends(identity)):
        return FileResponse("keeping.js",media_type="text/javascript")

    @app.get("/settings/history")
    def show(user=Depends(administrator)):
        with connect() as db:
            now, sizes = chosen(db,user.tenant), {}
            for name in PARTS | HISTORY:
                # The names stand above. None of them comes from a request.
                row = db.execute(f"SELECT count(*) AS n,min({'finished_at' if name == 'discovery_run' else 'recorded_at'}) AS oldest,pg_total_relation_size(%s::regclass) AS bytes FROM {name} WHERE tenant=%s",("public."+name,user.tenant)).fetchone()
                sizes[name] = dict(row,label=(PARTS | HISTORY)[name],log=name in PARTS)
            # A cleaning has several small steps. Together they are one answer.
            last = db.execute("""SELECT max(recorded_at) AS at,sum((SELECT sum(v::bigint) FROM jsonb_each_text(gone) AS g(k,v)))::bigint AS count FROM keep_run
                WHERE tenant=%(t)s AND recorded_at>(SELECT max(recorded_at) FROM keep_run WHERE tenant=%(t)s)-interval '1 hour'""",dict(t=user.tenant)).fetchone()
            whole = db.execute("SELECT pg_database_size(current_database()) AS n").fetchone()["n"]
            earlier = db.execute("SELECT logs,versions,actor,recorded_at AS at FROM keep_choice WHERE tenant=%s ORDER BY id DESC LIMIT 20",(user.tenant,)).fetchall()
            return dict(choice=now,choices=earlier,revision=now["id"] if now else 0,parts=sizes,last=last if last["at"] else None,whole=whole,logs=LOGS,versions=VERSIONS)

    @app.get("/settings/history/would")
    def would(logs:int=0,versions:int=0,user=Depends(administrator)):
        """What would go with a choice, before it is saved. 0 stands for forever."""
        if logs not in (0,*LOGS) or versions not in (0,*VERSIONS):
            raise HTTPException(422,"Choose from the list.")
        with connect() as db:
            return dict(parts=would_go(db,user.tenant,logs or None,versions or None))

    @app.post("/settings/history")
    def choose(c:Choice,user=Depends(administrator)):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('keep'))",(user.tenant,))
            now = chosen(db,user.tenant)
            if (now["id"] if now else 0) != c.revision:
                raise HTTPException(409,"Somebody changed this meanwhile. Look at it again.")
            db.execute("INSERT INTO keep_choice(tenant,logs,versions,actor) VALUES (%s,%s,%s,%s)",(user.tenant,c.logs,c.versions,user.subject))
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'history',%s,'change',true,true,%s)""",
                       (user.tenant,user.subject,Jsonb(dict(logs=c.logs,versions=c.versions))))
        return dict(said="Saved. "+("What is older goes during the next day." if c.logs or c.versions else "Everything is kept."))
