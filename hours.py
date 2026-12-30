"""When something is meant to run or to be available. One line for a week, with its time zone:

    Mon-Fri 17:00-23:00, Sat-Sun 04:00-23:00 (Europe/Copenhagen)

The week keeps the time on the wall and its zone, because 17:00 stays 17:00 in summer. Every moment that follows from it is UTC.

Or it has no hours at all and runs "On demand", when somebody needs it. Then being off is no outage at any time.

It is an attribute like every other, for every kind of CI and from every source. What needs something else is available only
while that runs, by the same relationships as for impact. This says what should be. Nothing is switched on or off by it.

Three things are kept apart. Outside of its operating times something rests, and that is no outage. A planned outage is an
interruption on purpose, it belongs to one change and mostly has an end (planned.py). Everything else that is
silent inside of them is an outage, and it can be counted: the operating time that was missed."""
from datetime import datetime, time, timedelta, timezone
import re
from zoneinfo import ZoneInfo

NAME, STARTUP, WINDOW = "operating_times", "startup_seconds", "maintenance_window"
ON_DEMAND = "On demand"
DAYS = ("Mon","Tue","Wed","Thu","Fri","Sat","Sun")
DAY = 1440
PART = re.compile(r"(?i)(daily|mon|tue|wed|thu|fri|sat|sun)(?:\s*-\s*(mon|tue|wed|thu|fri|sat|sun))?\s+(\d{1,2}):(\d\d)\s*-\s*(\d{1,2}):(\d\d)")
GRACE = timedelta(minutes=20)    # Starting takes a while. This long at least, before anybody is called.
AHEAD = 9                        # Days. A week, and what crosses its ends.
LONG = 90                        # Days back that are counted.


def parse(text):
    """The zone, and for each day of the week its spans in minutes. A span over midnight belongs to the day it starts on."""
    found = re.fullmatch(r"(.+?)\s*\(([\w/+-]+)\)",str(text).replace("–","-").strip())
    if not found:
        return None
    try:
        zone = ZoneInfo(found[2])
    except (KeyError,ValueError,OSError):
        return None
    week = [[] for _ in DAYS]
    for piece in found[1].split(","):
        m = PART.fullmatch(piece.strip())
        if not m:
            return None
        start, end = int(m[3])*60+int(m[4]), int(m[5])*60+int(m[6])
        if int(m[4]) > 59 or int(m[6]) > 59 or start >= DAY or end > DAY or start == end:
            return None
        first = 0 if m[1].lower() == "daily" else DAYS.index(m[1].capitalize())
        last = 6 if m[1].lower() == "daily" else DAYS.index(m[2].capitalize()) if m[2] else first
        if m[1].lower() == "daily" and m[2]:
            return None
        for n in range((last-first)%7+1):
            week[(first+n)%7].append((start,end if end > start else end+DAY))
    return zone, [joined(spans) for spans in week]


def joined(spans):
    result = []
    for a,b in sorted(spans):
        if result and a <= result[-1][1]:
            result[-1] = (result[-1][0],max(b,result[-1][1]))
        else:
            result.append((a,b))
    return result


def usual(text):
    """The one way of writing it, so that two sources that mean the same say the same. None if it is something else."""
    # No hours need no zone. A form can put one behind everything.
    if re.fullmatch(r"(?i)on[\s-]*demand(?:\s*\([\w/+-]+\))?",str(text).strip()):
        return ON_DEMAND
    plan = parse(text)
    if not plan:
        return None
    zone, week = plan
    clock = lambda m:"24:00" if m == DAY else f"{m%DAY//60:02d}:{m%60:02d}"
    parts, day = [], 0
    while day < 7:
        last = day
        while last < 6 and week[last+1] == week[day]:
            last += 1
        name = "Daily" if (day,last) == (0,6) else DAYS[day] if day == last else DAYS[day]+"-"+DAYS[last]
        parts += [f"{name} {clock(a)}-{clock(b)}" for a,b in week[day]]
        day = last+1
    return ", ".join(parts)+f" ({zone.key})"


def times(text, now, back=AHEAD, ahead=AHEAD):
    """The spans around now as moments. The clock on the wall counts, so a change to summer time moves no start."""
    zone, week = parse(text)
    today, found = now.astimezone(zone).date(), []
    moment = lambda day,m:datetime.combine(day+timedelta(days=m//DAY),time(m%DAY//60,m%60),zone).astimezone(timezone.utc)
    for n in range(-back,ahead+1):
        day = today+timedelta(days=n)
        found += [(moment(day,a),moment(day,b)) for a,b in week[day.weekday()]]
    return joined(found)


def both(one, two):
    return [(max(a,c),min(b,d)) for a,b in one for c,d in two if max(a,c) < min(b,d)]


def without(spans, cuts):
    for c,d in cuts:
        spans = [piece for a,b in spans for piece in ((a,min(b,c)),(max(a,d),b)) if piece[0] < piece[1]]
    return spans


def said(item, name):
    if "resolved" in item:
        return item["resolved"].get(name,{}).get("value")
    return item.get("fields",{}).get(name)


def plan_of(item):
    return said(item,NAME)


def beneath(state):
    """What each thing needs directly, by the same rule as for impact."""
    from impact import spreads
    from inventory import unused
    under = {}
    for e in state["relation"].values():
        if e["active"] and spreads(state,e) == "yes" and not unused(state,e["target"]):
            under.setdefault(e["subject"],[]).append(e["target"])
    return under


def startup(state, ref):
    """From switching on until it can be used: first what it needs, then itself. Things beside each other start together,
    so the longest way counts. None if nobody said how long anything takes."""
    under, known = beneath(state), []

    def way(key, seen):
        own = said(state["item"][key],STARTUP)
        if type(own) is int:
            known.append(key)
        return (own if type(own) is int else 0)+max((way(k,seen | {k}) for k in under.get(key,()) if k not in seen),default=0)
    total = way(ref,{ref})
    return timedelta(seconds=total) if known else None


def reached(state, ref):
    """Itself and everything it is connected to as needed, first what is nearest. With all of several that do the same work."""
    under, found = beneath(state), [ref]
    for key in found:
        found += [k for k in sorted(under.get(key,[])) if k not in found]
    return found


def needed(state, ref, way=None):
    """Itself and everything it cannot do without. Of several where some are enough, none stands here, but what all of them need does.
    way: from impact.ways(), for whoever asks about many."""
    from impact import stops_alone, ways
    found = reached(state,ref)
    if not {g["subject"] for g in state.get("redundancy",{}).values()} & set(found):
        return found
    way = way or ways(state)
    return [k for k in found if stops_alone(way,k,ref)]


def on_demand(state, ref):
    """What of itself and everything it needs runs only when somebody wants it."""
    return [k for k in needed(state,ref) if plan_of(state["item"][k]) == ON_DEMAND]


def weeks(state, ref):
    """The weeks that decide when it is meant to run, its own first. Empty if something of it runs on demand: then no hour says anything."""
    if on_demand(state,ref):
        return []
    return [(k,t) for k in needed(state,ref) if (t := plan_of(state["item"][k])) and parse(t)]


def meant(state, ref, now=None):
    """Whether it is meant to run now, since when, until when, and who decides that. None if nothing says so."""
    now = now or datetime.now(timezone.utc)
    by = weeks(state,ref)
    if not by:
        return None
    spans = times(by[0][1],now)
    for _,text in by[1:]:
        spans = both(spans,times(text,now))
    zone = parse(by[0][1])[0]
    inside = next(((a,b) for a,b in spans if a <= now < b),None)
    before, after = [b for _,b in spans if b <= now], [a for a,_ in spans if a > now]
    on, since, until = bool(inside), inside[0] if inside else max(before,default=None), inside[1] if inside else min(after,default=None)
    takes = startup(state,ref)
    allowed = max(GRACE,takes or GRACE)
    # What decides now: of several, only those that are off themselves.
    off = [k for k,text in by if not any(a <= now < b for a,b in times(text,now))]
    return dict(next=("Runs until " if on else "Next start ")+iso(until) if until else "",week=weekly(by[0][1]) if len(by) == 1 else None,on=on,since=since,until=until,late=on and now-since >= allowed,allowed=allowed,starts_in=round(takes.total_seconds()) if takes else None,
                ready=since+takes if on and takes and now < since+takes else None,zone=zone.key,
                by=[dict(item=k,name=state["item"][k]["name"],times=text) for k,text in by],off=[k for k in off if k != ref],
                says=("Meant to run"+(" until "+iso(until) if until else "")) if on else "Off as planned"+(", starts "+iso(until) if until else ""),
                missed="Should be running since "+iso(since) if on else "")


def spans(state, ref, start, end):
    """When it is meant to run between two moments. None if nothing says so."""
    texts = [t for _,t in weeks(state,ref)]
    if not texts:
        return None
    found = [(start,end)]
    for text in texts:
        found = both(found,times(text,start,2,(end-start).days+2))
    return found


def missed(state, ref, since, now):
    """How much operating time passed between two moments. Only that counts, not the time in which it was meant to rest."""
    texts = [t for _,t in weeks(state,ref)]
    if not texts or since >= now:
        return timedelta(0)
    back = min((now-since).days+2,LONG)
    spans = [(since,now)]
    for text in texts:
        spans = both(spans,times(text,now,back))
    under = set(needed(state,ref))
    spans = without(spans,[(w["starts"],w["ends"]) for w in state.get("windows",()) if not w["off"] and under & set(w["items"])])
    return sum((b-a for a,b in spans),timedelta(0))


def weekly(text):
    """Operating hours of a normal week."""
    return round(sum(b-a for spans in parse(text)[1] for a,b in spans)/60)


def moment(value):
    """What a tool gives as "since": a time with a zone, or nothing that could be counted from."""
    try:
        found = value if isinstance(value,datetime) else datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return found if found.tzinfo else None
    except ValueError:
        return None


def iso(moment):
    """A moment inside of a sentence, always in UTC. The page writes it in the zone of the person who reads it."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def awake(said):
    """What a tool sees running, well or not."""
    return {k for k,a in said.items() if a["state"] in ("working","warning","problem") and not a.get("silent")}


def compared(state, ref, answer, now=None, runs=()):
    """The answer of a tool beside what is meant. runs: what the same tool sees running. Only for something that is off or silent. A problem on something that runs stays one."""
    if answer["state"] != "off" and not answer.get("silent"):
        return answer
    import planned
    now = now or datetime.now(timezone.utc)
    window = next(iter(planned.about(state,ref,now)),None)
    if window:
        return dict(answer,silent=True,state="off",says=planned.words(window),since=None,planned=True)
    wanted = on_demand(state,ref)
    # Something above it is excused only as long as nobody sees the thing itself running.
    if ref in wanted or wanted and not set(wanted) & set(runs):
        since = moment(answer.get("since"))
        return dict(answer,silent=True,state="off",says=("No answer" if answer.get("silent") else "Off")+(" since "+iso(since) if since else "")+", runs on demand",since=None,planned=True)
    plan = meant(state,ref,now)
    if not plan:
        return answer
    answer = dict(answer,silent=True)
    now = now or datetime.now(timezone.utc)
    since = moment(answer.get("since"))
    lost = missed(state,ref,since,now) if since else timedelta(0)
    if lost >= plan["allowed"]:
        # Silent through times in which it was meant to run. Resting now does not make that good.
        h = round(lost.total_seconds()/3600)
        count = f", {h} operating hour{'' if h == 1 else 's'} missed" if h else ""
        return dict(answer,state="problem",says=(plan["missed"] if plan["on"] else "Did not run when it should")+count,planned=False,missed_hours=h)
    if not plan["on"]:
        return dict(answer,state="off",says=plan["says"],since=None,planned=True)
    return dict(answer,state="problem",says=plan["missed"],planned=False) if plan["late"] else dict(answer,state="off",since=None,says="Starting"+(", ready about "+iso(plan["ready"]) if plan["ready"] else " since "+iso(plan["since"])),planned=True)
