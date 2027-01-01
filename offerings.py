"""Backup as a service: offerings that promise something, whether each promise is kept and who says so, and what is left if
something is lost.

backups.py knows the copies. Here stands what people decided about them: which service keeps copies, what its offerings promise,
and which broken promise somebody accepted. Everything else is worked out and never stored. No product, no kind of storage and
no person is named here. What has a copy is protected by the service and does not depend on it."""
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from uuid import UUID, uuid4, uuid5

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import Field

import backups
from core import clock
from core.rights import full, role
from backups import ANSWERS, Strict, refuse, some
from copied import LATE, QUIET, often, span
from core.inventory import OUTSIDE, Change, change, parents, resolve, retired, snapshot, write

# What an offering can promise. Each one may be left out.
KINDS = "device", "place", "hours", "days", "months"
# A service gets these two at first, each named after what a copy survives. A person changes what does not fit.
SUGGESTED = (dict(name="Survives a broken device",suits="work",hours=168,device=True,place=False,days=None,months=None),
             dict(name="Survives fire or theft",suits="never",hours=24,device=True,place=True,days=None,months=12))
# A location that holds several places. What is lost together is the place below it.
WIDE = {"continent","country","region","state","county","city","town","municipality"}
# "seen": a tool sees the copy, and nobody checked whether it can be read. "open": nobody promised anything.
ORDER = "broken", "unknown", "open", "seen", "waiting", "accepted", "kept"
CHOICE = UUID("5b1c0b52-6e0e-4a53-9c0b-0f6e6a0e7d11")
LONG = timedelta(days=400)
# Tools check their copies again about once a month. So long a check speaks for the newer copies, too.
CHECKED = timedelta(days=45)


class Offering(Strict):
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    service: str = Field(min_length=1,max_length=64)
    name: str = Field(min_length=1,max_length=80,pattern=r"^[^\x00-\x1f]*$")
    suits: Literal["","work","never"] = ""
    hours: int | None = Field(default=None,ge=1,le=24*366)
    device: bool = False
    place: bool = False
    days: int | None = Field(default=None,ge=1,le=3660)
    months: int | None = Field(default=None,ge=1,le=60)
    active: bool = True


class Keeps(Strict):
    service: str = Field(min_length=1,max_length=64)
    on: bool


class Answer(Strict):
    items: list[str] = Field(min_length=1,max_length=200)
    # Empty: it is taken back, and the answer of its services counts again.
    answer: Literal["","again","work","never"]
    reason: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


class Accept(Strict):
    items: list[str] = Field(min_length=1,max_length=200)
    promise: Literal["device","place","hours","days"]
    # Without a reason the promise counts again.
    reason: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


class Choose(Strict):
    item: str = Field(min_length=1,max_length=64)
    offering: UUID | None = None


class Looked(Strict):
    record: UUID
    revision: int = Field(ge=1)
    looked_on: date


class Pool(Strict):
    device: str = Field(min_length=1,max_length=64)
    name: str = Field(min_length=1,max_length=255,pattern=r"^[^\x00-\x1f]*$")
    may_fail: int | None = Field(default=None,ge=0,le=99)
    monitored_as: str = Field(default="",max_length=200,pattern=r"^[^\x00-\x1f]*$")


def read(db, tenant):
    """What people decided: the offerings by their record, and the choices by CI. They lie beside the copies that somebody wrote down."""
    offers, choices = {}, {}
    for r in db.execute("""SELECT DISTINCT ON (record) *,min(recorded_at) OVER (PARTITION BY record) AS first FROM backup_revision
            WHERE tenant=%s AND body->>'kind' IN ('offering','choice') ORDER BY record,revision DESC""",(tenant,)):
        row = dict(r["body"],record=str(r["record"]),revision=r["revision"],recorded_at=r["recorded_at"],first=r["first"])
        if row["kind"] == "offering":
            offers[row["record"]] = row
        else:
            choices[row["item"]] = row
    return offers, choices


def keep(db, user, record, revision, body, reason):
    db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor) VALUES (%s,%s,%s,%s,%s,%s)",(user.tenant,record,revision,Jsonb(body),reason,user.subject))


def noon(day):
    return datetime.combine(date.fromisoformat(day),time(12),timezone.utc)


class Kept:
    """Promise and proof for one state of the inventory. Nothing here asks a tool."""
    def __init__(self, db, tenant, b, service=""):
        self.b, self.state, self.now = b, b.state, datetime.now(timezone.utc)
        offers, self.choices = read(db,tenant)
        self.offers = sorted((o for o in offers.values() if o["active"] and b.usable(o["service"])),key=lambda o:(o["first"],o["suits"] != "work",o["name"]))
        self.services = list(dict.fromkeys(o["service"] for o in self.offers))
        # Before a service keeps copies, the suggestion shows what it would say.
        self.suggested = not self.offers
        if self.suggested:
            self.offers = [dict(o,record=o["suits"],revision=0,service="",recorded_at=None) for o in SUGGESTED]
        self.service = service

    # What somebody said

    def level(self, key):
        """(answer, whether somebody gave it, the CI that decided if it is another one). Without an answer nobody promised anything. A guess would look like a promise."""
        value, by = self.b.level(key)
        return value, bool(value), "" if by == key else by

    def questions(self, silent):
        """What to ask, so that few answers decide for everything that nobody decided yet: services first, then data, and machines without a service in one question."""
        left, by, rows = {t["item"]:t["name"] for t in silent}, {}, []
        for key in left:
            for s in self.b.serves.get(key,()):
                if not self.b.own(s):
                    by.setdefault(s,set()).add(key)
        while by:
            s = min(by,key=lambda s:(-len(by[s]),self.b.name(s).casefold(),s))
            mine = by.pop(s)
            rows.append(dict(items=[dict(item=s,name=self.b.name(s))],name=self.b.name(s),covers=sorted((left.pop(k) for k in mine),key=str.casefold)))
            by = {k:v-mine for k,v in by.items() if v-mine}
        rest = [dict(item=k,name=n) for k,n in sorted(left.items(),key=lambda x:x[1].casefold())]
        alone = [x for x in rest if "Compute" in self.b.kinds(x["item"])]
        single = [x for x in rest if x not in alone or len(alone) == 1]
        return rows+[dict(items=[x],name=x["name"],covers=[]) for x in single]+([dict(items=alone,name=f"{len(alone)} machines without a service",covers=[])] if len(alone) > 1 else [])

    def offering(self, key):
        # A service is not copied. Its answer counts for what lies behind it.
        if "Service" in self.b.kinds(key):
            return None
        chosen = self.choices.get(key,{}).get("offering")
        if found := next((o for o in self.offers if chosen and o["record"] == chosen),None):
            return found
        level = self.level(key)[0]
        return next((o for o in self.offers if level and o["suits"] == level),None) or (next((o for o in self.offers if o["place"]),None) or self.offers[0] if level == "never" else None)

    # Where something is, and what is lost together

    def site(self, key):
        """The place that can be lost as a whole: a house, and not its country and not only one room."""
        at = self.state["item"][key].get("place")
        line = list(parents(self.state["place"],at)) if at else []
        narrow = [p for p in line if (self.state["place"][p].get("category") or "").casefold() not in WIDE]
        return narrow[-1] if narrow else line[0] if line else None

    def same_place(self, a, b):
        """True, False, or None if nobody can say. Two providers outside are not known to be apart."""
        one, two = self.site(a), self.site(b)
        return None if not one or not two or one == two == OUTSIDE else one == two

    def roots(self, key):
        """The devices at the bottom: nothing recorded carries them."""
        return sorted((k for k in self.b.falls_with(key) if not self.b.up.get(k)),key=self.b.name)

    def apart(self, key, c):
        """Whether the copy survives when the device of the original breaks. None: nobody can say."""
        return not self.b.falls_with(key) & self.b.falls_with(c["store"]) if c["store"] else None

    def far(self, key, c):
        same = self.same_place(key,c["store"]) if c["store"] else None
        return None if same is None else not same

    def sure(self, c, hours):
        """A tool saw it, or a person looked not long ago."""
        return c["by"] == "tool" or bool(c.get("looked")) and self.now-noon(c["looked"]) <= (LATE(hours) if hours else LONG)

    # Promise and proof

    def came_back(self, key):
        """The last restore of it, or of what runs on it."""
        return next((t for t in self.b.tries if t["item"] in {key,*self.b.soft.get(key,())}),None)

    def damaged(self, c):
        return c["by"] == "tool" and bool(c.get("checked")) and not c["checked"]["worked"]

    def proved(self, key, c, copies):
        """Somebody or something looked into the copy: the tool that holds it, a person who opened it, or a restore of the only one."""
        if c["by"] == "person":
            return bool(c.get("looked"))
        if self.damaged(c):
            return False
        if c.get("checked") and self.now-datetime.fromisoformat(c["checked"]["copy"]) <= CHECKED:
            return True
        last = self.came_back(key)
        return bool(last and last["worked"] and len(copies) == 1 and (self.now.date()-last["tested_on"]).days <= backups.OLD_TEST)

    def steps(self, key, j):
        """How far the proof goes: a copy was seen, a copy was checked, something came back."""
        copies = j["copies"]
        seen = max((c for c in copies if c["at"]),key=lambda c:c["at"],default=None)
        looked = max((c for c in copies if c.get("looked")),key=lambda c:c["looked"],default=None)
        checks = [c for c in copies if c["by"] == "tool" and c.get("checked")]
        good = max((c for c in checks if c["checked"]["worked"]),key=lambda c:c["checked"]["copy"],default=None)
        bad = next((c for c in checks if self.damaged(c)),None)
        last = self.came_back(key)
        step = lambda id,title,done,says,at=None,bad=False:dict(id=id,title=title,done=done,says=says,at=at,bad=bad)
        return [step("seen","Copy seen",bool(seen or looked),f"On {seen['name']}" if seen else f"Somebody looked at the one on {looked['name']}" if looked else "Somebody wrote it down, and nobody looked yet" if copies else "No copy is known",seen["at"] if seen else noon(looked["looked"]) if looked else None),
                step("checked","Copy checked",False,f"The one on {bad['name']} is damaged",datetime.fromisoformat(bad["checked"]["copy"]),True) if bad else
                step("checked","Copy checked",True,f"The tool found no damage in the one on {good['name']}",datetime.fromisoformat(good["checked"]["copy"])) if good else
                step("checked","Copy checked",bool(looked),"Somebody opened it" if looked else "",noon(looked["looked"]) if looked else None),
                step("restored","Restored",bool(last and last["worked"]),"" if not last else (f"{self.b.name(last['item'])} " if last["item"] != key else "It ")+("came back" if last["worked"] else "did not come back"),noon(last["tested_on"].isoformat()) if last else None,bool(last and not last["worked"]))]

    def proof(self, kind, key, o, j):
        """The same as found(), and only a copy that was checked keeps a promise."""
        status, says, at, who, c = self.found(kind,key,o,j)
        if status == "kept" and not self.proved(key,c,j["copies"]):
            return "seen", says+". Nobody checked it", at, who
        return status, says, at, who

    def found(self, kind, key, o, j):
        """(status, what holds it, a moment that belongs to it, who says it, the copy)"""
        copies, who = j["copies"], lambda c:"A tool" if c["by"] == "tool" else "A person"
        if kind in ("device","place"):
            test = self.apart if kind == "device" else self.far
            fits, open_ = [c for c in copies if test(key,c)], [c for c in copies if test(key,c) is None]
            sound = [c for c in fits if not self.damaged(c)]
            # One that was checked speaks before one that was only seen.
            if good := next((c for c in sorted(sound,key=lambda c:not self.proved(key,c,copies)) if self.sure(c,o["hours"])),None):
                return "kept", f"On {good['name']}", good["at"] or noon(good["looked"]), who(good), good
            if fits and not sound:
                return "broken", f"The copy on {fits[0]['name']} is damaged", fits[0]["at"], "A tool", fits[0]
            if fits:
                c = sound[0]
                return "unknown", f"On {c['name']}. Somebody wrote it down, and "+("nobody looked since" if c.get("looked") else "nobody looked yet"), noon(c["looked"]) if c.get("looked") else None, who(c), c
            if open_:
                c = open_[0]
                return "unknown", f"There is a copy on {c['name']}, but "+("which device that is, is not recorded" if not c["store"] else f"where {self.b.name(key) if not self.site(key) else c['name']} stands, is not recorded"), None, who(c), c
            return "broken", "No copy is known" if not copies else "Every copy falls together with the original" if kind == "device" else "Every copy is in the same place", None, "", None
        if kind == "hours":
            limit = LATE(o["hours"])
            if j["good"]:
                fresh, old = self.now-j["good"] <= limit, j["asked"] and j["asked"]-j["good"] > limit
                newest = max((c for c in copies if c["at"]),key=lambda c:c["at"],default=None)
                if fresh and newest and self.damaged(newest):
                    return "broken", f"The copy on {newest['name']} is damaged", j["good"], "A tool", newest
                return "kept" if fresh and newest else "broken" if old else "unknown", "The newest copy" if fresh or old else "The tool did not answer lately. The newest copy it named", j["good"], "A tool", newest
            opened = max((c for c in copies if c.get("looked")),key=lambda c:c["looked"],default=None)
            if opened:
                return "kept" if self.now-noon(opened["looked"]) <= limit else "unknown", "Somebody looked, and the copy was there", noon(opened["looked"]), "A person", opened
            if j["status"] == "waiting":
                return "waiting", "The first copy comes with the next run", None, "A tool", None
            return ("unknown","Nobody looked, and no tool shows it",None,"",None) if copies else ("broken","No copy is known",None,"",None)
        # How long old versions stay.
        first = min((c for c in copies if c.get("first")),key=lambda c:c["first"],default=None)
        if first:
            return "kept" if self.now-first["first"] >= timedelta(days=o["days"]) else "waiting", "The oldest copy", first["first"], "A tool", first
        said = {c.get("versions") for c in copies if c["by"] == "person"}
        if "yes" in said:
            return "unknown", "Somebody wrote down that old versions stay. For how long, nobody can say", None, "A person", None
        return ("broken","The copy follows the original and keeps no old versions",None,"A person",None) if said == {"no"} else ("unknown","Nobody knows whether old versions stay",None,"",None) if copies else ("broken","No copy is known",None,"",None)

    def verdict(self, key, j):
        """The two sentences that stand first: what a copy survives, the device and the place. (kind, text, why)"""
        copies, own = j["copies"], "this machine breaks" if "Compute" in self.b.kinds(key) else "its device breaks"
        names = lambda cs:", ".join(dict.fromkeys(c["name"] for c in cs))
        said, away = [], {}
        for kind,test in (("device",self.apart),("place",self.far)):
            fits = [c for c in copies if test(key,c)]
            sure = [c for c in fits if self.sure(c,None if c["by"] == "tool" else c["hours"]) and not self.damaged(c)]
            away[kind] = "good" if any(self.proved(key,c,copies) for c in sure) else "seen" if sure else "maybe" if fits and any(not self.damaged(c) for c in fits) or not fits and any(test(key,c) is None for c in copies) else "bad"
        spoilt = [c for c in copies if self.damaged(c)]
        common = self.b.falls_with(key) & set.intersection(*(self.b.falls_with(c["store"]) for c in copies)) if copies and all(c["store"] for c in copies) else ()
        why = dict(good="",seen="A tool sees the copy, but nobody checked whether it can be read.",maybe="Somebody wrote a copy down, and nobody looked lately." if all(self.apart(key,c) is not None for c in copies) else "On which device the copy lies is not recorded.",
                   bad="No copy is known." if not copies else f"The copy on {names(spoilt)} is damaged." if len(spoilt) == len(copies) else f"The original and every copy stand on {some(self.b.name(k) for k in common)}." if common else "No good copy lies on another device.")[away["device"]]
        said.append(dict(kind=away["device"],text=dict(good=f"Safe if {own}",seen=f"Should be safe if {own}",maybe=f"Nobody can say what is left if {own}",bad=f"Lost if {own}")[away["device"]],why=why))
        if copies:
            unknown = "Where "+(self.b.name(key) if not self.site(key) else "the copy")+" stands is not recorded."
            said.append(dict(kind=away["place"],text=dict(good="Safe from fire and theft, too",seen="Should survive fire and theft, too",maybe="Nobody can say whether it survives fire or theft",bad="Not safe from fire or theft")[away["place"]],
                             why=dict(good="",seen="",maybe=unknown if any(self.far(key,c) is None for c in copies) else "Nobody looked lately at the copy in another place.",bad="Every copy is in the same place.")[away["place"]]))
        return said

    def promises(self, key, o, j):
        accepted, rows = self.choices.get(key,{}).get("accepted",{}), []
        for kind in KINDS[:4]:
            if not o[kind]:
                continue
            status, says, at, who = self.proof(kind,key,o,j)
            hurt = status == "broken" and "damaged" in says
            if status == "broken" and kind in accepted:
                status, says, who = "accepted", "Accepted: "+accepted[kind], "A person"
            rows.append(dict(kind=kind,promise=promise(kind,o[kind]),status=status,says=says,at=at,who=who,damaged=hurt))
        return rows

    def restored(self, o, keys):
        """When something of this offering came back. One restore speaks for all of them."""
        if not o["months"]:
            return None
        inside = set(keys)|{s for k in keys for s in self.b.soft.get(k,())}
        last = next((t for t in self.b.tries if t["item"] in inside),None)
        old = last and (self.now.date()-last["tested_on"]).days > o["months"]*31
        status = "kept" if last and last["worked"] and not old else "broken"
        says = "Nobody tried it yet" if not last else f"{self.b.name(last['item'])} "+("came back" if last["worked"] else "did not come back")
        return dict(kind="months",promise=promise("months",o["months"]),status=status,says=says,at=noon(last["tested_on"].isoformat()) if last else None,who="A person" if last else "")

    # What is left

    def cases(self, things):
        """What can go wrong here. The device and the place are those that take most with them."""
        count, sites = {}, {}
        for t in things:
            for r in {r for c in t["copies"] if c["store"] for r in self.roots(c["store"])}:
                count[r] = count.get(r,0)+1
            if site := self.site(t["item"]):
                sites[site] = sites.get(site,0)+1
        top = lambda d,name:max(sorted(d,key=name),key=d.get,default=None)
        rows = [dict(id="file",title="A file is deleted",when="a file is deleted"),dict(id="own",title="Its device breaks",when="the device of something breaks")]
        if device := top(count,self.b.name):
            rows.append(dict(id="shared",title=f"{self.b.name(device)} breaks",when=f"{self.b.name(device)} breaks",item=device))
        if place := top({k:n for k,n in sites.items() if k != OUTSIDE},lambda k:self.state["place"][k]["name"]):
            name = self.state["place"][place]["name"]
            rows.append(dict(id="place",title=f"{name} is lost",when=f"{name} is lost",item=place))
        return rows

    def gone(self, key, case, of):
        """Whether something at this CI is lost in this case. None: nobody can say."""
        if case["id"] == "own":
            return bool(self.b.falls_with(key) & self.b.falls_with(of))
        if case["id"] == "shared":
            return case["item"] in self.b.falls_with(key)
        if case["id"] == "place":
            site = self.site(key)
            return site == case["item"] if site else None
        return False

    def fate(self, t, case):
        """back: a tool or a person saw the copy. maybe: nobody can say. lost: against the promise. fair: nobody promised it. calm: it lives on. bare: it lives on without any copy."""
        key, o, left = t["item"], t["offer"], []
        for c in t["copies"]:
            dead = self.gone(c["store"],case,key) if c["store"] else None if case["id"] in ("place","shared","own") else False
            if case["id"] == "file" and c["by"] == "person":
                dead = {"yes":False,"no":True}.get(c.get("versions"))
            if not dead:
                left.append((dead is None or not self.sure(c,None if c["by"] == "tool" or not o else o["hours"]) or self.damaged(c),c["at"] or c.get("looked") and noon(c["looked"]),c))
        best = min(left,key=lambda x:(x[0],-(x[1].timestamp() if x[1] else 0)),default=None)
        hit = True if case["id"] == "file" else self.gone(key,case,key)
        if hit is False:
            return dict(kind="calm" if best else "bare",source=best[2]["name"] if best else "",at=None)
        if best:
            return dict(kind="maybe" if best[0] or hit is None else "back",source=best[2]["name"],at=best[1],looked=best[2]["by"] == "person")
        need = "place" if case["id"] == "place" else "device"
        promised = o and (o[need] or case["id"] == "file" and (o["place"] or bool(o["hours"])))
        return dict(kind="lost" if promised and need not in self.choices.get(key,{}).get("accepted",{}) else "fair",source="",at=None)

    # Everything together

    def things(self, lines=None):
        """What an offering protects, what goes without, each with promise and proof. A pool stands for itself only while nobody recorded what lies on it."""
        covered, rest = [], []
        holds = {e["target"] for e in self.state["relation"].values() if e["active"] and e["name"] == "stored-on" and self.b.usable(e["subject"])}
        for key,j in (self.b.lines() if lines is None else lines).items():
            if "Storage pool" in self.b.kinds(key) and key in holds:
                continue
            level, said, by = self.level(key)
            o = self.offering(key)
            t = dict(item=key,name=self.b.name(key),level=level,said=said,because=by and self.b.name(by),offer=o,judge=j,copies=j["copies"])
            if not o:
                rest.append(t)
                continue
            if self.service and o["service"] != self.service:
                continue
            t["promises"] = self.promises(key,o,j)
            t["status"] = next((s for s in ("broken","unknown","seen") if any(p["status"] == s for p in t["promises"])),"kept")
            covered.append(t)
        return covered, rest

    def undecided(self, rest):
        """What has a copy or should have one, and nobody said what is promised. What only carries other things has lines for them."""
        return [dict(t,promises=[],status="open") for t in rest if not t["said"] and (t["copies"] or self.b.needs(t["item"])[0] == "yes" and t["item"] not in self.b.bearers)]

    def stop(self, key, c, o):
        """One station of the line: how sure the copy is, and what stands below it."""
        return dict(name=c["name"],item=c["store"],how="tool" if c["by"] == "tool" else "looked" if self.sure(c,o and o["hours"]) else "told",at=c["at"] or c.get("looked") and noon(c["looked"]),again=c["again"],
                    together=self.apart(key,c) is False,open=self.far(key,c) is None,record=c.get("record",""),revision=c.get("revision",0),looked=c.get("looked",""))

    def way(self, t):
        """Where it lives, the best copy in the same place, and the best one somewhere else."""
        key, o = t["item"], t["offer"]
        rank = lambda c:(self.apart(key,c) is False,not self.sure(c,o and o["hours"]),-(c["at"].timestamp() if c["at"] else 0))
        near, far = [c for c in t["copies"] if not self.far(key,c)], [c for c in t["copies"] if self.far(key,c)]
        near, far = min(near,key=rank,default=None), min(far,key=rank,default=None)
        on = [k for k in sorted(self.b.up.get(key,()),key=self.b.name)]
        return dict(home=", ".join(dict.fromkeys([self.b.name(k) for k in (*on,*self.roots(key)) if k != key])) or "On itself",near=near and self.stop(key,near,o),far=far and self.stop(key,far,o),
                    near_missing=bool(o and not near and not far and o["device"]),far_missing=bool(o and not far and o["place"]))

    def groups(self, things, cases):
        """What has the same offering, the same way and the same end is one line. Otherwise thirty machines are thirty lines."""
        found = {}
        for t in things:
            t["fates"], t["way"] = {c["id"]:self.fate(t,c) for c in cases}, self.way(t)
            look = lambda s:s and (s["item"] or s["name"],s["how"],s["together"])
            data = "Data set" in self.b.kinds(t["item"])
            mark = (t["offer"] and t["offer"]["record"],t["item"] if data else "",tuple(self.roots(t["item"])) if self.b.up.get(t["item"]) else "itself",look(t["way"]["near"]),look(t["way"]["far"]),tuple(f["kind"] for f in t["fates"].values()),tuple((p["kind"],p["status"]) for p in t["promises"]))
            found.setdefault(mark,[]).append(t)
        rows = []
        for all_ in found.values():
            # The one with the oldest copy speaks for the others.
            t = min(all_,key=lambda t:(t["judge"]["good"] or self.now,t["name"].casefold()))
            rows.append(dict(name=t["name"] if len(all_) == 1 else f"{len(all_)} machines" if all("Compute" in self.b.kinds(x["item"]) for x in all_) else f"{len(all_)} others",oldest=t["name"] if len(all_) > 1 else "",
                             items=[dict(item=x["item"],name=x["name"],level=x["level"],said=x["said"],because=x["because"],says=[s for l,s in x["judge"]["said"] if l == "gap"]) for x in sorted(all_,key=lambda x:x["name"].casefold())],
                             offering=t["offer"] and t["offer"]["record"],level=t["level"],status=t["status"],way=dict(t["way"],home=t["way"]["home"] if len(all_) == 1 else ", ".join(self.b.name(k) for k in self.roots(t["item"])) if self.b.up.get(t["item"]) else "Each on itself"),promises=t["promises"],fates=t["fates"]))
        return sorted(rows,key=lambda r:(ORDER.index(r["status"]),r["level"] != "never",-len(r["items"]),r["name"].casefold()))

    def headline(self, rows, case):
        of = lambda kind:[i["name"] for r in rows if r["fates"][case["id"]]["kind"] == kind for i in r["items"]]
        lost, fair, maybe, bare, back = (of(k) for k in ("lost","fair","maybe","bare","back"))
        # Without an answer nobody accepted anything.
        silent = any(not i["said"] for r in rows if r["fates"][case["id"]]["kind"] == "fair" for i in r["items"])
        both = lambda names:names[0]+" and "+names[1] if len(names) == 2 else some(names)
        be = lambda names,one,many:both(sorted(names,key=str.casefold))+(one if len(names) == 1 else many)
        if lost:
            text = be(lost," is lost, against the promise"," are lost, against the promise")+(f". {len(back)} should come back" if back else "")
        elif maybe:
            text = "nobody can say whether "+be(maybe," comes back"," come back")+(f". {len(back)} should come back" if back else "")
        elif fair:
            text = be(fair," is lost"," are lost")+", and nobody said yet whether that is all right" if silent else "only what may be lost is lost"
        elif bare:
            text = "nothing is lost, but "+be(bare," has no copy left"," have no copy left")
        else:
            text = "everything should come back" if back else "nothing is lost"
        return f"If {case['when']}, {text}."

    def tasks(self):
        """(key, version, title, ask, since, the service). One for each broken promise of an offering, however many things it is about."""
        if not self.suggested:
            yield from self.broken()

    def broken(self):
        """The same before a service keeps copies: what would become a task."""
        things, _ = self.things()
        for o in self.offers:
            mine = [t for t in things if t["offer"] is o]
            for kind in ("device","place"):
                # Whatever the backup tasks say already is not said twice.
                bad = [t for t in mine if (kind == "place" or t["judge"]["status"] not in ("failed","late","left out")) and any(p["kind"] == kind and p["status"] == "broken" and not p["damaged"] for p in t["promises"])]
                if bad and not (kind == "device" and o["place"]):
                    n = f"{some(t['name'] for t in bad)} {'has' if len(bad) == 1 else 'have'} none."
                    yield (f"copied:promise:{o['record']}:{kind}",backups.mark(sorted(t["item"] for t in bad)),"A backup promise is not kept",f"“{o['name']}” promises {promise(kind,True)[0].lower()+promise(kind,True)[1:]}. {n} Make one, or accept it.",o["recorded_at"],o["service"])
            tried = self.restored(o,[t["item"] for t in mine]) if mine else None
            if tried and tried["status"] == "broken":
                yield (f"copied:promise:{o['record']}:months",str(tried["at"] or o.get("first")),"Try to bring something back",f"“{o['name']}” promises {tried['promise'][0].lower()+tried['promise'][1:]}. {tried['says']}.",tried["at"] or o.get("first"),o["service"])


def waiting(db, tenant, state):
    """The troubles of the copies, then the promises of the offerings that are not kept."""
    copies = backups.Backups(db,tenant,state)
    for key,version,title,ask,since,item in (*copies.tasks(),*Kept(db,tenant,copies).tasks()):
        # It shows no CI and counts no services. The reason is only shown if nobody said where the backups are.
        yield dict(key=key,version=version,title=title,ask=ask,since=clock.day_of(since),who=("facts",item),why="Nobody said which CI holds the backups",
                   weight=0,overdue=True,page="Backups")


def moment(at):
    """The page writes it in the time of the reader."""
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def running(db, tenant, state, ref=""):
    """How each service is that keeps copies: from the last runs and the newest copies that the tools named. (state, says, why, since, tool)

    Only the service itself fails when no backup works. What it protects goes on, so nothing is concluded for that."""
    on = [o["service"] for o in read(db,tenant)[0].values() if o["active"]]
    if not on or ref and ref not in on:
        return {}
    b, found = backups.Backups(db,tenant,state), {}
    lines = b.lines()
    for service in Kept(db,tenant,b).services:
        k = Kept(db,tenant,b,service)
        first = k.services[0] == service
        covered, rest = k.things(lines)
        known = [t for t in (*covered,*(k.undecided(rest) if first else ())) if t["judge"]["real"] or b.ran.get(t["item"])]
        bad = [t for t in known if t["judge"]["status"] in ("failed","late")]
        # A run belongs to no service. The first one answers for it.
        down = b.down if first else []
        asked = max((t["judge"]["asked"] for t in known if t["judge"]["asked"]),default=None)
        newest = max((t["judge"]["good"] for t in known if t["judge"]["good"]),default=None)
        if not known and not down:
            continue
        tool = ", ".join(sorted({d["title"] for d in down}|{t["judge"]["real"]["server"] for t in known if t["judge"]["real"]}))
        row = lambda state,says,why,since=None:dict(state=state,says=says,why=why,since=since,tool=tool,parts=[],sure="seen",messages=[])
        count = f"{len(bad)} of {len(known)}"
        if down and len(down) == b.nodes or known and len(bad) == len(known):
            found[service] = row("problem","Does not work",b.trouble(down[0]) if down else "No backup is as new as it should be, or the last one failed.",down[0]["since"] if down else None)
        elif asked and datetime.now(timezone.utc)-asked > QUIET:
            found[service] = row("unknown","Not known",f"The tool did not answer since {moment(asked)}, so nobody knows about new copies.")
        elif down or bad:
            found[service] = row("warning","Needs a look",b.trouble(down[0]) if down else f"The last backup of {count} failed or is too old: {some(t['name'] for t in bad)}.")
        else:
            found[service] = row("working","Works",f"The last backups were made. The newest is from {moment(newest)}." if newest else "The last backups were made.")
    return found


def without(db, tenant, state, ref):
    """What it means if a service stops that keeps copies. Empty for everything else."""
    if ref not in {o["service"] for o in read(db,tenant)[0].values() if o["active"]}:
        return ""
    k = Kept(db,tenant,backups.Backups(db,tenant,state),ref)
    covered, rest = k.things()
    n = len(covered)+(len(k.undecided(rest)) if k.services[:1] == [ref] else 0)
    return "If it stops, nothing else stops working. "+(f"{n} {'CI gets' if n == 1 else 'CIs get'} no new copies." if n else "Nothing is protected by it yet.")


def promise(kind, value):
    """The promise in words."""
    if kind == "device":
        return "A copy on another device"
    if kind == "place":
        return "A copy in another place"
    if kind == "hours":
        return f"The newest copy is at most {span(value)} old"
    if kind == "days":
        return f"Old versions stay for {span(value*24)}"
    return "A restore is tried "+("every year" if value == 12 else "every month" if value == 1 else f"every {value} months")


def words(o):
    return [promise(k,o[k]) for k in KINDS if o[k]]


def for_agent(db, tenant, state, key):
    """The backup of one CI with the offering, for an assistant."""
    said, b = backups.for_agent(db,tenant,state,key), backups.Backups(db,tenant,state)
    k = Kept(db,tenant,b)
    o, (level,given,by) = k.offering(key), k.level(key)
    return dict(said,if_gone_for_good=ANSWERS.get(level),answered_by_a_person=given,answer_comes_from=by and dict(id=by,name=b.name(by)) or None,how_far_the_proof_goes=[dict(step=x["title"],done=x["done"],says=x["says"],at=x["at"]) for x in k.steps(key,b.judge(key))],protected_by=o and not k.suggested and dict(service=dict(id=o["service"],name=b.name(o["service"])),offering=o["name"]) or None,
                promises=[dict(promise=p["promise"],status=p["status"],proof=p["says"],at=p["at"],who_says_it=p["who"] or None) for p in k.promises(key,o,b.judge(key))] if o else [],
                about_promises="Without an answer to what happens if it is gone for good, nobody promised anything. seen: a tool sees the copy, and nobody checked whether it can be read.")


def register_offerings(app, identity, connect):

    def look(db, user, service=""):
        state = snapshot(db,user.tenant)
        resolve(state)
        return Kept(db,user.tenant,backups.Backups(db,user.tenant,state),service)

    def allowed(user):
        if not full(user):
            refuse(403,"Administrator required")

    def alone(db, user):
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('backup'))",(user.tenant,))

    def service_of(state, key):
        if key not in state["item"] or retired(state,key) or "Service" not in parents(state["class"],state["item"][key]["category"]) or state["item"][key].get("service"):
            refuse(422,"Choose a service that is in use.")

    @app.get("/offerings.js")
    def script(user=Depends(identity)):
        return FileResponse("offerings.js",media_type="text/javascript")

    @app.get("/backups/keeps")
    def keeps(user=Depends(identity)):
        """Which services keep copies. The page of a service and the earlier address of the page Backups ask it."""
        with connect() as db:
            state = snapshot(db,user.tenant)
            on = dict.fromkeys(o["service"] for o in sorted(read(db,user.tenant)[0].values(),key=lambda o:o["first"]) if o["active"])
            return dict(manager=full(user),services=[dict(item=k,name=state["item"][k]["name"]) for k in on if k in state["item"] and not retired(state,k)])

    @app.get("/backups/left")
    def left(service:str="",user=Depends(identity)):
        with connect() as db:
            k = look(db,user,service)
            b, boss = k.b, full(user)
            things, rest = k.things()
            main = not service or not k.services or k.services[0] == service
            # Nobody decided about these yet. They stand in the picture without a promise.
            silent = k.undecided(rest)
            shown = [*things,*(silent if main else ())]
            cases = k.cases(shown)
            rows = k.groups(shown,cases)
            offers = [o for o in k.offers if not service or o["service"] == service]
            mine = lambda o:[t for t in things if t["offer"] is o]
            pools = {i:dict(item=i,name=b.name(i),may_fail=v if type(v := b.state["item"][i].get("resolved",{}).get("disks_may_fail",{}).get("value")) is int else None,seen=b.state["item"][i]["fields"].get("monitored_as",""),on=next(iter(k.roots(i)),i),on_name=b.name(next(iter(k.roots(i)),i)))
                     for i in b.state["item"] if b.usable(i) and "Storage pool" in b.kinds(i)}
            return dict(manager=boss,can_look=role(user) in ("administrator","editor","reviewer"),suggested=k.suggested,answers=ANSWERS,main=main,
                        counts=dict(all=len(shown),promised=len(things),kept=sum(t["status"] == "kept" for t in things),seen=sum(t["status"] == "seen" for t in things),copies=sum(bool(t["copies"]) for t in shown),tasks=len(list(k.broken())) if k.suggested else 0),
                        cases=[dict(id=c["id"],title=c["title"],headline=k.headline(rows,c)) for c in cases] if rows else [],lines=rows,
                        offers=[{f:o[f] for f in ("record","revision","service","name","suits",*KINDS)} | dict(words=words(o),count=len(mine(o)),kept=sum(t["status"] == "kept" for t in mine(o)),seen=sum(t["status"] == "seen" for t in mine(o)),restored=k.restored(o,[t["item"] for t in mine(o)]) if mine(o) else None) for o in offers],
                        open=k.questions(silent),
                        spare=[dict(item=t["item"],name=t["name"],says=next((s for l,s in t["judge"]["said"]),"Nothing here needs a copy")) for t in sorted(rest,key=lambda t:t["name"].casefold()) if t["said"]],
                        pools=sorted(pools.values(),key=lambda p:(p["on_name"].casefold(),p["name"].casefold())))

    @app.get("/backups/promises/{ref}")
    def one(ref:str,user=Depends(identity)):
        """The card of one CI: its answer, its offering, promise and proof."""
        with connect() as db:
            k = look(db,user)
            if ref not in k.state["item"]:
                refuse(404,"Unknown CI")
            level, said, by = k.level(ref)
            o, j = k.offering(ref), k.b.judge(ref)
            first = k.verdict(ref,j)
            # Nothing is missing where somebody decided that it goes without.
            if level == "again":
                first = [dict(v,kind="") for v in first] if j["copies"] else [dict(kind="",text="Goes without a copy, on purpose",why="")]
            # What the two sentences say already is not said twice.
            twice = lambda text:text == backups.SAME_PLACE or text.startswith(backups.ONE_FAILURE) or "damaged copy" in text or not j["copies"] and text == backups.NONE_KNOWN or level == "again" and text.startswith(backups.ON_PURPOSE)
            behind, heard = k.b.behind.get(ref,()), k.b.heard(ref) if "Service" not in k.b.kinds(ref) else ("","")
            around = k.b.inside(ref) if "Software" in k.b.kinds(ref) else None
            return dict(manager=full(user),answers=ANSWERS,answer=k.b.own(ref),level=level,answered=said,because=by and k.b.name(by),ask=k.b.holds(ref) or bool(k.b.copies(ref)) or bool(behind),inside=around and dict(item=around,name=k.b.name(around)),suggested=k.suggested,
                        offering=o and dict(record=o["record"],name=o["name"],service=o["service"],service_name=k.b.name(o["service"]) if o["service"] else ""),chosen=bool(k.choices.get(ref,{}).get("offering")),
                        offers=[] if k.suggested else [dict(record=x["record"],name=x["name"],service_name=k.b.name(x["service"])) for x in k.offers],promises=k.promises(ref,o,j) if o else [],
                        behind=[dict(item=x,name=k.b.name(x),own=k.b.own(x)) for x in sorted(behind,key=lambda x:k.b.name(x).casefold())],
                        heard=dict(answer=heard[0],item=heard[1],name=k.b.name(heard[1]),more=list(ANSWERS).index(heard[0]) > list(ANSWERS).index(level)) if heard[0] and k.b.own(ref) else None,
                        verdict=first,steps=k.steps(ref,j) if j["copies"] or j["tried"] else [],notes=[dict(level=l,text=t) for l,t in j["said"] if not twice(t)])

    @app.post("/backups/keeps")
    def switch(c:Keeps,user=Depends(identity)):
        """On: the service gets the two suggested offerings. Off: its offerings are put away, and nothing is forgotten."""
        allowed(user)
        with connect() as db:
            alone(db,user)
            state = snapshot(db,user.tenant)
            service_of(state,c.service)
            mine = [o for o in read(db,user.tenant)[0].values() if o["service"] == c.service]
            if c.on and not any(o["active"] for o in mine):
                # What was put away comes back as it was.
                last = max((o["recorded_at"] for o in mine),default=None)
                back = [o for o in mine if o["recorded_at"] == last]
                for o in back or SUGGESTED:
                    keep(db,user,o.get("record") or uuid4(),o.get("revision",0)+1,dict({f:o[f] for f in ("name","suits",*KINDS)},kind="offering",service=c.service,active=True),"This service keeps copies")
            elif not c.on:
                for o in mine:
                    if o["active"]:
                        keep(db,user,o["record"],o["revision"]+1,dict({f:o[f] for f in ("name","suits",*KINDS)},kind="offering",service=c.service,active=False),"This service keeps no copies any more")
        return {"message":"Saved."}

    @app.post("/backups/offering")
    def offering(c:Offering,user=Depends(identity)):
        allowed(user)
        with connect() as db:
            alone(db,user)
            state, offers = snapshot(db,user.tenant), read(db,user.tenant)[0]
            service_of(state,c.service)
            old = offers.get(str(c.record)) if c.record else None
            if bool(c.record) != bool(old) or c.revision != (old["revision"] if old else 0) or old and old["service"] != c.service:
                refuse(409,"This offering changed. Reload before saving.")
            body = c.model_dump(exclude={"record","revision"})
            if c.active and not any(body[k] for k in KINDS):
                refuse(422,"An offering promises at least one thing.")
            if any(o["active"] and o["service"] == c.service and o["record"] != str(c.record) and o["name"].casefold() == c.name.casefold() for o in offers.values()):
                refuse(409,"This service has an offering with this name already.")
            if not c.active and sum(o["active"] and o["service"] == c.service for o in offers.values()) < 2:
                refuse(422,"This is the last offering. Say instead that the service keeps no copies.")
            key = c.record or uuid4()
            keep(db,user,key,c.revision+1,dict(body,kind="offering"),"Changed by a person")
        return {"record":key}

    @app.post("/backups/answer")
    def answer(c:Answer,user=Depends(identity)):
        """What if it is gone for good? The answer is part of the care of the CI, where its plan reads it too."""
        allowed(user)
        with connect() as db:
            for item in dict.fromkeys(c.items):
                state = snapshot(db,user.tenant)
                if item not in state["item"] or retired(state,item):
                    refuse(422,"Choose a CI that is in use.")
                now = state["item"][item].get("care",{})
                own = {k:v for k,v in now.get("exceptions",{}).items() if k != "backup"}
                if c.answer in ("again","work"):
                    own["backup"] = dict(value="no" if c.answer == "again" else "yes",reason=c.reason or ANSWERS[c.answer])
                change(db,user,state,Change(revision=state["revision"],kind="item",action="care",ref=item,reason=c.reason or ANSWERS.get(c.answer,"The answer was taken back"),care=dict(use=now.get("use",""),unique=c.answer == "never",exceptions=own)),None)
        return {"message":"Saved."}

    def choose_(db, user, item, make):
        now = read(db,user.tenant)[1].get(item,dict(revision=0,offering="",accepted={}))
        body = make(dict(kind="choice",item=item,offering=now["offering"],accepted=dict(now["accepted"])))
        keep(db,user,uuid5(CHOICE,item),now["revision"]+1,body,"Decided by a person")

    @app.post("/backups/choose")
    def choose(c:Choose,user=Depends(identity)):
        allowed(user)
        with connect() as db:
            alone(db,user)
            state, offers = snapshot(db,user.tenant), read(db,user.tenant)[0]
            if c.item not in state["item"] or c.offering and not offers.get(str(c.offering),{}).get("active"):
                refuse(422,"Choose an offering that is in use.")
            choose_(db,user,c.item,lambda b:dict(b,offering=str(c.offering or "")))
        return {"message":"Saved."}

    @app.post("/backups/accept")
    def accept(c:Accept,user=Depends(identity)):
        """A person says that a promise is not kept here, and why that is all right."""
        allowed(user)
        with connect() as db:
            alone(db,user)
            state = snapshot(db,user.tenant)
            if any(i not in state["item"] for i in c.items):
                refuse(422,"Choose CIs that are recorded here.")
            for item in dict.fromkeys(c.items):
                choose_(db,user,item,lambda b:dict(b,accepted={**{k:v for k,v in b["accepted"].items() if k != c.promise},**({c.promise:c.reason} if c.reason else {})}))
        return {"message":"Saved."}

    @app.post("/backups/looked")
    def looked(c:Looked,user=Depends(identity)):
        """Somebody looked at a copy that no tool shows, and it was there."""
        if role(user) not in ("administrator","editor","reviewer"):
            refuse(403,"Reviewer role required")
        with connect() as db:
            alone(db,user)
            old, today = backups.noted(db,user.tenant).get(str(c.record)), db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            if not old or old["revision"] != c.revision:
                refuse(409,"This copy changed. Reload before saving.")
            if not today-timedelta(days=366) <= c.looked_on <= today:
                refuse(422,"Choose the day on which you looked. It cannot be in the future.")
            keep(db,user,c.record,c.revision+1,dict({k:v for k,v in old.items() if k not in ("record","revision","recorded_at")},looked=c.looked_on.isoformat()),"Somebody looked at it")
        return {"message":"Saved."}

    @app.post("/backups/pool")
    def pool(c:Pool,user=Depends(identity)):
        """A pool of a device becomes a CI and a part of that device, in one step."""
        allowed(user)
        with connect() as db:
            state = snapshot(db,user.tenant)
            if c.device not in state["item"] or retired(state,c.device) or "Compute" not in parents(state["class"],state["item"][c.device]["category"]):
                refuse(422,"Choose a device that is in use.")
            on = state["item"][c.device]["name"]
            twins = [e["subject"] for e in state["relation"].values() if e["active"] and e["name"] == "part-of" and e["target"] == c.device]
            if any(state["item"][t]["name"].casefold() == c.name.casefold() or c.monitored_as and state["item"][t]["fields"].get("monitored_as") == c.monitored_as for t in twins if t in state["item"]):
                refuse(409,"This pool is recorded already.")
            fields = {k:v for k,v in dict(disks_may_fail=c.may_fail,monitored_as=c.monitored_as or None).items() if v is not None}
            made = change(db,user,state,Change(revision=state["revision"],kind="item",name=c.name,category="Storage pool",reason=f"Holds data in {on}",fields=fields),None)
            state = snapshot(db,user.tenant)
            change(db,user,state,Change(revision=state["revision"],kind="relation",subject=made["ref"],name="part of",target=c.device,reason="A pool belongs to its device"),None)
        return {"item":made["ref"]}
