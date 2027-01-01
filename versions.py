"""Which version of an application runs, and which one the automation asks for.

What runs is told by the application itself or by the container it runs in. What should be there stands in the defaults
of the role that installs it. The two are never mixed: a planned version is not an installed one."""
from datetime import datetime, timedelta, timezone
import re
from types import SimpleNamespace

from core.appstate import current, having
from core.inventory import retired, snapshot

SHOULD, DAY = "planned_version", timedelta(days=1)
# How a fact says that this version really runs.
TOLD, CONTAINER = "told by the application", "said by the container it runs in"
# The app that reads the repository of the automation.
APP, SOURCE = next(iter(having("repository.read").items()))


def number(text):
    """The numbers of a version, without the letters around them."""
    found = re.match(r"[vV]?([0-9]+(?:\.[0-9]+)*)",str(text))
    return found.group(1).split(".") if found else []


def agree(one, other):
    """3.4 and 3.4.1 say the same: the shorter one names the line."""
    a, b = number(one), number(other)
    n = min(len(a),len(b))
    return a[:n] == b[:n] if n else str(one) == str(other)


def of(facts):
    """What the tools say about one CI: the version that runs and the one that is asked for, or None for each. What is seen now counts first."""
    rows = sorted(facts,key=lambda f:f["state"] != "seen")
    runs = next((f for how in (TOLD,CONTAINER) for f in rows if f["attribute"] == "version" and f["how"] == how),None)
    return runs, next((f for f in rows if f["attribute"] == SHOULD),None)


def lines(facts):
    """Both, in words for the page of the CI."""
    runs, should = of(facts)
    return ([dict(says="Runs "+runs["value"],by=runs["how"])] if runs else [])+([dict(says="Should be "+should["value"],by="says the automation, "+should["how"])] if should else [])


def beside(db, tenant, state, ref, facts):
    return dict(versions=lines(facts))


def warnings(facts, now=None):
    """CIs where the two have differed for more than a day, in the form of leaving.warnings. Good to know, no alarm."""
    now, found = now or datetime.now(timezone.utc), {}
    for key,rows in facts.items():
        runs, should = of(rows)
        if runs and should and runs["state"] == should["state"] == "seen" and not agree(runs["value"],should["value"]) and (since := now-max(runs["recorded_at"],should["recorded_at"])) >= DAY:
            days = since.days
            found[key] = [dict(level="note",text=f"It runs {runs['value']}, but the automation asks for {should['value']}."+(f" That is so for {days} day{'s' if days > 1 else ''}." if days else ""))]
    return found


def pairs(db, tenant, state):
    """Program to its words, and the role that installs it on its machine."""
    import applications
    from core import inventory, dots
    import installed
    import starter
    facts, said, found = dots.stored(db,tenant), installed.choices(db,tenant), []
    mine, on = inventory.programs(state), inventory.edges(state,"runs-on")
    for key in mine:
        item = state["item"][key]
        name = str(item["fields"].get("software") or item["name"])
        for machine in sorted(m for k,m in on if k == key and not retired(state,m)):
            there = {r for f in facts.get(machine,()) if f["attribute"] == "automation_roles" for r in str(f["value"]).split(", ")}
            chosen = sorted(r for (r,m),c in said.items() if m == machine and c["item"] == key and c["outcome"] == "here" and r in there)
            role = chosen[0] if chosen else applications.installs(facts.get(machine,[]),name)
            if role:
                found.append((key,role,starter.tokens(name)))
    return found


def fits(variables, role, words, alone):
    """The one version that belongs to this program. A version of a helper, such as its database, has another word in its name."""
    import starter
    own, whole = set(), set()
    for name,value in variables.items():
        named = {w for w in name.casefold().split("_") if w}-{"version"}
        if named <= words | starter.tokens(role):
            (own if named & words else whole).add(value)
    values = own or (whole if alone else set())
    return next(iter(values)) if len(values) == 1 else ""


def feed(db, tenant):
    """The planned versions in the form of every other source. None if no role belongs to an application with a CI."""
    if not current(db,tenant,APP)["enabled"] or not SOURCE.ready():
        return None
    rows = pairs(db,tenant,snapshot(db,tenant))
    if not rows:
        return None

    def discover(_):
        found = SOURCE.roles.versions(SOURCE.config(),{role for _,role,_ in rows})
        said = {}
        for key,role,words in rows:
            value = fits(found.get(role,{}),role,words,len({k for k,r,_ in rows if r == role}) == 1)
            if value:
                said.setdefault(key,{})[value] = role
        # Two machines, two roles, two versions: nobody can say which one is meant.
        return [dict(ref="planned:"+key,item=key,how="default of the role "+next(iter(v.values())),source="planned",external=key,name="",fields={SHOULD:next(iter(v))})
                for key,v in said.items() if len(v) == 1], {}
    return dict(provider=APP,connection="",title=SOURCE.manifest["name"]+", roles",app=SimpleNamespace(manifest={"dots":{"planned":"is"}},discover=discover))
