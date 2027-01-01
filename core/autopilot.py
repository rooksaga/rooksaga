"""Adds clear and harmless findings by itself. Off for every connection at first.

Four rules, fixed in code. No model is asked. It never writes a responsibility, a service, a state of an item or a
retirement. While it is off, it only notes what it would have done, so that people can compare."""
import logging
from types import SimpleNamespace

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from apps.kit import digest
from core.appstate import current
from core.rights import manager
from core.providers import APPS, FIRST, ONLY, connections
from core.reconcile import signals

WHO = "autopilot"
RULES = {
    "detail":"A new detail on a CI that is already linked, and this source leads on it",
    "link":"The record fits exactly one CI by MAC address or serial number, and nothing contradicts it",
    "connection":"The source reports a connection between two accepted devices",
    "create":"A new machine or network from the source that is responsible for it",
}
# Kinds of records from which a new CI may be made, because their tool is the one that is responsible for it.
CREATES = {source for app in APPS.values() for source,rule in app.manifest["discovery"].items() if rule.get("may_create")}
SAME = {"MAC","serial","uuid"}
FEW, SHARE = 3, 5       # Up to three changes, or a fifth of what the source reports, in one run.
UNDONE = 3              # So many taken back since it was turned on, and it stops.
ENOUGH = 50
log = logging.getLogger("rooksaga.autopilot")


def setting(db, tenant, provider, connection):
    return db.execute("""SELECT * FROM autopilot_setting WHERE tenant=%s AND provider=%s AND connection=%s
        ORDER BY id DESC LIMIT 1""",(tenant,provider,connection)).fetchone()


def switch(db, tenant, provider, connection, state, actor, reason=""):
    db.execute("INSERT INTO autopilot_setting(tenant,provider,connection,state,actor,reason) VALUES (%s,%s,%s,%s,%s,%s)",
               (tenant,provider,connection,state,actor,reason))


def note(db, tenant, provider, connection, run_id, outcome, d, actor, undoes=None):
    db.execute("""INSERT INTO autopilot_change(tenant,provider,connection,run_id,outcome,rule,mark,title,body,undoes,actor)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (tenant,provider,connection,run_id,outcome,d["rule"],d["mark"],d["title"],Jsonb(d["body"]),undoes,actor))


def marks(db, tenant, provider, connection, outcome):
    return {r["mark"] for r in db.execute("""SELECT DISTINCT mark FROM autopilot_change
        WHERE tenant=%s AND provider=%s AND connection=%s AND outcome=%s""",(tenant,provider,connection,outcome)).fetchall()}


def relation_ref(state, p):
    from core.inventory import RELATION_LABELS, relation_key
    return digest([p["guest"],RELATION_LABELS.get(relation_key(p["name"]),p["name"]).casefold(),p["host"]])


def differs(field, a, b):
    """The same address can be written in several ways."""
    one, two = signals("",{field:a}), signals("",{field:b})
    return one != two if one and two else a != b


def decide(state, result):
    """Everything in this preview that a rule covers. What is not in this list goes to a person."""
    from core.inventory import ALL_DEFAULTS, parents, retired
    if result["judged"][0] != "complete":
        return []
    rows, plan, names = result["rows"], result["plan"], state["item"]
    shared, found, taken = {}, [], set()
    for row in rows:
        for key in signals(row["name"],row["raw"]):
            shared.setdefault(key,set()).add(row["ref"])

    def alone(row, kinds=None):
        return all(len(shared[k]) == 1 for k in signals(row["name"],row["raw"]) if not kinds or k[0] in kinds)

    def add(rule, mark, title, **body):
        found.append(dict(rule=rule,mark=digest([rule,mark]),title=title,body=body))
    for row in rows:
        ref, action = row["ref"], plan[row["ref"]][0]
        if action == "refresh":
            before = state["source"][ref]["raw"]
            changed = sorted(k for k in row["raw"] if before.get(k) != row["raw"][k] and k not in row["state"])
            add("detail",[ref,{k:row["raw"][k] for k in changed}],row["name"]+": "+(", ".join(changed) or "its new name"),ref=ref,item=row["linked"],fields={k:row["raw"][k] for k in changed})
            continue
        # A decision that a person made before, also one that was taken back, is not repeated or overruled here.
        if row["linked"] or ref in state["link"] or ref in state["source"] or row["raw"].get("template") or action not in ("review","create"):
            continue
        # Whether something has a new name is for a person to say.
        if row.get("successor_of"):
            continue
        if row["matches"]:
            target = row["matches"][0]
            same = SAME & set(row["match_reasons"][target])
            other = [k for k,link in state["link"].items() if link["target"] == target and
                     state["source"][k].get("provider") == row["provider"]]
            known = names[target].get("resolved",{})
            against = any(differs(field,f["value"],v) for field,v in row["fields"].items() if field not in row["state"]
                          for f in known.get(field,{}).get("facts",[]))
            lineage, only = set(parents(state["class"],names[target]["category"])), ONLY.get(row["provider"])
            fits = lineage & {"Compute","Network"} and (not only or only in lineage)
            if len(row["matches"]) == 1 and same and alone(row,SAME) and fits and not other and not against and not retired(state,target) and target not in taken:
                taken.add(target)
                add("link",ref,row["name"]+" is "+names[target]["name"]+", by "+" and ".join(sorted(same)),ref=ref,item=target)
        elif row["source"] in CREATES and row["category"] == ALL_DEFAULTS[row["source"]] and row["fields"] == row["raw"] and alone(row) \
                and "Service" not in parents(state["class"],row["category"]):
            add("create",ref,"New: "+row["name"]+", "+row["category"],ref=ref)
    for p in result["placements"]:
        before = state["relation"].get(relation_ref(state,p),{})
        # Somebody ended this connection before. That was a decision.
        if p["sure"] and not (before and not before["active"]):
            add("connection",[p["guest"],p["host"],p["name"],p["ports"]],names[p["guest"]]["name"]+" "+p["name"]+" "+names[p["host"]]["name"]+
                (", port "+", ".join(map(str,p["ports"])) if p["ports"] else "")+
                (", no longer "+", ".join(names[k]["name"] for k in p["previous"]) if p["previous"] else ""),
                id=p["id"],guest=p["guest"],host=p["host"],name=p["name"],previous=p["previous"],
                was=p["was"],refs=[relation_ref(state,p)])
    return found


def after_run(connect, tenant, provider, connection, run_id, result, scheduled=False):
    """Acts if it is on and this was a scheduled run. Otherwise notes what it would have done. Returns what it did."""
    from core import schedule
    from core.inventory import resolve, snapshot
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(tenant,))
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(tenant,provider))
        on, state = setting(db,tenant,provider,connection), snapshot(db,tenant)
        # Somebody worked on the inventory while the source was read. The next run looks again.
        if state["revision"] != result["revision"] or result["judged"][0] != "complete":
            return []
        if scheduled:
            # Somebody paused the check, or changed the app or a rule, while the source was read. The locks above are theirs too.
            plan = schedule.latest(db,tenant,provider,connection)
            if not plan or plan["state"] != "on" or schedule.basis(state,current(db,tenant,provider)) != plan["basis"]:
                return []
        resolve(state)
        found = decide(state,result)
        blocked = marks(db,tenant,provider,connection,"undone")
        found = [d for d in found if d["mark"] not in blocked]
        # What a person refused or took back under My tasks is not done behind their back.
        from core import cards, findings
        no, seen = cards.refused(db,tenant,undone=True), {r["ref"]:findings.mark([dict(findings.facts(r),ref=r["ref"])]) for r in result["rows"]}
        found = [d for d in found if ("finding:"+d["body"].get("ref",""),seen.get(d["body"].get("ref"))) not in no]
        if not (scheduled and on and on["state"] == "on"):
            seen = marks(db,tenant,provider,connection,"would")
            for d in found:
                if d["mark"] not in seen:
                    note(db,tenant,provider,connection,run_id,"would",d,WHO)
            return []
        limit = max(FEW,len(result["rows"])//SHARE)
        if len(found) > limit:
            text = f"{len(found)} changes at once are unusual, so it changed nothing. The limit for this source is {limit}. Look at them in Discovery."
            mark = digest(sorted(d["mark"] for d in found))
            last = db.execute("""SELECT mark,outcome FROM autopilot_change WHERE tenant=%s AND provider=%s AND connection=%s
                AND outcome IN ('done','held') ORDER BY id DESC LIMIT 1""",(tenant,provider,connection)).fetchone()
            if not last or last["mark"] != mark:
                note(db,tenant,provider,connection,run_id,"held",dict(rule="",mark=mark,title=text,body=dict(titles=[d["title"] for d in found][:ENOUGH])),WHO)
            return []
        for d in found:
            act(db,tenant,state,result,provider,d)
            note(db,tenant,provider,connection,run_id,"done",d,on["actor"])
        return found


def saved(db, tenant, kind, ref):
    return db.execute("""SELECT revision,body,actor FROM inventory_revision WHERE tenant=%s AND kind=%s AND ref=%s
        ORDER BY revision DESC LIMIT 1""",(tenant,kind,ref)).fetchone()


def act(db, tenant, state, result, provider, d):
    """Writes one change through the same checks as a person's, and notes what was there before."""
    from core.inventory import Change, change
    user, b = SimpleNamespace(tenant=tenant,subject=WHO), d["body"]
    reason = "Added automatically. "+RULES[d["rule"]]+"."
    if d["rule"] == "connection":
        p = next(p for p in result["placements"] if p["id"] == b["id"])
        b["before"] = [dict(ref=ref,body=row["body"] if (row := saved(db,tenant,"relation",ref)) else None)
                       for ref in [relation_ref(state,p)]+[relation_ref(state,dict(p,host=old)) for old in p["previous"]]]

        def connection(target, **more):
            change(db,user,state,Change(revision=state["revision"],kind="relation",subject=p["guest"],target=target,name=p["name"],
                                        reason=reason,**more),None,p["ports"])
        for old in p["previous"]:
            connection(old,action="undo")
        connection(p["host"])
        b["written"] = [saved(db,tenant,"relation",x["ref"])["revision"] for x in b["before"]]
        return
    row = next(r for r in result["rows"] if r["ref"] == b["ref"])
    before = saved(db,tenant,"source",row["ref"])
    b["before"] = before["body"] if before else None
    change(db,user,state,Change(revision=state["revision"],kind="link",provider=provider,ref=row["ref"],
                                action="create" if d["rule"] == "create" else "link",target=b.get("item") or "",reason=reason),row)
    link = saved(db,tenant,"link",row["ref"])
    b["item"] = link["body"]["target"]
    b["written"] = [link["revision"],saved(db,tenant,"source",row["ref"])["revision"]]
    if d["rule"] == "create":
        b["written"].append(saved(db,tenant,"item",b["item"])["revision"])


def undo(db, user, state, row):
    """Puts back what was there. Refuses if somebody has worked on it since, because that would be lost."""
    from core.inventory import Change, change, write
    b = row["body"]
    kept = ([("relation",x["ref"]) for x in b["before"]] if row["rule"] == "connection" else
            [("link",b["ref"]),("source",b["ref"])]+([("item",b["item"])] if row["rule"] == "create" else []))
    if [saved(db,user.tenant,*k)["revision"] for k in kept] != b["written"]:
        raise HTTPException(409,"“"+row["title"]+"” was changed since. Change it on the page of the CI.")
    if row["rule"] == "connection":
        for x in b["before"]:
            now = saved(db,user.tenant,"relation",x["ref"])["body"]
            write(db,user,"relation",x["ref"],x["body"] or dict(now,active=False,reason="Taken back"))
        return
    if row["rule"] == "detail":
        write(db,user,"source",b["ref"],b["before"])
        return
    if row["rule"] == "create" and any(e["active"] and b["item"] in (e["subject"],e["target"]) for e in state["relation"].values()):
        raise HTTPException(409,"“"+row["title"]+"” has connections. Take those back first, or retire the CI on its page.")
    change(db,user,state,Change(revision=state["revision"],kind="link",ref=b["ref"],action="undo",reason="Taken back"),None)
    if row["rule"] == "create":
        change(db,user,state,Change(revision=state["revision"],kind="item",ref=b["item"],action="life",life="retired",anyway=True,reason="It was added automatically and taken back"),None)


def open_changes(db, tenant, provider, connection, run=None, change=None):
    return db.execute("""SELECT c.*,u.id AS undone FROM autopilot_change c LEFT JOIN autopilot_change u ON u.undoes=c.id
        WHERE c.tenant=%s AND c.provider=%s AND c.connection=%s AND c.outcome='done'
        AND (%s::bigint IS NULL OR c.run_id=%s) AND (%s::bigint IS NULL OR c.id=%s) ORDER BY c.id DESC LIMIT %s""",
        (tenant,provider,connection,run,run,change,change,ENOUGH*4)).fetchall()


def compared(state, rows):
    """What it would have done, next to what people decided about the same thing."""
    agreed, differed, waiting = 0, [], []
    for row in rows:
        b, said = row["body"], None
        if row["rule"] == "connection":
            edge = state["relation"].get(b["refs"][0])
            said = True if edge and edge["active"] else False if edge and edge["observed"] > row["recorded_at"] else None
        elif row["rule"] == "detail":
            source = state["source"].get(b["ref"])
            said = True if source and all(source["raw"].get(k) == v for k,v in b["fields"].items()) else None
        else:
            link = state["link"].get(b["ref"])
            if link:
                said = link["target"] == b["item"] if row["rule"] == "link" else link["action"] in ("create","distinct")
        if said:
            agreed += 1
        else:
            (waiting if said is None else differed).append(row["title"])
    return dict(agreed=agreed,differed=differed[:ENOUGH],waiting=waiting[:ENOUGH])


def view(db, tenant, provider, connection):
    from core.inventory import snapshot
    from core import schedule
    on, plan = setting(db,tenant,provider,connection), schedule.view(db,tenant,provider,connection)
    would = db.execute("""SELECT * FROM autopilot_change WHERE tenant=%s AND provider=%s AND connection=%s AND outcome='would'
        AND recorded_at>now()-interval '90 days' ORDER BY id DESC LIMIT 500""",(tenant,provider,connection)).fetchall()
    last = db.execute("""SELECT outcome,title,body,recorded_at FROM autopilot_change WHERE tenant=%s AND provider=%s AND connection=%s
        AND outcome IN ('done','held') ORDER BY id DESC LIMIT 1""",(tenant,provider,connection)).fetchone()
    return dict(state=on["state"] if on else "off",reason=on["reason"] if on else "",actor=on["actor"] if on else "",
                recorded_at=on["recorded_at"] if on else None,revision=on["id"] if on else 0,regular=plan["state"] == "on",
                rules=RULES,compared=compared(snapshot(db,tenant),would),
                held=dict(text=last["title"],titles=last["body"]["titles"],at=last["recorded_at"]) if last and last["outcome"] == "held" else None,
                done=[dict(id=r["id"],run=r["run_id"],title=r["title"],rule=RULES[r["rule"]],item=r["body"].get("item") or r["body"].get("guest",""),
                           at=r["recorded_at"],undone=bool(r["undone"])) for r in open_changes(db,tenant,provider,connection)[:ENOUGH]])


def settled(result, done):
    """What was added needs no decision any more."""
    from core.wiring import place
    placed = {d["body"]["id"] for d in done if d["rule"] == "connection"}
    for d in done:
        if d["rule"] != "connection":
            result["plan"][d["body"]["ref"]] = ("unchanged","Added automatically")
    for p in result["placements"]:
        if p["id"] in placed:
            result["moved"][1][place(p)] = ("unchanged","Added automatically")


def added(db, tenant, days=7):
    """For the short note on the Overview. Nobody has to confirm it."""
    return db.execute("""SELECT c.provider,c.connection,count(*) AS changes FROM autopilot_change c
        LEFT JOIN autopilot_change u ON u.undoes=c.id WHERE c.tenant=%s AND c.outcome='done' AND u.id IS NULL
        AND c.recorded_at>now()-%s*interval '1 day' GROUP BY c.provider,c.connection ORDER BY 1,2""",(tenant,days)).fetchall()


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    action: str
    revision: int = Field(ge=0)


class Back(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    change: int | None = None
    run: int | None = None


def register_autopilot(app, identity, connect):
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

    def lock(db, user, provider):
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,provider))

    @app.get("/autopilot.js")
    def script(user=Depends(identity)):
        return FileResponse("autopilot.js",media_type="text/javascript")

    @app.get("/inventory/autopilot")
    def show(provider:str=FIRST,connection:str="",user=Depends(identity)):
        connection = check(user,provider,connection)
        with connect() as db:
            return view(db,user.tenant,provider,connection)

    @app.post("/inventory/autopilot")
    def turn(c:Switch,user=Depends(identity)):
        connection = check(user,c.provider,c.connection)
        if c.action not in ("on","off"):
            raise HTTPException(422,"Check the selected values")
        with connect() as db:
            lock(db,user,c.provider)
            now = view(db,user.tenant,c.provider,connection)
            if now["revision"] != c.revision:
                raise HTTPException(409,"This was changed. Reload before deciding.")
            if c.action == "on" and not now["regular"]:
                raise HTTPException(409,"Turn on the regular check of this source first.")
            switch(db,user.tenant,c.provider,connection,c.action,user.subject)
            return view(db,user.tenant,c.provider,connection)

    @app.post("/inventory/autopilot/undo")
    def back(c:Back,user=Depends(identity)):
        """One change, or everything of one run in reverse order. All of it or nothing."""
        connection = check(user,c.provider,c.connection)
        if (c.change is None) == (c.run is None):
            raise HTTPException(422,"Choose one change or one run.")
        with connect() as db:
            lock(db,user,c.provider)
            rows = [r for r in open_changes(db,user.tenant,c.provider,connection,c.run,c.change) if not r["undone"]]
            if not rows:
                raise HTTPException(409,"This was taken back already.")
            for row in rows:
                undo(db,user,snapshot(db,user.tenant),row)
                note(db,user.tenant,c.provider,connection,row["run_id"],"undone",dict(row,body={}),user.subject,row["id"])
            on = setting(db,user.tenant,c.provider,connection)
            if on and on["state"] == "on":
                count = db.execute("""SELECT count(*) AS n FROM autopilot_change WHERE tenant=%s AND provider=%s AND connection=%s
                    AND outcome='undone' AND recorded_at>=%s""",(user.tenant,c.provider,connection,on["recorded_at"])).fetchone()["n"]
                if count >= UNDONE:
                    switch(db,user.tenant,c.provider,connection,"stopped",WHO,f"{count} of its changes were taken back. Check what it would do before you turn it on again.")
            return view(db,user.tenant,c.provider,connection)
