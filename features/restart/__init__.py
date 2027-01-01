"""May this be restarted, and when? The answer comes from what is recorded: the services that stop with it, when each of them is used,
and the times that were agreed. Nothing is restarted here, and nothing is stored.

It never guesses. If nobody said when a service is used, the answer is to ask first, and it names that service."""
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from pydantic import AwareDatetime

import agent_read
from core import dots, hours, inside, live, planned
from core.duties import finder_of, on_failure
from entitled import Who
from core.impact import impact
from core.inventory import parents, retired, snapshot
from core.rights import manager

USUAL = timedelta(minutes=15)    # If nobody said how long it takes.
AHEAD = timedelta(days=14)
KINDS = {"Compute","Software","Network"}    # What somebody can restart.
SHOWN = 5


def possible(state, ref):
    return ref in state["item"] and not retired(state,ref) and bool(KINDS & set(parents(state["class"],state["item"][ref]["category"])))


def listed(names):
    names = list(names)
    text = ", ".join(names[:3])+(f" and {len(names)-3} more" if len(names) > 3 else "")
    return text if len(names) != 2 else " and ".join(names)


def touches(state, ref, at, takes, gone=()):
    """What stops with it at this moment, and what keeps running on others. gone: what does not run anyway."""
    hit = impact(state,ref,down={*gone,*planned.out(state,at,at+takes)})
    service = lambda a:"Service" in parents(state["class"],a["category"])
    return hit | dict(services=sorted((a for a in hit["affected"] if service(a)),key=lambda a:a["name"].casefold()),others=[a for a in hit["affected"] if not service(a)])


def unseen(state, hit, seen):
    """Those that would have to go on alone, and no tool can say whether they work."""
    return [state["item"][k]["name"] for k in dict.fromkeys(k for g in hit["kept"] if g["itself"] for k in g["left"]) if k in seen and not seen[k]]


def answer(state, ref, at, takes, gone=(), seen=None):
    """What speaks for and against this moment. seen: only for right now."""
    end, hit = at+takes, touches(state,ref,at,takes,gone)
    stops = [s["item"] for s in hit["services"]]
    name = lambda k:state["item"][k]["name"]
    tell = lambda verdict,why:dict(at=at,verdict=verdict,why=why)
    under = set(hours.needed(state,ref))
    plan = next((w for w in state.get("windows",()) if not w["off"] and under & set(w["items"]) and w["starts"] <= at and end <= w["ends"]),None)
    if plan:
        return tell("yes",f"A planned outage runs then: {plan['why']}.")
    agreed = planned.allowed(state,[ref],at,end,down=gone)
    if agreed:
        by = listed(b["name"] for b in agreed["by"])
        return tell("yes",f"It is inside the maintenance window. That was agreed for {by}.") if agreed["inside"] else tell("no",f"It is outside of the maintenance window that was agreed for {by}.")
    if not stops:
        if not_seen := unseen(state,hit,seen or {}):
            return tell("look",f"Enough others do the same work, but no tool can say whether {listed(not_seen)} {'work' if len(not_seen) > 1 else 'works'} right now.")
        return tell("yes","No service stops with it, because enough others do the same work." if hit["kept"] else "No service stops with it, as far as recorded.")
    used, unknown = {}, []
    for key in stops:
        spans = hours.spans(state,key,at,at+AHEAD)
        if spans is None:
            unknown.append(key)
        elif now := next((b for a,b in spans if a < end),None):
            used[key] = now
    if used:
        last = max(used.values())
        many = len(used) > 1
        return tell("no",f"{listed(name(k) for k in used)} {'are' if many else 'is'} in use"+(f" until {hours.iso(last)}." if last < at+AHEAD else " then."))
    if unknown:
        return tell("ask",f"Nobody said when {listed(name(k) for k in unknown)} {'are' if len(unknown) > 1 else 'is'} used.")
    return tell("yes","No service that stops with it is used then.")


def better(state, ref, now, takes, gone=()):
    """The next moment that fits. Only where something ends or an agreed window begins can the answer change."""
    stops = [s["item"] for s in touches(state,ref,now,takes,gone)["services"]]
    marks = {b for k in stops for _,b in hours.spans(state,k,now,now+AHEAD) or ()}
    agreed = planned.allowed(state,[ref],now,now+takes,down=gone)
    if agreed and agreed["next"]:
        marks.add(agreed["next"])
    marks |= {w["starts"] for w in state.get("windows",()) if not w["off"] and ref in w["items"]}
    # Another one of several is back then, or not away yet.
    marks |= {w["ends"] for w in state.get("windows",()) if not w["off"]} if state["redundancy"] else set()
    for at in sorted(m for m in marks if now < m < now+AHEAD)[:80]:
        found = answer(state,ref,at,takes,gone)
        if found["verdict"] == "yes":
            return found
    return None


def look(state, ref, at=None, now=None, seen=None):
    """seen: for each CI that could take over, what the tools say about it right now, or None if none of them knows."""
    now, seen = now or datetime.now(timezone.utc), seen or {}
    gone = {k for k,s in seen.items() if s and s["state"] in ("problem","off")}
    if not possible(state,ref):
        raise HTTPException(422,"This is nothing that can be restarted.")
    own = hours.said(state["item"][ref],hours.STARTUP)
    takes = timedelta(seconds=own) if type(own) is int and own > 0 else None
    span = takes or USUAL
    first, hit = answer(state,ref,now,span,gone,seen), touches(state,ref,at or now,span,gone)
    row = lambda k:dict(item=k,name=state["item"][k]["name"],times=(hours.weeks(state,k) or [(k,None)])[0][1],
                        runs=(m := hours.meant(state,k,now)) and m["on"])
    return dict(item=ref,name=state["item"][ref]["name"],now=first,better=None if first["verdict"] in ("yes","look") else better(state,ref,now,span,gone),
                chosen=answer(state,ref,at,span,gone) if at else None,minutes=round(span.total_seconds()/60) or 1,known=takes is not None,
                services=[row(s["item"])|dict(switch=s["switch"]) for s in hit["services"]],others=[dict(item=a["item"],name=a["name"]) for a in hit["others"]],
                kept=[reserve(state,g) for g in hit["kept"]],down=[dict(item=k,name=state["item"][k]["name"],says=seen[k]["says"]) for k in sorted(gone)],
                unclear=[dict(item=a["item"],name=a["name"]) for a in hit["unclear"]][:SHOWN],later=" ".join(x for x in (hit["note"] if hit["status"] == "planned" else "",hit["later_note"]) if x))


def reserve(state, group):
    """One CI of whose group enough others are left."""
    return dict(item=group["item"],name=group["name"],says=group["says"],by_itself=group["itself"],left=[dict(item=k,name=state["item"][k]["name"]) for k in group["left"]],tried=group["tried"],article=group["article"])


def others_now(connect, tenant, ref):
    """What the tools say about those that would take over. Only asked if the answer depends on it, and never while the database waits."""
    with connect() as db:
        state = snapshot(db,tenant)
        if not state["redundancy"] or ref not in state["item"]:
            return {}
        others = {k for g in impact(state,ref)["kept"] for k in g["left"]}
        tools, facts = live.able(db,tenant,True) if others else [], dots.stored(db,tenant) if others else {}
    if not others:
        return {}
    said = live.states(tenant,state,[t for t in tools if not t["slow"]],dots.more(facts),inside.known(state,facts),only=others)["states"]
    return {k:s if (s := said.get(k)) and s["state"] != "unknown" else None for k in others}


def everything(db, tenant, ref, at=None, seen=None):
    """The answer, whom to tell, and who helps if it does not come back."""
    finder = finder_of(db,tenant)
    if ref not in finder.state["item"]:
        raise HTTPException(404,"Unknown CI")
    found = look(finder.state,ref,at,seen=seen)
    helps = on_failure(db,tenant,finder,ref)
    return found | dict(may_use=Who(db,tenant,finder.state).reach(s["item"] for s in found["services"]),tell=helps["inform"],helps=helps["steps"],guides=[d for d in agent_read.documents(db,tenant,finder.state,ref) if d["about"] == "this CI"])


def can_restart(connect, caller, id:str, at:AwareDatetime | None = None):
    """The tool for assistants: the same answer as the page."""
    ref = agent_read.identifier(id,False)
    seen = others_now(connect,caller.tenant,ref)
    with connect() as db:
        return everything(db,caller.tenant,ref,at,seen)


def tools():
    return dict(can_restart=can_restart)


def register(app, identity, connect):

    @app.get("/restart/{ref}")
    def ask(ref:str, at:AwareDatetime | None = None, user=Depends(identity)):
        now = datetime.now(timezone.utc)
        if at and not now-timedelta(minutes=5) <= at <= now+planned.FAR:
            raise HTTPException(422,"Choose a time that is not over and starts within a year.")
        seen = others_now(connect,user.tenant,ref)
        with connect() as db:
            found = everything(db,user.tenant,ref,at,seen)
            # An article may be meant for some people only. The page takes it from the articles that this person can read.
            found.pop("guides")
        return found | dict(manager=manager(user))
