"""Whose is it, and why: who is recorded for a CI or an article, who stands in when nobody is, and the sentence that says so.

Nothing is stored here. It only reads people and the graph, and everybody who has to ask somebody uses it."""
from uuid import UUID

from core import people
from core.impact import impact
from core.inventory import parents
from core.shared_graph import latest, live, today

# In the order of a question: what it is called, and what the person does.
DUTIES = {"owner":("Service owner","looks after"),"support":("Support team","helps with"),"steward":("Knowledge steward","keeps the articles about")}
LINKS = {"owner":"accountable for","support":"supports"}
# Who is asked when nobody has the duty itself.
NEXT = {"owner":("owner",),"support":("support","owner"),"steward":("steward","support","owner")}
FITS = {"owner":"ownership","support":"support","steward":"knowledge","library":"knowledge"}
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


def recorded(db, tenant, duty):
    """Confirmed links only: item to parties. A suggestion from a source or an agent counts for nothing."""
    records, day = latest(db,tenant), today(db)
    links = [r for r in records.values() if r["type"] == "relationship" and live(r,day)]
    users = {r["target"]:r["source"] for r in links if r["name"] == "represents"}
    result = {}
    for r in links:
        if r["name"] == LINKS[duty] and r["origin"] in ("declared","confirmed"):
            source = users.get(r["source"],r["source"])
            if source.startswith("directory:") and r["target"].startswith("item:"):
                result.setdefault(r["target"][5:],set()).add(source[10:])
    return result


def fits(entry, duty):
    """People, and groups for this purpose. A group without a purpose is older than purposes."""
    return entry["active"] and (entry["kind"] == "user" or not entry.get("purposes") or FITS[duty] in entry["purposes"])


def first_level(entries):
    """The groups for first help, if somebody is in them."""
    return sorted((k for k,e in entries.items() if e["kind"] == "group" and e["active"] and "support" in e["purposes"] and e["level"] == 1 and members(entries,k)),
                  key=lambda k:entries[k]["name"].casefold())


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


def here(finder, key):
    """Who is recorded for the item itself or for the service it belongs to. No guess from connections: a task
    says that, with its reason."""
    items = finder.state["item"]
    for at in (key,items[key].get("service")):
        found = finder.here(at) if at and at in items else set()
        if found:
            return found
    return set()


def relied_on(db, user, state):
    """What the person looks after, and everything it stands on or needs."""
    from core.articles import directory, scopes
    from core.inventory import lifecycle
    me = people.person_of(db,user)
    if not me:
        return []
    entries = directory(db,user.tenant)
    finder = Finder(state,entries,scopes(db,user.tenant),recorded(db,user.tenant,"owner"))
    found = {k for k in state["item"] if lifecycle(state["item"][k]) != "retired" and any(str(me["id"]) in members(entries,p) for p in here(finder,k))}
    needs, queue = {}, list(found)
    for e in state["relation"].values():
        if e["active"] and e["name"] in ("depends-on","runs-on"):
            needs.setdefault(e["subject"],[]).append(e["target"])
    while queue:
        for k in needs.get(queue.pop(),()):
            if k not in found:
                found.add(k)
                queue.append(k)
    return sorted(found)
