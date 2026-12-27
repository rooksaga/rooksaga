"""Backup jobs that a tool has already, as the source of a plan. A person confirms a job and types nothing.

The app says in neutral words when a job runs, where to and which machines it takes. The agreement is what a person confirmed.
If the job says something else later, one task names the difference, and the agreement counts until somebody confirms again."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from uuid import uuid4

from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import copied
from inventory import resolve, retired, snapshot


def last(db, tenant):
    """What every connection said last, also if it is paused or gone by now."""
    return {(r["source"],r["connection"]):r for r in db.execute("SELECT * FROM copy_job_seen WHERE tenant=%s",(tenant,)).fetchall()}


def fill(db, tenant, plans):
    """Which machines a confirmed job takes and leaves out. A job that takes everything takes a new machine too."""
    plans = [p for p in plans if p.get("job")]
    told = last(db,tenant) if plans else {}
    for p in plans:
        agreed = p["job"]
        now = next((j for j in told.get((agreed["source"],agreed["connection"]),{}).get("jobs",()) if j["id"] == agreed["id"]),None)
        p["left"] = {g["ref"] for g in agreed["without"]}
        p["taken"] = {g["ref"] for g in [*agreed["has"],*(now["has"] if now and now["everything"] and agreed["everything"] else ())]}-p["left"]


def belong(state, refs):
    """The CIs that these records of a tool belong to."""
    found = (state["link"].get(ref,{}).get("target") for ref in refs)
    return {k for k in found if k and k in state["item"]}


def brief(p):
    """The agreement in one line, for the page."""
    return p.get("job") and dict(when=p["job"]["when"],without=[g["name"] for g in p["job"]["without"]])


def mark(job):
    """Changes as soon as the job says something else, so nobody confirms what they did not see."""
    return sha256(json.dumps({k:v for k,v in job.items() if k != "has" or not job["everything"]},sort_keys=True).encode()).hexdigest()[:32]


def same_place(a, b):
    """An address that only one of them knows is no difference. The tool may show it later, with one more right."""
    return a["name"] == b["name"] and (a["host"] == b["host"] or not a["host"] or not b["host"])


def some(names):
    names = sorted(names,key=str.casefold)
    return ", ".join(names[:5])+(f" and {len(names)-5} more" if len(names) > 5 else "")


def changes(p, now):
    """What the job says now and did not say when somebody confirmed it. p: the plan, now: the job, or None if it is gone."""
    was = p["job"]
    if not now:
        return ["The job is not there any more."]
    if not now["on"]:
        return ["The job is switched off."]
    found = []
    if now["when"] != was["when"]:
        found.append(f"It runs “{now['when']}” now, before “{was['when']}”.")
    if not same_place(now["place"],was["place"]):
        found.append(f"It copies to {now['place']['name']} now, before to {was['place']['name']}." if now["place"]["name"] != was["place"]["name"] else f"The address of {now['place']['name']} is another one.")
    has, without = ({g["ref"]:g["name"] for g in now[k]} for k in ("has","without"))
    names = {g["ref"]:g["name"] for g in [*was["has"],*was["without"]]} | has | without
    # A machine that was deleted is no change of the job, so only what the job itself leaves out counts.
    lost = p["taken"] & set(without) if now["everything"] else p["taken"]-set(has)
    # Whoever agreed to everything agreed to new machines too.
    new = set(has) & p["left"] if was["everything"] else set(has)-p["taken"]
    if lost:
        found.append(some(names[r] for r in lost)+(" is" if len(lost) == 1 else " are")+" not in the job any more.")
    if new:
        found.append(some(names[r] for r in new)+(" is" if len(new) == 1 else " are")+" in the job now.")
    if more := set(without)-p["left"]-lost:
        found.append(some(names[r] for r in more)+(" is" if len(more) == 1 else " are")+" left out.")
    return found


class Jobs:
    """All jobs for one state of the inventory, beside the plans that came from them. Nothing here asks a tool."""
    def __init__(self, db, tenant, state, seen, plans):
        self.state, self.seen, self.rows, self.closed, self.quiet, self.busy = state, seen, [], [], [], set()
        told, agreed = last(db,tenant), {}
        for p in plans.values():
            if p.get("job"):
                agreed[tuple(p["job"][k] for k in ("source","connection","id"))] = p
        for s in copied.servers(db,tenant,copied.JOBS):
            at = s["source"], s["connection"]
            r = told.get(at)
            if not r or s["settings"].get("paused"):
                continue
            mine = {k[2]:p for k,p in agreed.items() if k[:2] == at}
            if r["problem"]:
                self.closed.append(dict(title=s["title"],problem=r["problem"],read_at=r["read_at"],commands=s["app"].permit(s["settings"]) if hasattr(s["app"],"permit") and r["problem"] != copied.SILENT else ""))
                if mine and r["read_at"]:
                    self.quiet.append((at,s["title"],r["read_at"],next(iter(mine.values()))["target"]))
            if not r["read_at"]:
                continue
            for job in r["jobs"]:
                self.rows.append(self.row(at,s["title"],r,job,mine.pop(job["id"],None)))
            self.rows += [self.row(at,s["title"],r,None,p) for p in mine.values()]

    def row(self, at, server, r, job, plan):
        now = job or plan["job"]
        if job and job["on"]:
            self.busy |= belong(self.state,[g["ref"] for g in [*job["has"],*job["without"]]])
        store = self.place(now["place"]) or (plan["store"] if plan and same_place(now["place"],plan["job"]["place"]) else None)
        return dict(source=at[0],connection=at[1],id=now["id"],title=f"Backup job on {at[1]}"+(f" · {job['title']}" if job["title"] else "") if job else now["title"],server=server,job=job,now=now,plan=plan,store=store,read_at=r["read_at"],
                    changed=changes(plan,job) if plan else [],seen=mark(job) if job else "gone")

    def place(self, place):
        """The CI that the copies go to: by the address that the tool knows, else by the name it gave the place."""
        for name in (place["host"],place["name"]):
            found = name and self.seen.only(self.seen.named(name))
            if found and not retired(self.state,found):
                return found
        return None

    def show(self, copies):
        """What a person still has to look at. A job that is confirmed and unchanged stands with the plans."""
        found = []
        for r in self.rows:
            if r["plan"] and not r["changed"]:
                continue
            now, linked = r["now"], lambda g:belong(self.state,[g["ref"]])
            found.append(dict(source=r["source"],connection=r["connection"],id=r["id"],title=r["title"],server=r["server"],read_at=r["read_at"],on=bool(r["job"] and now["on"]),gone=not r["job"],when=now["when"],hours=now["hours"],
                              count=len(now["has"]),everything=now["everything"],without=[g["name"] for g in now["without"]],unknown=[g["name"] for g in now["has"] if not linked(g)],note=now["note"],
                              place=now["place"]["name"],store=r["store"],store_name=copies.name(r["store"]) if r["store"] else "",changed=r["changed"],record=r["plan"]["record"] if r["plan"] else None,seen=r["seen"]))
        return sorted(found,key=lambda r:(not r["changed"],not r["on"],r["title"].casefold(),r["id"]))

    def tasks(self):
        """(key, version, title, ask, since, CI whose people look at it). Only about jobs that somebody confirmed."""
        for r in self.rows:
            if r["changed"]:
                yield "job:"+r["plan"]["record"], r["seen"], "A backup job was changed", r["title"]+": "+" ".join(r["changed"])+" Is that right?", r["read_at"], r["plan"]["target"]
        for (source,connection),title,read_at,item in self.quiet:
            if datetime.now(timezone.utc)-read_at > copied.QUIET:
                yield f"job:quiet:{source}:{connection}", read_at.isoformat(), "Nobody knows about changed backup jobs", f"{title} did not show its backup jobs since {read_at.date()}.", read_at, item


class Right(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    source: str = Field(max_length=64)
    connection: str = Field(max_length=63)
    id: str = Field(max_length=200)
    # What the person saw. Another job by now needs another look.
    seen: str = Field(max_length=32)
    # Only if the tool does not say which CI the place is, or how often the job runs.
    store: str = Field(default="",max_length=64)
    hours: int | None = Field(default=None,ge=1,le=24*366)


def register(app, identity, connect):
    from integrations import manager

    def allowed(user):
        if not manager(user):
            raise HTTPException(403,"Administrator required")

    @app.post("/backups/ask")
    def ask(user=Depends(identity)):
        """Do not wait for the next hour."""
        allowed(user)
        for what in (copied.COPIES,copied.JOBS):
            copied.refresh(connect,user.tenant,force=True,what=what)
        return {"message":"Asked."}

    @app.post("/backups/job")
    def confirm(b:Right,user=Depends(identity)):
        """A person says that the job is right as it is. That makes it the plan, or ends the plan of a job that makes no copies any more."""
        import backups
        allowed(user)
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('backup'))",(user.tenant,))
            state = snapshot(db,user.tenant)
            resolve(state)
            plans = backups.plans(db,user.tenant)
            row = next((r for r in Jobs(db,user.tenant,state,copied.Seen(db,user.tenant,state),plans).rows if (r["source"],r["connection"],r["id"]) == (b.source,b.connection,b.id)),None)
            if not row or row["seen"] != b.seen or row["plan"] and not row["changed"]:
                raise HTTPException(409,"The job says something else by now. Reload the page.")
            job, old = row["job"], row["plan"]
            keep = {k:v for k,v in (old or {}).items() if k in backups.Plan.model_fields}
            if not job or not job["on"]:
                if not old:
                    raise HTTPException(422,"This job is switched off, so it makes no copies.")
                body, why = dict(keep,job=old["job"],active=False), "The job makes no copies any more"
            else:
                store, hours = row["store"] or b.store, job["hours"] or b.hours
                if store not in state["item"] or retired(state,store):
                    raise HTTPException(422,"Choose the place that the copies go to.")
                if not hours:
                    raise HTTPException(422,"Choose how often the job runs.")
                if job["note"]:
                    raise HTTPException(422,job["note"])
                items = belong(state,[g["ref"] for g in job["has"]])
                copies = backups.Copies(state,plans)
                if not any(copies.usable(i) for i in items):
                    raise HTTPException(422,"None of these machines is in the inventory yet. Review them under Discovery first.")
                # A plan that somebody wrote by hand for the same machines becomes this one, with the restores that were tried.
                if not old:
                    old = next((p for p in plans.values() if not p.get("job") and p["what"] == "machine" and p["store"] == store and copies.members(p) and copies.members(p) <= items and p["group"]),None)
                    keep = {k:v for k,v in (old or {}).items() if k in backups.Plan.model_fields}
                hosts = Counter(e["target"] for e in state["relation"].values() if e["active"] and e["name"] == "runs-on" and e["subject"] in items)
                body = backups.Plan(**dict(keep,target=min(hosts,key=lambda h:(-hosts[h],h)) if hosts else store,group=True,what="machine",store=store,hours=hours,rule="",exceptions=[],active=True)).model_dump(mode="json")
                body["job"] = dict({k:job[k] for k in ("id","when","hours","everything","has","without","place","note")},source=b.source,connection=b.connection,title=row["title"])
                why = "Confirmed as the job says it"
            key, revision = (old["record"],old["revision"]) if old else (uuid4(),0)
            db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor) VALUES (%s,%s,%s,%s,%s,%s)",(user.tenant,key,revision+1,Jsonb(body),why,user.subject))
        return {"record":str(key)}
