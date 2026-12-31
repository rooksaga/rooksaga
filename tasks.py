"""What waits for a person. A view of open reviews, not a second store: a task is gone when its reason is gone.

Only what people did with a task is stored. A task alone gives no right (duties.py says what a responsibility allows). It says who gets it and why, and the
closest recorded responsibility wins. Without one, the rules in assign.py say who it is, or the administrators get it."""
from contextlib import contextmanager
from datetime import date, timedelta
from hashlib import sha256
import logging
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

import applications
import assign
import cards
import clock
import dots
import feedback
import findings
import incidents
import written
from reconcile import WRITTEN
import owned
import backups
import offerings
import editing
import extensions
import handover
import lessons
import libraries
import lookup
import nightly
import people
import proposals
import interview
import questions
import schedule
import subscribed
from rights import role
from care import STATES
from duties import Rights, finder_of, held
from impact import impact
from appstate import current
from rights import full, manager
from inventory import parents, resolve, retired, snapshot
from providers import LABELS

log = logging.getLogger("rooksaga.tasks")
UNOPENED = timedelta(days=14)
NOBODY = "Nobody is recorded for this"
MANY = {"owner":"owners","support":"support teams","steward":"stewards"}


def members(entries, party):
    """Active users behind a user or group."""
    row = entries.get(str(party))
    if not row or not row["active"]:
        return set()
    ids = [party] if row["kind"] == "user" else row["members"]
    return {str(i) for i in ids if entries[str(i)]["active"]}


def signed_in(db, tenant):
    return {str(r["person"]) for r in people.links(db,tenant).values() if r["state"] == "linked" and not r["chosen"]}


def fallback(db, tenant):
    """Who gets what no rule covers: the last line of the rules."""
    from articles import directory
    return assign.read(db,tenant,directory(db,tenant))["rest"]["party"]


def keep_fallback(db, tenant):
    """Called after a change to people. The last rule must never lose its last person."""
    from articles import directory
    group = fallback(db,tenant)
    if group and not members(directory(db,tenant),group) & signed_in(db,tenant):
        raise HTTPException(422,"The rule for everything else needs an active person who can sign in. "
                                "Add someone else first, or choose another group or person under Settings, Assignment rules.")


def recorded_owners(db, tenant):
    from duties import recorded
    return recorded(db,tenant,"owner")


class Finder:
    """Whose task is it. Returns the party and a sentence that says why."""
    def __init__(self, state, entries, scopes, owners, helpers=None, rules=None):
        self.state, self.entries, self.owners, self.helpers = state, entries, owners, helpers or {}
        self.rules = rules
        self.stewards = {}
        for s in scopes.values():
            key = UUID(str(s["id"])).hex if s["offering"] else s["service"]
            self.stewards[key] = str(s["effective"]) if s["effective"] else None
        self.cache = {}

    def name(self, party):
        return self.entries[party]["name"]

    def at(self, duty, key):
        """Who has this duty by a record on the item itself, if somebody active is behind it."""
        found = [self.stewards.get(key)] if duty == "steward" else (self.owners if duty == "owner" else self.helpers).get(key,())
        return {p for p in found if p and members(self.entries,p)}

    def here(self, key):
        """Recorded on the item itself: its owners, or else its knowledge steward."""
        return self.at("owner",key) or self.at("steward",key)

    def owners_of(self, key):
        """Who owns it: its own owner, or else the one of its service, or else those of the nearest services that need it. Never a steward."""
        own = lambda k:self.at("owner",k)
        found = own(key) or own(self.state["item"][key].get("service"))
        for a in [] if found else sorted(self.affected(key,later=True),key=lambda a:len(a["path"])):
            if found and len(a["path"]) > near:
                break
            if more := own(a["item"]):
                found, near = found | more, len(a["path"])
        return found

    def affected(self, key, later=False):
        """The services that stop with it. later: with those that will need it, which says who answers for something planned."""
        if (key,later) not in self.cache:
            self.cache[key,later] = [a for a in impact(self.state,key,later)["affected"]
                                     if "Service" in parents(self.state["class"],a["category"])]
        return self.cache[key,later]

    def duty(self, duty, key):
        """Who has this duty for the item, or stands in for it. A rule only says who helps, never who owns it or keeps its articles."""
        party, why = self.recorded(duty,key)
        return (party,why) if party or duty != "support" else self.ruled(key,why)

    def ruled(self, key, why):
        return self.rules.party(key,why) if self.rules else (None,why)

    def recorded(self, duty, key):
        """Without a steward the support team, without that the owner.
        What is recorded closer counts more, so the owner of a machine helps before the team of a service on it."""
        from duties import DUTIES, NEXT
        has = lambda k:next((d for d in NEXT[duty] if self.at(d,k)),None)
        return self.closest(key,lambda k:self.at(has(k),k) if has(k) else set(),lambda k:DUTIES[has(k)][1],MANY[duty])

    def facts(self, key):
        """Who can say whether a value is right: who helps with it, or else who looks after it."""
        party, why = self.chosen(key)
        return (party,why) if party else self.ruled(key,why)

    def chosen(self, key):
        """The same, but only somebody who was chosen, and no rule."""
        party, why = self.recorded("support",key)
        return (party,why) if party else self.closest(key,self.here,lambda k:"looks after",MANY["owner"])

    def item(self, key):
        party, why = self.closest(key,self.here,lambda k:"looks after",MANY["owner"])
        return (party,why) if party else self.ruled(key,why)

    def closest(self, key, here, does, many):
        items = self.state["item"]
        found, at = here(key), key
        if not found and items[key].get("service"):
            at = items[key]["service"]
            found = here(at)
        if len(found) > 1:
            return None, f"Several {many} are recorded for "+items[at]["name"]
        if found:
            party = found.pop()
            return party, f"{self.name(party)} {does(at)} "+items[at]["name"]+("" if at == key else ", which "+items[key]["name"]+" belongs to")
        near = {}
        for a in self.affected(key,later=True):
            service = a["item"]
            who, by = here(service), service
            if not who and items[service].get("service"):
                by = items[service]["service"]
                who = here(by)
            if who:
                near.setdefault(len(a["path"]),[]).append((items[service]["name"],who,does(by)))
        if near:
            closest = near[min(near)]
            who = set.union(*(w for _,w,_ in closest))
            names = ", ".join(sorted(n for n,_,_ in closest))
            if len(who) == 1:
                party = who.pop()
                return party, f"{self.name(party)} {closest[0][2]} {names}, which relies on "+items[key]["name"]
            return None, f"It supports services with different {many}: "+names
        return None, NOBODY

    def article(self, row, scopes, shelf=None):
        """shelf: the library it is in. Its steward gets what nobody else looks after."""
        party = str(scopes[str(row["scope"])]["effective"]) if row["scope"] else row["steward"]
        if party and members(self.entries,party):
            return party, self.name(party)+" keeps this article up to date"
        for link in row["links"]:
            if link["kind"] == "item" and link["ref"] in self.state["item"]:
                party, why = self.duty("steward",link["ref"])
                if party:
                    return party, "The article has no active steward. "+why
        if shelf and shelf["steward"] and members(self.entries,shelf["steward"]):
            return shelf["steward"], "The article has no active steward. "+self.name(shelf["steward"])+" keeps the library "+shelf["name"]
        return None, "The article has no active steward"


def found(db, tenant, user):
    """Every open task with the party that should get it, and the names of the parts that could not be read. Nothing here depends on who is looking."""
    from articles import COLUMNS, PUBLIC, directory, scopes as read_scopes
    from findings import sources
    from reconcile import collisions
    from shared_graph import project
    state = snapshot(db,tenant)
    resolve(state)
    entries, scopes = directory(db,tenant), read_scopes(db,tenant)
    finder = finder_of(db,tenant,state)
    shelves, homes = libraries.libraries(db,tenant), libraries.homes(db,tenant)
    shelf = lambda key:shelves[homes.get(str(key),libraries.FIRST)]
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    result, missing = [], []

    def task(key, version, kind, title, ask, since, party, why, weight=0, **more):
        result.append(dict(key=key,version=str(version),kind=kind,title=title,ask=ask,since=since,party=party,why=why,
                           weight=weight,overdue=False)|more)

    @contextmanager
    def part(name):
        """What breaks in one part is named instead, and nothing half of it stays. The rest of the list goes on."""
        so_far = len(result)
        try:
            with db.transaction():
                yield
        except Exception as exc:
            del result[so_far:]
            missing.append(name)
            # Only the type. A message can repeat private values.
            log.warning("The tasks of the part “%s” could not be read: %s",name,type(exc).__name__)

    published = db.execute(f"SELECT {COLUMNS} FROM ({PUBLIC}) a WHERE status='published'",(tenant,)).fetchall()
    for row in db.execute(f"""SELECT DISTINCT ON (article) {COLUMNS} FROM knowledge_revision
                              WHERE tenant=%s ORDER BY article,revision DESC""",(tenant,)).fetchall():
        party, why = finder.article(row,scopes,shelf(row["article"])) if row["status"] != "archived" else (None,"")
        items = [x["ref"] for x in row["links"] if x["kind"] == "item" and x["ref"] in state["item"]]
        more = dict(article=str(row["article"]),revision=row["revision"],
                    weight=max((len(finder.affected(i)) for i in items),default=0))
        key = "article:"+str(row["article"])
        if row["status"] == "draft":
            task(key,row["revision"],"approve",row["title"],"Read this draft, then publish or change it.",
                 clock.day_of(row["recorded_at"]),party,why,note=row["note"],**more)
        elif row["status"] == "published" and (row["overdue"] or row["expired"]):
            due = min(d for d in (row["review_on"],row["expires"]) if d)
            task(key,row["revision"],"review",row["title"],
                 "This article has expired. Change or archive it." if row["expired"] else "Is this article still correct?",
                 due,party,why,overdue=True,expired=row["expired"],cadence=row["cadence"],**more)

    for key,item in state["item"].items():
        life = item.get("life",{})
        if life.get("until") and date.fromisoformat(life["until"]) <= today:
            label = STATES[life["state"]]["label"]
            party, why = life["party"], "chosen to look again"
            if members(entries,party):
                why = finder.name(party)+" was "+why
            else:
                party, why = finder.item(key)
            task("state:"+key,item["revision"],"state",item["name"],
                 f"{label} until now: {life['reason']}. Keep it with a new date, bring it back, or go on to the next state?",
                 date.fromisoformat(life["until"]),party,why,len(finder.affected(key)),overdue=True,item=key)

    for w in state.get("windows",()):
        # Its end was not known. Now somebody looks whether it is done.
        if w["open"] and not w["off"] and clock.day_of(w["look"]) <= today:
            names = [state["item"][k]["name"] for k in w["items"] if k in state["item"]]
            task("outage:"+w["record"],w["revision"],"state",", ".join(names[:3])+(f" and {len(names)-3} more" if len(names) > 3 else ""),
                 f"In maintenance: {w['why']}. Is it done, or when do you look again?",clock.day_of(w["look"]),w["party"],"chosen to look again",overdue=True,page="Planned")

    with part("Connected tools"):
        still = cards.refused(db,tenant)
        for s in sources(db,user,state):
            feed = LABELS[s["provider"]]
            name = feed+(" · "+s["connection"] if s["connection"] else "")
            at = dict(provider=s["provider"],connection=s["connection"])
            quiet = schedule.silent(db,tenant,state,s["provider"],s["connection"],s["run"])
            if quiet:
                new = quiet["why"] == "new"
                title, ask = {"new":(" was not read yet","It is connected, and nothing of it is here yet. Reading changes nothing. You decide about each find afterwards."),
                              "once":(" is only read when somebody asks for it","What changed there since the last reading is not known here. Should Rooksaga look by itself from now on? Reading changes nothing."),
                              "stopped":(" is not read by itself any more","Its connection or a mapping changed, so the regular reading stopped. Read it once, and it goes on. Reading changes nothing.")}[quiet["why"]]
                task("source:"+s["provider"]+":"+s["connection"],quiet["mark"],"source",name+title,ask,
                     clock.day_of(quiet["since"]) if quiet["since"] else None,None,"Only an administrator starts a reading",administrators=True,
                     source=dict(at,name=name,new=new,minutes=quiet["minutes"]))
            made = cards.of_findings(state,current(db,tenant,s["provider"]),s["provider"],s["connection"],name,s["findings"],[m["ref"] for m in s["missing"]]) if s["findings"] else {}
            fresh, known, called = [], {}, {}
            for f in s["findings"]:
                card = made.get(f["ref"])
                if not card:
                    continue
                target = card.get("item")
                if not target:
                    if f["source"] in WRITTEN:
                        written.explain(db,tenant,card,feed)
                    fresh.append((f,card))
                    continue
                party, why = finder.facts(target)
                if card["what"] == "renamed":
                    called.setdefault(party,[]).append((f,card,why))
                    continue
                if f.get("action") == "refresh":
                    known.setdefault(party,[]).append((f,card,why))
                    continue
                task("finding:"+f["ref"],f["changed"].isoformat(),"finding",card["question"],name+" reports something different.",clock.day_of(f["changed"]),party,why,
                     len(finder.affected(target)),item=target,discovery=dict(at,ref=f["ref"]),cards=[card])
            for party,rows in called.items():
                n = len(rows)
                task("names:"+s["provider"]+":"+s["connection"]+":"+str(party or ""),sha256(repr([c["version"] for _,c,_ in rows]).encode()).hexdigest()[:32],"finding",
                     rows[0][1]["question"] if n == 1 else f"{n} things have a new name in {name}. Take the new names?",
                     "Each one stays the same CI. Only its name changes, and the old name still finds it.",
                     clock.day_of(min(f["changed"] for f,_,_ in rows)),party,rows[0][2],max(len(finder.affected(c["item"])) for _,c,_ in rows),
                     count=n,discovery=dict(at,ref=rows[0][0]["ref"]),cards=[c for _,c,_ in rows])
            # The same machine as before, only with new details. However many there are, that is one decision for one person.
            for party,rows in known.items():
                n = len(rows)
                only_more = all(v["before"] is None for _,c,_ in rows for v in c["values"])
                task("details:"+s["provider"]+":"+s["connection"]+":"+str(party or ""),findings.mark([f for f,_,_ in rows]),"finding",
                     rows[0][1]["question"] if n == 1 else f"Update {n} CIs with what {name} says now?",
                     name+(" says more than your inventory has." if only_more else " reports new values. The machines are the same as before."),
                     clock.day_of(min(f["changed"] for f,_,_ in rows)),party,rows[0][2],max(len(finder.affected(c["item"])) for _,c,_ in rows),
                     count=n,discovery=dict(at,ref=rows[0][0]["ref"]),cards=[c for _,c,_ in rows])
            if fresh:
                n = len(fresh)
                task("new:"+s["provider"]+":"+s["connection"],findings.mark([f for f,_ in fresh]),"finding",fresh[0][1]["question"] if n == 1 else f"{n} new things from {name}",
                     name+" reports it, and it is not decided yet." if n == 1 else "Say for each one whether you want it in your inventory. Nothing is saved before you accept.",
                     clock.day_of(min(f["first_seen"] for f,_ in fresh)),None,"New records belong to nobody yet",
                     count=n,discovery=dict(at,ref=fresh[0][0]["ref"]),cards=[c for _,c in fresh])
            # A card asks already whether this one only has a new name.
            moved = {c["target"] for _,c in fresh if c["what"] == "moved"}
            for m in s["missing"]:
                # Or a person said already that this one is still there.
                if m["item"] in moved or ("gone:"+m["ref"],m["last_seen"].isoformat()) in still:
                    continue
                card = cards.of_gone(db,tenant,state,m["item"],m["ref"],name,m["missed"],m["last_seen"],len(s["missing"])-1)
                party, why = finder.item(m["item"])
                task("missing:"+m["ref"],m["missed"],"missing",card["question"],
                     name+" no longer returns it.",clock.day_of(m["last_seen"]),party,why,
                     len(finder.affected(m["item"])),item=m["item"],cards=[card])

    with part("Assets and contracts"):
        for o in owned.waiting(db,tenant,today):
            task("owned:"+o["record"],o["revision"],"owned",o["name"],o["what"]+" · "+o["on"].isoformat()+". "+o["todo"],o["on"] if o["on"] <= today else today,
                 o["party"],finder.name(o["party"])+" is responsible for it" if members(entries,o["party"]) else "Nobody is recorded as responsible",
                 len(o["services"]),overdue=o["on"] < today,page="Assets" if o["type"] == "asset" else "Contracts",record=o["record"],goes_on=o["goes_on"],revision=o["revision"])

    with part("Feedback"):
        accounts = people.links(db,tenant)
        for f in feedback.waiting(db,tenant):
            now = feedback.current(db,tenant,state,f["target_kind"],f["target"])
            if not now:
                continue
            kind, more = f["target_kind"], dict(note=f["text"][:300],page="Feedback")
            if f["stage"] == "needs info" and not f["silent"]:
                row = accounts.get(f["sender"])
                if row and row["state"] == "linked":
                    asked = f["steps"][-1]
                    task("feedback:"+str(f["id"]),f["seen"],"feedback",now[0],"The team asks: "+asked["said"],clock.day_of(asked["recorded_at"]),
                         str(row["person"]),"you sent this",**more)
                continue
            if kind == "article":
                party, why = finder.article(next(a for a in published if str(a["article"]) == f["target"]),scopes,shelf(f["target"]))
            elif kind in ("item","relation"):
                party, why = finder.item(f["target"] if kind == "item" else state["relation"][f["target"]]["subject"])
            else:
                party, why = None, "Nobody is recorded for a "+kind
            task("feedback:"+str(f["id"]),f["seen"],"feedback",now[0],{"idea":"Someone has an idea.","problem":"Someone reports a problem.","question":"Someone asks a question."}[f["kind"]]
                 +(" The sender did not answer for 30 days. Decide without it." if f["silent"] else " Answer it or plan it."),clock.day_of(f["recorded_at"]),party,why,**more)

    with part("Relationships"):
        if waits := dots.connections(state,dots.stored(db,tenant)):
            n, says, made = len(waits), sorted({c["source"] for c in waits}), cards.of_connections(waits)
            task("connections",sha256(repr(sorted((c["subject"],c["name"],c["target"]) for c in waits)).encode()).hexdigest()[:16],"connection",made[0]["question"] if n == 1 else f"{n} suggested relationships",
                 ", ".join(says)+(" reports" if len(says) == 1 else " report")+(" how two CIs belong together." if n == 1 else " how your CIs belong together. Accept them all at once, or one by one."),
                 today,None,"New records belong to nobody yet",count=n,page="Connections",cards=made)

    with part("Applications"):
        if apps := applications.open_ones(db,tenant,state):
            names = [f"{a['software']} on {a['machine_name']}" for a in apps]
            task("applications",sha256(repr(names).encode()).hexdigest()[:16],"connection",", ".join(names[:3])+(f" and {len(names)-3} more" if len(names) > 3 else ""),
                 "You recorded it already. Only its machine is missing." if all(a["joins"] for a in apps) and len(apps) == 1 else "It runs there and has no CI yet. Say which service uses it." if len(apps) == 1 else "They run there, and no CI says so yet. Say which services use them.",today,None,"New records belong to nobody yet",page="Applications")

    with part("Proposals"):
        for p in proposals.waiting(db,tenant):
            items = [k for k in proposals.involved(p["change"]) if k in state["item"]]
            # The support team knows the facts of a CI. The rest is for whoever answers for it.
            facts = p["change"].get("what") == "CI" and items and "Service" not in parents(state["class"],state["item"][items[0]]["category"])
            party, why = (finder.facts if facts else finder.item)(items[0]) if items else (None,"New records belong to nobody yet")
            task("proposal:"+str(p["id"]),1,"proposal",proposals.title(state,p["change"]),"An agent proposes this. Accept or reject it.",
                 clock.day_of(p["recorded_at"]),party,why,max((len(finder.affected(k)) for k in items),default=0),note="" if p["change"].get("asset") else p["reason"],page="Proposals",full=editing.priced(p["change"]))

    with part("Will you look after it"):
        for r,items in handover.asks(handover.read(db,tenant),state,entries,shelves):
            names, (_,do,gets) = list(items.values()), handover.CARE[r["duty"]]
            them = "it" if len(names) == 1 else "them"
            task("care:"+str(r["id"]),1,"care"," and ".join(names) if len(names) < 3 else f"{names[0]} and {len(names)-1} more",
                 (f"You told your assistant that you {do} {them}. Is that right?" if r["person"] == r["party"] else f"{handover.name(entries,r['person'])} asks: will you {do} {them}?")+f" {gets} {them}.",
                 clock.day_of(r["recorded_at"]),r["party"],"you were asked",note=r["note"],page="My tasks",items=[dict(id=i,name=n) for i,n in items.items()] if r["duty"] != "library" else [],
                 care=str(r["id"]),yes=f"Yes, I {do} {them}")

    with part("Rooksaga library"):
        old = lessons.outdated(db,tenant)
        if old:
            party = next((g for g in sorted(lessons.editors(entries)[0]) if members(entries,g)),None)
            for l in old:
                task("lesson:"+l["lesson"],l["original"]+lessons.mark(lessons.KNOWN[l["lesson"]])[:12],"lesson",l["title"],"An update of Rooksaga changed the original of this lesson. Compare it with your version.",
                     today,party,finder.name(party)+" keeps your versions of the Rooksaga library" if party else "Nobody is in the group for the Rooksaga library",page="Knowledge",lesson=l["lesson"])

    with part("Updates of devices"):
        answers = lookup.ready(lookup.for_people(db,tenant)[0])
        if answers:
            n = len(answers)
            task("lookup",max(r["seen"] for r in answers),"lookup","How long devices get updates",f"An assistant found {'an answer' if n == 1 else f'{n} answers'}. One look each is enough.",
                 clock.day_of(min(r["since"] for r in answers)),None,"Only an administrator changes assets",count=n,page="Assets")

    with part("Backups"):
        copies = backups.Backups(db,tenant,state)
        for key,version,title,ask,since,item in (*copies.tasks(),*offerings.Kept(db,tenant,copies).tasks()):
            party, why = finder.facts(item) if item else (None,"Nobody said which CI holds the backups")
            task(key,version,"copied",title,ask,clock.day_of(since),party,why,overdue=True,page="Backups")

    for feature,module in extensions.having("tasks"):
        with part(extensions.manifests()[feature]["name"]):
            for a in module.waiting(db,tenant,state):
                # So no feature can take over the task of somebody else, with what was done to it.
                if not extensions.owns(feature,a["key"]):
                    log.warning("A task of the feature %s is left out: its key does not begin with that name.",feature)
                    continue
                party, why = finder.facts(a["item"]) if a.get("item") else (None,a.get("why",NOBODY))
                task(a["key"],a["version"],a.get("kind",feature),a["title"],a["ask"],a.get("since"),party,why,len(finder.affected(a["item"])) if a.get("item") else 0,
                     **{k:a[k] for k in ("item","count","page","administrators") if k in a})

    with part("Mail domains"):
        for m in subscribed.waiting(db,tenant,state):
            party, why = (m["party"],finder.name(m["party"])+" is responsible for its contract") if members(entries,m["party"]) else finder.facts(m["item"]) if m["item"] else (None,"Nobody is recorded as responsible")
            task(m["key"],m["version"],"mail",m["title"],m["ask"],clock.day_of(m["since"]),party,why,len(finder.affected(m["item"])) if m["item"] else 0,item=m["item"],record=m["contract"],source=m["source"])

    with part("Incidents"):
        for i in incidents.waiting(db,tenant,finder):
            task(i["key"],i["version"],"incident",i["title"],i["ask"],clock.day_of(i["since"]),i["party"],i["why"],len(finder.affected(i["item"])) if i["item"] else 0,
                 item=i["item"],record=i["record"],priority=i["priority"])

    with part("Questions"):
        asked = questions.read(db,tenant)
        for r,text in questions.tasks_of(asked,state):
            # Somebody put it aside until a day of their own.
            if r["scope"] and r["paused"] and r["paused"] > today:
                continue
            party, why = interview.responsible(r,finder)
            task("question:"+str(r["id"]),r["seen"],"question",state["item"][r["item"]]["name"],text,clock.day_of(r["recorded_at"]),party,why,len(finder.affected(r["item"])),
                 note=r["why"],page="My tasks",question=str(r["id"]))
        # What hurts soon comes first, by the words of the people who look after it.
        soon = {item:questions.SOON[v["value"]] for (item,key),v in questions.told(asked).items() if key == "missing" and v["value"] in questions.SOON}
        for t in result:
            near = [t["item"],*(a["item"] for a in finder.affected(t["item"]))] if soon and t.get("item") in state["item"] else []
            t["urgent"] = max((soon.get(i,0) for i in near),default=0)

    with part("Backup of Rooksaga"):
        for key,version,title,ask,since in nightly.open_tasks(db,tenant,state):
            task(key,version,"backup",title,ask,clock.day_of(since),None,"Only an administrator sees the backups",overdue=True,page="Backup",administrators=True)

    with part("Duplicates"):
        pairs = [p for p in collisions(db,tenant) if not p["history"] or p["history"][-1]["outcome"] == "undo"]
        graph = project(db,tenant,review=True)
        from doubles import open_pairs as doubles
        if twins := len(doubles(db,tenant,state)):
            task("same:twice",twins,"identity","Written down twice?",f"{twins} {'pair of CIs looks' if twins == 1 else 'pairs of CIs look'} like the same thing. Join them, or say that both are needed.",
                 None,None,"Records that may be the same have no owner yet",count=twins,page="Identity review",administrators=True)
        for key,n,page in (("same:evidence",len(pairs),"Identity review"),("same:graph",len(graph["candidates"]),"Graph")):
            if n:
                task(key,n,"identity","Possible duplicates",(f"{n} {'pair looks' if n == 1 else 'pairs look'} alike. Same thing or not?" if key == "same:evidence" else
                     f"{n} {'pair' if n == 1 else 'pairs'} of people, teams or accounts {'has' if n == 1 else 'have'} the same name. Is it the same one?"),
                     None,None,"Records that may be the same have no owner yet",count=n,page=page)

    with part("Sign-ins"):
        open_accounts = [r for r in people.links(db,tenant).values() if r["state"] == "waiting"]
        if open_accounts:
            n = len(open_accounts)
            task("sign-ins",n,"sign-in","Sign-ins without a person",
                 f"{n} {'person has' if n == 1 else 'people have'} signed in and must be connected to a user record.",
                 clock.day_of(min(r["recorded_at"] for r in open_accounts)),None,"Only an administrator can connect a sign-in",
                 count=n,page="People",administrators=True)
        from known_accounts import away
        for person,how in away(db,tenant).items():
            if entries.get(person,{}).get("active"):
                n = held(db,tenant)[person]
                task("away:"+person,how,"sign-in",entries[person]["name"],
                     f"The account at the access provider {'is switched off' if how == 'off' else 'is not there any more'}. Nothing was changed here. "+
                     (f"{'One thing' if n == 1 else f'{n} things'} here still {'has' if n == 1 else 'have'} this person as responsible. Choose somebody else first, then make the user inactive." if n else "If this person has left, make the user inactive here too."),
                     None,None,"Only an administrator decides about users",n,page="People",administrators=True)

    return result, entries, today, missing


def deliver(db, tenant, tasks, entries, today):
    """Turn the responsible party into people who can really see the task."""
    linked, group = signed_in(db,tenant), fallback(db,tenant)
    backup = members(entries,group) & linked if group else set()
    history = {}
    for row in db.execute("SELECT * FROM task_event WHERE tenant=%s ORDER BY id",(tenant,)):
        history.setdefault(row["task"],[]).append(row)
    for t in tasks:
        events = [e for e in history.get(t["key"],[]) if e["version"] == t["version"]]
        who = members(entries,t["party"]) & linked if t["party"] else set()
        t["for"] = entries[t["party"]]["name"] if t["party"] else None
        agreed = next((e for e in reversed(events) if e["action"] == "agree"),None)
        admins, extra = False, ""
        if t.get("administrators"):
            admins = True
        elif agreed:
            admins, who = True, set()
            extra = entries[str(agreed["person"])]["name"]+" checked it and says it is still correct. An administrator saves that"
        elif not who or t["since"] and today-t["since"] > UNOPENED and not any(str(e["person"]) in who for e in events):
            if t["party"]:
                extra = "Open for more than two weeks" if who else t["for"]+" cannot sign in here"
            who |= backup
            admins = not backup
        if extra:
            t["why"] += ". "+extra
        t["people"], t["admins"] = who, admins
        if not t["party"] and not t.get("administrators"):
            t["for"] = entries[group]["name"] if backup else "Administrators"
        taken = next((e for e in reversed(events) if e["action"] in ("take","release")),None)
        t["taken"] = taken["person"] if taken and taken["action"] == "take" and entries[str(taken["person"])]["active"] else None
        t["taken_name"] = entries[str(t["taken"])]["name"] if t["taken"] else None
        t["postponed"] = {}
        for e in events:
            if e["action"] == "later":
                t["postponed"][str(e["person"])] = e["until"]
    handover.apply(tasks,handover.read(db,tenant),entries,linked,backup)


# Kinds and lists of tasks that only an administrator can do. Who is responsible for one still gets it.
FULL = {"backup","source","sign-in","lookup","owned","lesson","care","same:evidence","same:graph"}


def waiting(db, user):
    """Tasks this person may see, their own first. Whoever keeps the records also sees those of others.
    Then the person, and the names of the parts that could not be read: the list says nothing about those."""
    tasks, entries, today, missing = found(db,user.tenant,user)
    deliver(db,user.tenant,tasks,entries,today)
    me = people.person_of(db,user)
    mine, keeps, rights = str(me["id"]) if me else None, manager(user), Rights(db,user)
    result = []
    for t in tasks:
        # An editor does not get what can only be done on a page for administrators, or with a price in sight.
        boss = keeps and (full(user) or not (t["kind"] in FULL or t["key"] in FULL or t.get("full")))
        own = mine in t["people"] or t["admins"] and boss
        asked = mine in t["offered"] and not own
        own = own or asked
        if not own and not boss:
            continue
        until = t["postponed"].get(mine)
        given = t["passed"] if t["passed"] and t["passed"]["by"] == mine else None
        if given:
            until = max(until or today,given["until"])
        shared = len(t["people"]) > 1 or t["admins"]
        result.append({k:v for k,v in t.items() if k not in ("people","admins","postponed","party","administrators","weight","offered","full")} |
                      ({} if full(user) or "cards" not in t else dict(cards=[c | dict(values=[v for v in c.get("values",[]) if v["attribute"] not in dots.PRIVATE]) for c in t["cards"]])) |
                      dict(mine=bool(own),keeps=keeps or t["kind"] in ("approve","review") and bool(rights.article(t["article"])),shared=shared,you_took=bool(mine) and str(t["taken"]) == mine,services=t["weight"],
                           later=until if until and until > today else None,offer=t["offer"] if asked else None,passed=given))
    # Something that does not work comes before everything that can wait.
    result.sort(key=lambda t:(t.get("priority") not in ("High","Normal"),not t["overdue"],-t.get("urgent",0),-t["services"],t["since"] or today,t["title"].casefold(),t["key"]))
    return result, me, missing


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1,max_length=300)
    version: str = Field(min_length=1,max_length=100)
    action: Literal["later","take","release","agree"]
    until: date | None = None


class Correct(BaseModel):
    model_config = ConfigDict(extra="forbid")
    article: UUID
    revision: int = Field(gt=0)
    review_on: date | None = None


def register_tasks(app, identity, connect):
    from articles import Article, directory, record, scopes

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/tasks.js")
    def script(user=Depends(identity)):
        return FileResponse("tasks.js",media_type="text/javascript")

    @app.get("/tasks")
    def show(user=Depends(identity)):
        with connect() as db:
            tasks, me, missing = waiting(db,user)
            return dict(tasks=tasks,missing=missing,person=me and me["name"],manager=manager(user),can_write=role(user) != "reader",
                        fallback=fallback(db,user.tenant),lately=cards.lately(db,user.tenant) if manager(user) else [])

    @app.post("/tasks")
    def act(e:Event,user=Depends(identity)):
        with connect() as db:
            people.lock(db,user.tenant)
            tasks, me, missing = waiting(db,user)
            if not me:
                raise HTTPException(409,"Your sign-in is not connected to a user record yet. An administrator does this on the People page.")
            t = next((t for t in tasks if t["key"] == e.key and t["mine"]),None)
            if not t and missing:
                raise HTTPException(409,"Not everything could be read just now, so this task may still be open. Try again later. Missing: "+", ".join(missing)+".")
            if not t or t["version"] != e.version:
                raise HTTPException(409,"This task changed or is already done. The list shows the current state.")
            today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            if (e.action == "later") != bool(e.until) or e.until and not today < e.until <= today+timedelta(days=366):
                raise HTTPException(422,"Choose a date within the next year.")
            if e.action == "agree" and (t["kind"] != "review" or t["expired"]):
                raise HTTPException(422,"Only a due article can be confirmed.")
            if e.action == "take" and t["taken"] and not t["you_took"]:
                raise HTTPException(409,t["taken_name"]+" already works on this.")
            if e.action == "release" and not t["taken"]:
                raise HTTPException(409,"Nobody works on this.")
            db.execute("""INSERT INTO task_event(tenant,task,version,action,until,person,actor)
                          VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                       (user.tenant,e.key,e.version,e.action,e.until,me["id"],user.subject))
        return {"saved":True}

    @app.post("/tasks/still-correct")
    def correct(c:Correct,user=Depends(identity)):
        """Confirm exactly the revision that was shown. The text stays the same, the next date is set."""
        with connect() as db:
            if not manager(user) and not Rights(db,user).article(c.article):
                raise HTTPException(403,"Whoever keeps this article, an editor or an administrator confirms it.")
            row = db.execute("""SELECT *,CURRENT_DATE AS today FROM knowledge_revision WHERE tenant=%s AND article=%s
                                ORDER BY revision DESC LIMIT 1""",(user.tenant,c.article)).fetchone()
            follows = scopes(db,user.tenant).get(str(row["scope"])) if row and row["scope"] else None
        if not row or row["revision"] != c.revision or row["status"] != "published":
            raise HTTPException(409,"The article changed. Read the current version first.")
        if not row["cadence"] and (not c.review_on or c.review_on <= row["today"]):
            raise HTTPException(422,"Choose the next review date.")
        fields = {k:row[k] for k in ("article","revision","title","markdown","links","decision_id","scope","cadence","expires")}
        return record(user,Article(**fields,status="published",note="Checked, still correct",
                                   steward=str(follows["effective"]) if follows else row["steward"],
                                   review_on=c.review_on),connect)
