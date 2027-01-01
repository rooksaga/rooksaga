"""Who gives first help and who repairs, when nobody was chosen more closely.

First help is chosen once for everything, because who reports something knows only the service and not what is broken. Who repairs is
one list, read from the top: the first line that fits and has somebody counts. A line is about a class, a location or both, and the
last one is about everything else. It never replaces a person who was chosen, and it gives no right: it says who is asked."""
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import people
from core.inventory import parents, resolve, retired, snapshot
from core.responsible import NOBODY, first_level, fits, members, signed_in
from core.rights import full

REST = "Everything else"
# When first help stops and gives it to the person who repairs. The same everywhere, so it is no setting.
HAND_OVER = ["Nothing that it may do helped","It is about sign-in, money or lost data","An important service is down","The person asks for a human"]


def read(db, tenant, entries):
    """What counts now. The last line is always there."""
    row = db.execute("SELECT id,rules FROM help_rules WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    if row:
        return dict(row["rules"],revision=row["id"])
    old = db.execute("SELECT party FROM task_fallback WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    first = first_level(entries)
    return dict(revision=0,first=dict(kind="party",id=first[0]) if first else None,lines=[],rest=dict(category=None,place=None,party=old and old["party"] and str(old["party"])))


def label(state, line):
    """What a line is about, in the words of the page."""
    path = lambda tree,k:tree[k]["name"] if k in tree else "something that is gone"
    said = [path(state["class"],line["category"])] if line["category"] else []
    return ", ".join(said+([path(state["place"],line["place"])] if line["place"] else [])) or REST


def fallback(db, tenant):
    """Who gets what no rule covers: the last line of the rules."""
    from core.articles import directory
    return read(db,tenant,directory(db,tenant))["rest"]["party"]


def unsaid(db, tenant, entries):
    """Whether nobody said yet who repairs. Rules that somebody saved once are an answer, also if they say “The administrators”."""
    rules = read(db,tenant,entries)
    return not rules["revision"] and not rules["rest"]["party"]


def keep_fallback(db, tenant):
    """Called after a change to people. The last rule must never lose its last person."""
    from core.articles import directory
    group = fallback(db,tenant)
    if group and not members(directory(db,tenant),group) & signed_in(db,tenant):
        raise HTTPException(422,"The rule for everything else needs an active person who can sign in. "
                                "Add someone else first, or choose another group or person under Settings, Assignment rules.")


class Rules:
    """The list for one state of the inventory."""
    def __init__(self, state, entries, kept):
        self.state, self.entries, self.one, self.lines, self.where = state, entries, kept["first"], [*kept["lines"],kept["rest"]], None

    def fits(self, line, key):
        item = self.state["item"][key]
        if line["category"] and line["category"] not in parents(self.state["class"],item["category"]):
            return False
        if not line["place"]:
            return True
        if self.where is None:
            from core.impact import whereabouts
            self.where = whereabouts(self.state)
        # Something at two places belongs to neither of them.
        at = self.where.get(key)
        return bool(at) and all(line["place"] in parents(self.state["place"],p) for p in at)

    def has(self, line):
        return bool(line["party"] and members(self.entries,line["party"]))

    def of(self, key):
        """The line that counts for a CI. One without somebody active is passed over."""
        return next((l for l in self.lines if self.has(l) and self.fits(l,key)),None)

    def party(self, key, why):
        line = self.of(key)
        if not line:
            return None, why
        return line["party"], f"{self.entries[line['party']]['name']} helps through the rule “{label(self.state,line)}”"+("" if why == NOBODY else ", because "+why[0].lower()+why[1:])

    def first(self, agents):
        """Who gives first help, or nobody. An agent that is switched off is nobody."""
        one = self.one
        if not one:
            return None
        name = agents[one["id"]]["name"] if one["kind"] == "agent" and one["id"] in agents else self.entries[one["id"]]["name"] if one["kind"] == "party" and members(self.entries,one["id"]) else None
        return name and dict(name=name,agent=one["kind"] == "agent",why="gives first help for everything")


class First(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    kind: Literal["agent","party"]
    id: str = Field(max_length=100)


class Line(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    category: str | None=Field(default=None,max_length=100)
    place: str | None=Field(default=None,max_length=100)
    party: UUID | None=Field(default=None,strict=False)


class New(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    revision: int=Field(ge=0)
    first: First | None=None
    lines: list[Line]=Field(max_length=50)
    rest: Line


def register_assign(app, identity, connect):
    from core.callers import active_agents
    from core.articles import directory
    from core.duties import finder_of
    from core.impact import spots, whereabouts

    def administrator(user=Depends(identity)):
        if not full(user):
            raise HTTPException(403,"Administrator required")
        return user

    def counted(finder, kept):
        """For each line how many CIs it covers, and for how many of them somebody was chosen."""
        rules = Rules(finder.state,finder.entries,kept)
        result = [dict(covers=0,chosen=0,empty=bool(l["party"]) and not rules.has(l)) for l in rules.lines]
        for key in finder.state["item"]:
            if not retired(finder.state,key):
                line = rules.of(key)
                n = result[next((i for i,l in enumerate(rules.lines) if l is line),-1)]
                n["covers"] += 1
                n["chosen"] += bool(finder.chosen(key)[0])
        return result

    @app.get("/assign.js")
    def script(user=Depends(identity)):
        return FileResponse("assign.js",media_type="text/javascript")

    @app.get("/assign")
    def show(user=Depends(administrator)):
        with connect() as db:
            finder = finder_of(db,user.tenant)
            state, entries, linked = finder.state, finder.entries, signed_in(db,user.tenant)
            kept, agents, me = read(db,user.tenant,entries), active_agents(db,user.tenant), people.person_of(db,user)
        items = [k for k in state["item"] if not retired(state,k)]
        # Only classes that something has. The path shows what a line for a wider class takes in.
        used = {c for k in items for c in parents(state["class"],state["item"][k]["category"])}|{l["category"] for l in kept["lines"] if l["category"] in state["class"]}
        path = lambda k:" / ".join(state["class"][p]["name"] for p in reversed(list(parents(state["class"],k))))
        places = [dict(id=p["id"],name=p["name"]) for p in spots(state,whereabouts(state),items) if p["id"] != "missing"]
        seen = {p["id"] for p in places}
        places += [dict(id=l["place"],name=state["place"][l["place"]]["name"]) for l in kept["lines"] if l["place"] in state["place"] and l["place"] not in seen]
        asked = kept["rest"]["party"]
        return dict(kept,counts=counted(finder,kept),hand_over=HAND_OVER,places=places,
                    classes=sorted((dict(id=k,name=path(k)) for k in used),key=lambda c:c["name"].casefold()),
                    agents=sorted((dict(id=k,name=a["name"]) for k,a in agents.items()),key=lambda a:a["name"].casefold()),
                    parties=sorted((dict(id=k,name=e["name"],kind=e["kind"],me=bool(me) and k == str(me["id"])) for k,e in entries.items() if k == asked or fits(e,"support") and members(entries,k) & linked),
                                   key=lambda p:(p["kind"],p["name"].casefold())))

    def checked(db, user, n):
        """The list as it would be stored, or what is wrong with it."""
        def refuse(text):
            raise HTTPException(422,text)
        finder = finder_of(db,user.tenant)
        state, entries, agents, linked = finder.state, finder.entries, active_agents(db,user.tenant), signed_in(db,user.tenant)
        now, seen = read(db,user.tenant,entries), set()
        if n.rest.category or n.rest.place:
            refuse("The last line is for everything else and has no class and no location.")
        before = {l["party"] for l in [*now["lines"],now["rest"]]}
        one = n.first and n.first.model_dump()
        if one and one != now["first"] and not (one["id"] in agents if one["kind"] == "agent" else one["id"] in entries and fits(entries[one["id"]],"support") and members(entries,one["id"])):
            refuse("Choose an active agent, a person or a group for support for first help.")
        for l in [*n.lines,n.rest]:
            party = l.party and str(l.party)
            if l is not n.rest:
                if not l.category and not l.place:
                    refuse("Choose a class or a location for each line. The last line is for everything else.")
                if l.category and l.category not in state["class"] or l.place and l.place not in state["place"]:
                    refuse("A class or a location of a line is gone. Choose another one.")
                if not party:
                    refuse(f"Choose who repairs for “{label(state,l.model_dump())}”.")
                if (l.category,l.place) in seen:
                    refuse(f"There are two lines for “{label(state,l.model_dump())}”.")
                seen.add((l.category,l.place))
            if party and party not in before and not (party in entries and fits(entries[party],"support") and members(entries,party) & linked):
                refuse("Choose somebody who can sign in here, or a group for support with somebody in it.")
        return finder, now, dict(first=one,lines=[l.model_dump(mode="json") for l in n.lines],rest=n.rest.model_dump(mode="json"))

    @app.post("/assign/count")
    def count(n:New,user=Depends(administrator)):
        """What a list would cover, before it is saved."""
        with connect() as db:
            finder, _, kept = checked(db,user,n)
            return counted(finder,kept)

    @app.post("/assign")
    def save(n:New,user=Depends(administrator)):
        with connect() as db:
            people.lock(db,user.tenant)
            _, now, kept = checked(db,user,n)
            if now["revision"] != n.revision:
                raise HTTPException(409,"Somebody else changed the rules. The page shows the current ones.")
            db.execute("INSERT INTO help_rules(tenant,rules,actor) VALUES (%s,%s,%s)",(user.tenant,Jsonb(kept),user.subject))
            keep_fallback(db,user.tenant)
        return dict(saved=True)
