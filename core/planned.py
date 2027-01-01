"""Planned outages. Somebody says once what is interrupted, from when until when and why, and the clock does the rest.

A window is planned, running or over by the time it is, and a CI in a running window is in maintenance. Nobody has to switch
that on or back, and nothing is written for it, so nothing can be forgotten. Outside of its operating times something rests
(hours.py), and that is no outage. A maintenance window says when something may be interrupted, and changes nothing by itself. Silence after the end of a window is an outage again."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from core import hours, week
from core.rights import manager

NEVER = datetime(9999,1,1,tzinfo=timezone.utc)    # The end of an outage whose end nobody knows yet.
LONGEST, FAR, BACK = timedelta(days=31), timedelta(days=366), timedelta(days=hours.LONG)
MOST = 50
# What api.py brings: (db, tenant, state) gives a function from CIs to more fields about those whom an outage of them touches.
TOUCHED = []


def refuse(status, text):
    raise HTTPException(status,text)


def read(db, tenant, since=None):
    """The newest state of each window that ends after since."""
    rows = db.execute("""SELECT * FROM (SELECT DISTINCT ON (record) * FROM outage_window WHERE tenant=%s ORDER BY record,revision DESC) w
        WHERE ends>%s OR open_end AND NOT called_off ORDER BY starts,id""",(tenant,since or datetime.now(timezone.utc)-BACK)).fetchall()
    return [dict(record=str(r["record"]),revision=r["revision"],starts=r["starts"],ends=NEVER if r["open_end"] and not r["called_off"] else r["ends"],look=r["ends"],open=r["open_end"],why=r["why"],party=r["party"],items=list(r["items"]),off=r["called_off"],actor=r["actor"],at=r["recorded_at"]) for r in rows]


def state_of(w, now):
    return "called off" if w["off"] else "planned" if now < w["starts"] else "running" if now < w["ends"] else "over"


def words(w):
    return "In maintenance, the end is not known" if w["open"] else "In maintenance until "+hours.iso(w["ends"])


def attach(state, windows, now=None):
    """Into a snapshot: all windows, and on each CI the one that runs now. It is only for reading and is never saved with the CI."""
    now = now or datetime.now(timezone.utc)
    state["windows"] = windows
    for w in windows:
        if state_of(w,now) == "running":
            for key in w["items"]:
                if key in state["item"]:
                    state["item"][key]["window"] = dict(record=w["record"],why=w["why"],until=None if w["open"] else w["ends"],says=words(w))
    return state


def about(state, ref, now, wanted=("running",)):
    """The windows for a CI itself or for something it needs."""
    windows = [w for w in state.get("windows",()) if state_of(w,now) in wanted]
    if not windows:
        return []
    under = set(hours.needed(state,ref))
    found = [w for w in windows if under & set(w["items"])]
    if found or not state.get("redundancy"):
        return found
    # Several that do the same work: one of them is no loss, and all of them at once are.
    from core.impact import stopping, ways
    way = ways(state)
    stops = lambda rows:ref in stopping(way,[k for w in rows for k in w["items"]])[0]
    found = [w for w in windows if stops([w])]
    if found or wanted != ("running",) or not stops(windows):
        return found
    near = set(hours.reached(state,ref))
    return [w for w in windows if near & set(w["items"])]


def out(state, starts, ends):
    """What is interrupted on purpose at some time between these moments, so it takes over from nobody."""
    return {k for w in state.get("windows",()) if not w["off"] and w["starts"] < ends and w["ends"] > starts for k in w["items"]}


def nearest(state, ref, now=None):
    """For the page of a CI: the window that runs, or the next one within a month."""
    now = now or datetime.now(timezone.utc)
    w = next(iter(about(state,ref,now)),None) or next((w for w in about(state,ref,now,("planned",)) if w["starts"] < now+timedelta(days=31)),None)
    if not w:
        return None
    others = [state["item"][k]["name"] for k in w["items"] if k in state["item"] and k != ref]
    return dict(record=w["record"],why=w["why"],running=state_of(w,now) == "running",of=[] if ref in w["items"] else others,
                says=words(w) if state_of(w,now) == "running" else "Maintenance starts "+hours.iso(w["starts"])+("" if w["open"] else ", until "+hours.iso(w["ends"])))


def should(state, now=None):
    """What each CI should be right now, from everything that was said: running, resting, on demand or in maintenance, and until when.
    Only for those that something was said about, or about something they need."""
    from core.impact import spreads
    from core.inventory import unused
    now = now or datetime.now(timezone.utc)
    over, found = {}, {}
    for e in state["relation"].values():
        if e["active"] and spreads(state,e) == "yes" and not unused(state,e["target"]):
            over.setdefault(e["target"],[]).append(e["subject"])
    queue = [k for k,i in state["item"].items() if hours.plan_of(i) or i.get("window")]
    reached = set(queue)
    for key in queue:
        for k in over.get(key,()):
            if k not in reached:
                reached.add(k)
                queue.append(k)
    for key in reached:
        w = next(iter(about(state,key,now)),None)
        if w:
            found[key] = dict(state="maintenance",until=None if w["open"] else w["ends"],says=words(w))
            continue
        if hours.on_demand(state,key):
            found[key] = dict(state="on-demand",until=None,says="Runs on demand")
            continue
        m = hours.meant(state,key,now)
        if m:
            found[key] = dict(state="running" if m["on"] else "resting",until=m["until"],
                              says=("Runs" if m["on"] else "Resting")+(" until "+hours.iso(m["until"]) if m["until"] else ""))
    return found


def allowed(state, items, starts, ends, now=None, down=()):
    """Whether everybody concerned lets it be interrupted then. A maintenance window is a permission: the things themselves and all
    that need them have to agree. None if nobody ever said when. It is said, and nothing is forbidden by it. down: what does not run anyway."""
    from core.impact import impact
    now = now or datetime.now(timezone.utc)
    keys = list(dict.fromkeys([*items,*(a["item"] for k in items for a in impact(state,k,down={*items,*down,*out(state,starts,ends)})["affected"])]))
    said = [(k,t) for k in keys if (t := hours.said(state["item"][k],hours.WINDOW)) and week.parse(t)]
    if not said:
        return None
    def common(start, days):
        spans = [(start,start+timedelta(days=days))]
        for _,text in said:
            spans = hours.both(spans,hours.times(text,start,2,days+2))
        return spans
    inside = any(a <= starts and ends <= b for a,b in common(starts-timedelta(days=1),(ends-starts).days+3))
    after = None if inside else next((a for a,b in common(max(now,min(starts,now+FAR)),15) if b-a >= ends-starts),None)
    return dict(inside=inside,next=after,by=[dict(item=k,name=state["item"][k]["name"],times=t) for k,t in said][:8])


def told(db, tenant, state):
    """The names of people and groups, and what others say about those whom it touches."""
    from core.articles import directory
    parts = [give(db,tenant,state) for give in TOUCHED]
    return SimpleNamespace(entries=directory(db,tenant),of=lambda keys:{k:v for tell in parts for k,v in tell(keys).items()})


def effect(state, items, starts, ends, who):
    """Whom it touches, and whether anybody would notice: outside of all operating times nobody does."""
    from core.impact import impact, waits
    from core.inventory import parents, unused
    found, later, down = {}, [], {*items,*out(state,starts,ends)}
    for key in items:
        hit = impact(state,key,down=down)
        later += [r["name"] for r in hit["later"] if unused(state,r["item"])]
        for a in hit["affected"]:
            if a["item"] not in items:
                found[a["item"]] = a["name"]
    service = lambda k:"Service" in parents(state["class"],state["item"][k]["category"])
    services = sorted((n for k,n in found.items() if service(k)),key=str.casefold)+sorted(state["item"][k]["name"] for k in items if service(k) and not unused(state,k))
    spans = [hours.spans(state,k,starts,ends) for k in items]
    return dict(services=services,later=waits([*later,*(state["item"][k]["name"] for k in items if unused(state,k))]),others=sorted((n for k,n in found.items() if not service(k)),key=str.casefold),
                rests=all(s is not None and not s for s in spans),allowed=allowed(state,items,starts,ends),**who.of({*found,*(k for k in items if not unused(state,k))}))


def shown(state, w, now, who):
    named = [dict(item=k,name=state["item"][k]["name"]) for k in w["items"] if k in state["item"]]
    return dict(record=w["record"],revision=w["revision"],starts=w["starts"],ends=w["ends"],look=w["look"],open=w["open"],why=w["why"],state=state_of(w,now),items=named,party=w["party"],
                who=who.entries.get(w["party"],{}).get("name"),by=w["actor"],**effect(state,[i["item"] for i in named],w["starts"],min(w["ends"],w["starts"]+LONGEST),who))


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    starts: AwareDatetime
    ends: AwareDatetime
    # The end is not known. Then "ends" is the day on which somebody looks again.
    open: bool = False
    why: str = Field(min_length=1,max_length=200,pattern=r"^[^\x00-\x1f]*$")
    party: str = Field(default="",max_length=64)
    items: list[str] = Field(min_length=1,max_length=MOST)


class Look(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts: AwareDatetime
    ends: AwareDatetime
    items: list[str] = Field(min_length=1,max_length=MOST)


class Stop(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(gt=0)


def register_planned(app, identity, connect):
    from core.articles import directory
    from core.inventory import resolve, retired, snapshot

    def administrator(user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        return user

    def lock(db, tenant):
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('windows'))",(tenant,))

    def current(db, user, record):
        old = next((w for w in read(db,user.tenant) if w["record"] == str(record)),None)
        return old or refuse(404,"There is no such window.")

    def add(db, user, record, revision, w, **more):
        w = w | more
        db.execute("""INSERT INTO outage_window(tenant,record,revision,starts,ends,why,party,items,called_off,open_end,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                   (user.tenant,record,revision,w["starts"],w["look"],w["why"],w["party"],w["items"],w.get("off",False),w["open"],user.subject))

    def in_use(state, items):
        items = list(dict.fromkeys(items))
        if any(k not in state["item"] or retired(state,k) for k in items):
            refuse(422,"Choose CIs that are in use.")
        return items

    @app.get("/planned.js")
    def script(user=Depends(identity)):
        return FileResponse("planned.js",media_type="text/javascript")

    @app.get("/planned")
    def show(start: AwareDatetime, end: AwareDatetime, user=Depends(identity)):
        """The windows of the next month, and one line for everything with operating times or a window in the time asked for."""
        if not start < end <= start+timedelta(days=32):
            refuse(422,"Ask for at most a month at once.")
        now = datetime.now(timezone.utc)
        with connect() as db:
            state = snapshot(db,user.tenant)
            who = told(db,user.tenant,state)
        resolve(state)
        windows = [w for w in state["windows"] if not w["off"]]
        coming = [shown(state,w,now,who) for w in windows if state_of(w,now) in ("planned","running") and w["starts"] < now+timedelta(days=31)]
        inside = [w for w in windows if w["starts"] < end and w["ends"] > start]
        own = {k for k,i in state["item"].items() if hours.plan_of(i) and week.parse(hours.plan_of(i)) and not retired(state,k)}
        from core.impact import ways
        lanes, way = [], ways(state)
        for key in own | {k for w in inside for k in w["items"] if k in state["item"]}:
            follow = sorted(state["item"][k]["name"] for k in state["item"] if k not in own and k != key and key in hours.needed(state,k,way)) if key in own else []
            lanes.append(dict(item=key,name=state["item"][key]["name"],follow=follow[:6],more=max(0,len(follow)-6),times=hours.plan_of(state["item"][key]) if key in own else None,
                              runs=hours.spans(state,key,start,end),windows=[dict(record=w["record"],starts=w["starts"],ends=w["ends"],open=w["open"],why=w["why"],state=state_of(w,now)) for w in inside if key in w["items"]]))
        return dict(now=now,manager=manager(user),windows=coming,lanes=sorted(lanes,key=lambda l:l["name"].casefold()))

    @app.get("/planned/item/{ref}")
    def of_item(ref: str, user=Depends(identity)):
        """Every window of one CI, the past ones too."""
        now = datetime.now(timezone.utc)
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                refuse(404,"Unknown CI")
            rows = [w for w in read(db,user.tenant,datetime(2000,1,1,tzinfo=timezone.utc)) if ref in w["items"]]
            who = told(db,user.tenant,state)
        resolve(state)
        return dict(windows=[shown(state,w,now,who) for w in reversed(rows)][:50])

    @app.post("/planned/look")
    def look(l: Look, user=Depends(administrator)):
        """Before saving: whom it touches. Nothing is stored."""
        with connect() as db:
            state = snapshot(db,user.tenant)
            who = told(db,user.tenant,state)
        resolve(state)
        if not l.starts < l.ends <= l.starts+LONGEST:
            refuse(422,"The end comes after the start, and at most a month later.")
        return effect(state,in_use(state,l.items),l.starts,l.ends,who)

    @app.post("/planned")
    def save(w: Window, user=Depends(administrator)):
        now = datetime.now(timezone.utc)
        if not w.starts < w.ends <= w.starts+(FAR if w.open else LONGEST):
            refuse(422,"Choose a day to look again within a year." if w.open else "The end comes after the start, and at most a month later. If you do not know it, say so.")
        if w.open and not w.party:
            refuse(422,"Choose who looks again, or it could rest forever.")
        if w.ends <= now or w.starts > now+FAR:
            refuse(422,"Choose a time that is not over and starts within a year.")
        with connect() as db:
            lock(db,user.tenant)
            state = snapshot(db,user.tenant)
            items = in_use(state,w.items)
            if w.party and not directory(db,user.tenant).get(w.party,{}).get("active"):
                refuse(422,"Choose a person or group from the list.")
            record, revision = w.record or uuid4(), 1
            if w.record:
                old = current(db,user,w.record)
                if old["revision"] != w.revision:
                    refuse(409,"Somebody changed it meanwhile. Look at it again.")
                if state_of(old,now) in ("over","called off"):
                    refuse(409,"This window is closed. Plan a new one.")
                if state_of(old,now) == "running" and w.starts != old["starts"]:
                    refuse(422,"It runs already, so the start stays. You can change the end.")
                revision = old["revision"]+1
            add(db,user,record,revision,dict(starts=w.starts,look=w.ends,open=w.open,why=w.why,party=w.party,items=items))
        return dict(record=str(record),revision=revision)

    @app.post("/planned/{record}/stop")
    def stop(record: UUID, s: Stop, user=Depends(administrator)):
        """Before the start it is called off. While it runs, it ends now."""
        now = datetime.now(timezone.utc)
        with connect() as db:
            lock(db,user.tenant)
            old = current(db,user,record)
            if old["revision"] != s.revision:
                refuse(409,"Somebody changed it meanwhile. Look at it again.")
            was = state_of(old,now)
            if was not in ("planned","running"):
                refuse(409,"This window is closed already.")
            add(db,user,record,old["revision"]+1,old,**(dict(off=True) if was == "planned" else dict(look=now,open=False)))
        return dict(state="called off" if was == "planned" else "over")
