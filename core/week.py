"""A week of operating times as one line of text, and back. What follows from it for a CI stands in hours.py."""
import re
from zoneinfo import ZoneInfo

ON_DEMAND = "On demand"
DAYS = ("Mon","Tue","Wed","Thu","Fri","Sat","Sun")
DAY = 1440
PART = re.compile(r"(?i)(daily|mon|tue|wed|thu|fri|sat|sun)(?:\s*-\s*(mon|tue|wed|thu|fri|sat|sun))?\s+(\d{1,2}):(\d\d)\s*-\s*(\d{1,2}):(\d\d)")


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
