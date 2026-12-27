"""May this be restarted, and when? The answer comes from what is recorded: the services that stop with it, when each of them is used,
and the times that were agreed. Nothing is restarted here, and nothing is stored.

It never guesses. If nobody said when a service is used, the answer is to ask first, and it names that service."""
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import AwareDatetime

import hours
import planned
from impact import impact
from inventory import parents, resolve, retired, snapshot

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


def answer(state, ref, stops, at, takes):
    """What speaks for and against this moment. stops: the services that stop with it."""
    end = at+takes
    name = lambda k:state["item"][k]["name"]
    tell = lambda verdict,why:dict(at=at,verdict=verdict,why=why)
    under = set(hours.needed(state,ref))
    plan = next((w for w in state.get("windows",()) if not w["off"] and under & set(w["items"]) and w["starts"] <= at and end <= w["ends"]),None)
    if plan:
        return tell("yes",f"A planned outage runs then: {plan['why']}.")
    agreed = planned.allowed(state,[ref],at,end)
    if agreed:
        by = listed(b["name"] for b in agreed["by"])
        return tell("yes",f"It is inside the maintenance window. That was agreed for {by}.") if agreed["inside"] else tell("no",f"It is outside of the maintenance window that was agreed for {by}.")
    if not stops:
        return tell("yes","No service stops with it, as far as recorded.")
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


def better(state, ref, stops, now, takes):
    """The next moment that fits. Only where something ends or an agreed window begins can the answer change."""
    marks = {b for k in stops for _,b in hours.spans(state,k,now,now+AHEAD) or ()}
    agreed = planned.allowed(state,[ref],now,now+takes)
    if agreed and agreed["next"]:
        marks.add(agreed["next"])
    marks |= {w["starts"] for w in state.get("windows",()) if not w["off"] and ref in w["items"]}
    for at in sorted(m for m in marks if now < m < now+AHEAD)[:80]:
        found = answer(state,ref,stops,at,takes)
        if found["verdict"] == "yes":
            return found
    return None


def look(state, ref, at=None, now=None):
    now = now or datetime.now(timezone.utc)
    if not possible(state,ref):
        raise HTTPException(422,"This is nothing that can be restarted.")
    hit = impact(state,ref)
    is_service = lambda k:"Service" in parents(state["class"],state["item"][k]["category"])
    stops = sorted((a["item"] for a in hit["affected"] if is_service(a["item"])),key=lambda k:state["item"][k]["name"].casefold())
    own = hours.said(state["item"][ref],hours.STARTUP)
    takes = timedelta(seconds=own) if type(own) is int and own > 0 else None
    span = takes or USUAL
    first = answer(state,ref,stops,now,span)
    row = lambda k:dict(item=k,name=state["item"][k]["name"],times=(hours.weeks(state,k) or [(k,None)])[0][1],
                        runs=(m := hours.meant(state,k,now)) and m["on"])
    return dict(item=ref,name=state["item"][ref]["name"],now=first,better=None if first["verdict"] == "yes" else better(state,ref,stops,now,span),
                chosen=answer(state,ref,stops,at,span) if at else None,minutes=round(span.total_seconds()/60) or 1,known=takes is not None,
                services=[row(k) for k in stops],others=[dict(item=a["item"],name=a["name"]) for a in hit["affected"] if not is_service(a["item"])],
                unclear=[dict(item=a["item"],name=a["name"]) for a in hit["unclear"]][:SHOWN],later=" ".join(x for x in (hit["note"] if hit["status"] == "planned" else "",hit["later_note"]) if x))


def everything(db, tenant, ref, at=None):
    """The answer, whom to tell, and who helps if it does not come back."""
    from agent_read import documents
    from duties import finder_of, on_failure
    from entitled import Who
    finder = finder_of(db,tenant)
    if ref not in finder.state["item"]:
        raise HTTPException(404,"Unknown CI")
    found = look(finder.state,ref,at)
    helps = on_failure(db,tenant,finder,ref)
    return found | dict(may_use=Who(db,tenant,finder.state).reach(s["item"] for s in found["services"]),tell=helps["inform"],helps=helps["steps"],guides=[d for d in documents(db,tenant,finder.state,ref) if d["about"] == "this CI"])


def register_restart(app, identity, connect):
    from integrations import manager

    @app.get("/restart.js")
    def script(user=Depends(identity)):
        return FileResponse("restart.js",media_type="text/javascript")

    @app.get("/restart/{ref}")
    def ask(ref:str, at:AwareDatetime | None = None, user=Depends(identity)):
        now = datetime.now(timezone.utc)
        if at and not now-timedelta(minutes=5) <= at <= now+planned.FAR:
            raise HTTPException(422,"Choose a time that is not over and starts within a year.")
        with connect() as db:
            found = everything(db,user.tenant,ref,at)
            # An article may be meant for some people only. The page takes it from the articles that this person can read.
            found.pop("guides")
        return found | dict(manager=manager(user))
