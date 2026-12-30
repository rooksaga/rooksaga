"""Who answers for something, who helps when it fails, and who keeps its articles correct.

One answer per service is enough: a CI takes it from its service, and what nobody said is answered by the next duty. What is recorded closer counts more.
Nothing is stored here. The owner and the support team are links in the graph, the steward of a service is its knowledge
assignment, and the one of a library stands in the library."""
from collections import Counter
import os

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

import assign
import editing
import people
from auth import role
from impact import impact
from integrations import full
from inventory import parents, resolve, retired, snapshot

# In the order of a question: what it is called, and what the person does.
DUTIES = {"owner":("Service owner","looks after"),"support":("Support team","helps with"),"steward":("Knowledge steward","keeps the articles about")}
LINKS = {"owner":"accountable for","support":"supports"}
# Who is asked when nobody has the duty itself.
NEXT = {"owner":("owner",),"support":("support","owner"),"steward":("steward","support","owner")}
FITS = {"owner":"ownership","support":"support","steward":"knowledge","library":"knowledge"}


def recorded(db, tenant, duty):
    """Confirmed links only: item to parties. A suggestion from a source or an agent counts for nothing."""
    from shared_graph import latest, live, today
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
    from tasks import members
    return sorted((k for k,e in entries.items() if e["kind"] == "group" and e["active"] and "support" in e["purposes"] and e["level"] == 1 and members(entries,k)),
                  key=lambda k:entries[k]["name"].casefold())


def finder_of(db, tenant, state=None):
    from articles import directory, scopes
    from tasks import Finder, recorded_owners
    if not state:
        state = snapshot(db,tenant)
        resolve(state)
    entries = directory(db,tenant)
    return Finder(state,entries,scopes(db,tenant),recorded_owners(db,tenant),recorded(db,tenant,"support"),assign.Rules(state,entries,assign.read(db,tenant,entries)))


def owners_to_tell(finder, key):
    """The owners of the services that need it, each with the services by name. They are informed, they do not repair it."""
    from tasks import members
    told = {}
    for a in finder.affected(key):
        for p in finder.at("owner",a["item"]):
            told.setdefault(p,set()).add(a["name"])
    return [dict(name=finder.name(p),services=sorted(s)) for p,s in sorted(told.items(),key=lambda x:finder.name(x[0]).casefold())]


def on_failure(db, tenant, finder, key):
    """Who gets it when it fails, step by step. An empty step is left out, and a guess is never made."""
    from agents import active_agents
    from owned import for_item
    entries, steps = finder.entries, []
    if first := finder.rules.first(active_agents(db,tenant)):
        steps.append(dict(first,level=1))
    party, why = finder.duty("support",key)
    if party:
        steps.append(dict(level=2,name=entries[party]["name"],why=why.removeprefix(entries[party]["name"]+" ")))
    for c in for_item(db,tenant,finder.state,key,False)["contracts"]:
        if c["helps"] and not c["over"]:
            steps.append(dict(level=3,name=c["provider"] or c["name"],why="helps through the contract "+c["name"]))
    return dict(steps=steps,unclear=None if party else why,fallback="the administrators",inform=owners_to_tell(finder,key),**(dict(hand_over_when=assign.HAND_OVER) if first else {}))


def decides(db, tenant):
    """The setting: whoever looks after something may also decide about it."""
    row = db.execute("SELECT decides FROM duty_choice WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return row["decides"] if row else True


def holders(db, tenant):
    """Every person or group with a duty. Who is in such a group is decided by an administrator."""
    from articles import scopes
    from libraries import libraries
    found = {p for d in LINKS for parties in recorded(db,tenant,d).values() for p in parties}
    return found | {str(s["steward"]) for s in scopes(db,tenant).values() if s["steward"]} | {l["steward"] for l in libraries(db,tenant).values() if l["steward"]}


def held(db, tenant):
    """How much each person or group looks after in its own name: CIs, articles, services, libraries, assets and contracts."""
    from articles import scopes
    from libraries import libraries
    from owned import records
    found = [p for d in LINKS for parties in recorded(db,tenant,d).values() for p in parties]
    found += [s["steward"] for s in scopes(db,tenant).values()]+[l["steward"] for l in libraries(db,tenant).values() if l["active"]]+[r["party"] for r in records(db,tenant).values()]
    found += [r["steward"] for r in db.execute("SELECT DISTINCT ON (article) steward,status FROM knowledge_revision WHERE tenant=%s ORDER BY article,revision DESC",(tenant,)) if r["status"] != "archived"]
    return Counter(str(p) for p in found if p)


def looks_after(db, user):
    """Whether a reviewer has any duty at all, and the setting makes it count. What exactly they may decide is in Rights."""
    from articles import directory
    from tasks import members
    if user.tenant != os.getenv("APP_STORE_TENANT") or role(user) != "reviewer" or not decides(db,user.tenant):
        return False
    person = people.person_of(db,user)
    entries = person and directory(db,user.tenant)
    return bool(person) and any(str(person["id"]) in members(entries,p) for p in holders(db,user.tenant) if p in entries)


def deciding(finder, duty, key):
    """The people and groups whose duty counts for a decision: on the item, on its service, or on every service that needs it, if all say the same."""
    items = finder.state["item"]
    def at(k):
        return next((frozenset(p) for d in NEXT[duty] if (p := finder.at(d,k))),None) if k else None
    if found := at(key) or at(items[key].get("service")):
        return found
    # Who decides about something planned follows from what will need it.
    reach = impact(finder.state,key,later=True)
    need = {frozenset(at(a["item"]) or at(items[a["item"]].get("service")) or ()) for a in [*reach["affected"],*reach["unclear"]] if "Service" in parents(finder.state["class"],a["category"])}
    return need.pop() if len(need) == 1 else frozenset()


def who_decides(db, tenant, finder, key):
    """For an assistant: who has which duty for one CI, and who may decide about it."""
    gives, names = decides(db,tenant), lambda duty:sorted(finder.name(p) for p in deciding(finder,duty,key))
    duties = {}
    for d,(label,_) in DUTIES.items():
        party, why = finder.duty(d,key)
        duties[d] = dict(called=label,name=finder.name(party) if party else None,why=why,may_decide=names(d) if gives else [])
    return dict(**duties,if_it_fails=on_failure(db,tenant,finder,key),
                note="may_decide: with the reviewer role. The owner decides about connections and about the end of a CI, the support team or the owner about its facts, the knowledge steward or the other two about its articles. "
                     "Editors and administrators can always decide." if gives else "Only editors and administrators decide here. A responsibility says who is asked.")


class Rights:
    """What a reviewer may decide because they look after it. Never assets, contracts, settings, people or rights.

    It is stricter than the question whom to ask: a machine that also carries a service of somebody else gives nothing through
    the service, and a connection needs the owner of both ends. Otherwise somebody could take a machine by connecting it."""
    def __init__(self, db, user, state=None):
        self.db, self.tenant, self.me, self.finder, self.close = db, user.tenant, None, None, {}
        if user.tenant == os.getenv("APP_STORE_TENANT") and role(user) == "reviewer" and decides(db,user.tenant):
            person = people.person_of(db,user)
            if person:
                self.me, self.finder = str(person["id"]), finder_of(db,user.tenant,state)

    def mine(self, parties):
        from tasks import members
        return bool(self.me) and any(self.me in members(self.finder.entries,p) for p in parties if p)

    def has(self, duty, key):
        """Whether this person has the duty for a CI. The owner may do what the others may."""
        if not self.me or key not in self.finder.state["item"] or retired(self.finder.state,key):
            return False
        if (duty,key) not in self.close:
            self.close[duty,key] = self.mine(deciding(self.finder,duty,key)) or duty != "owner" and self.has("owner",key)
        return self.close[duty,key]

    def change(self, c):
        """Whether this person may accept or reject a proposed change."""
        if not self.me or editing.priced(c):
            return False
        if c["kind"] == "relation":
            return self.has("owner",c["subject"]) and self.has("owner",c["target"])
        if c["kind"] == "redundancy":
            return self.has("owner",c["ref"]) and all(self.has("owner",m) for m in c["group"]["members"])
        if c["kind"] == "amend" and c.get("what") == "CI":
            key = c["record"]
            return self.has("owner" if self.service(key) else "support",key)
        return c["kind"] == "item" and c["action"] == "life" and self.has("owner",c["ref"])

    def service(self, key):
        items = self.finder.state["item"]
        return key in items and "Service" in parents(self.finder.state["class"],items[key]["category"])

    def about(self, links):
        """Whether all of this is about CIs whose articles this person keeps."""
        return bool(links) and all(l["kind"] == "item" and self.has("steward",l["ref"]) for l in links)

    def keeps(self, row, shelf):
        """Whether this person keeps this article. row: its published version, or a draft that was never published."""
        from articles import scopes
        from tasks import members
        if not self.me or row["type"] != "article":
            return False
        party = str(scopes(self.db,self.tenant)[str(row["scope"])]["effective"]) if row["scope"] else row["steward"]
        if party and members(self.finder.entries,party):
            return self.mine([party])
        return self.about(row["links"]) or not any(l["kind"] == "item" for l in row["links"]) and self.mine([shelf["steward"]])

    def article(self, key):
        """The same for an article that exists. What counts is what everybody reads, and not a draft that waits."""
        import libraries
        rows = self.db.execute("""SELECT * FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY (status<>'draft') DESC,revision DESC LIMIT 1""",(self.tenant,key)).fetchall() if self.me else []
        return bool(rows) and self.keeps(rows[0],self.shelf(key)) and rows[0]

    def shelf(self, key):
        import libraries
        return libraries.libraries(self.db,self.tenant)[libraries.homes(self.db,self.tenant).get(str(key),libraries.FIRST)]

    def write(self, data):
        """Whether this person may save this text. Where it stands, whom it follows and who keeps it stay as they are."""
        import libraries
        if not self.me or data.type == "rules":
            return False
        links = [dict(kind=l.kind,ref=l.ref) for l in data.links]
        home = self.shelf(data.article) if data.article else self.shelf("")
        held = bool(data.article) and str(data.article) in libraries.kept(self.db,self.tenant)
        if str(data.library or home["library"]) != str(home["library"]) or data.team_only not in (None,held):
            return False
        if not data.article:
            return self.about(links) and not data.scope and self.mine([data.steward])
        row = self.article(data.article)
        if not row:
            return False
        from articles import scopes
        steward = str(scopes(self.db,self.tenant)[str(row["scope"])]["effective"]) if row["scope"] else row["steward"]
        before = {(l["kind"],l["ref"]) for l in row["links"]}
        added = [l for l in links if (l["kind"],l["ref"]) not in before]
        return data.scope == row["scope"] and (data.steward == steward or not steward and self.mine([data.steward])) and (not added or self.about(added))

    def any(self):
        """Whether this person keeps the articles of anything, so that writing a new one makes sense."""
        return bool(self.me) and any(self.has("steward",k) for k in self.finder.state["item"] if self.service(k))


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    decides: bool


def register_duties(app, identity, connect):
    import handover
    import libraries
    import tasks

    @app.get("/duties.js")
    def script(user=Depends(identity)):
        return FileResponse("duties.js",media_type="text/javascript")

    @app.get("/duties")
    def show(user=Depends(identity)):
        """Every service with its three answers, and every library with its steward."""
        with connect() as db:
            finder = finder_of(db,user.tenant)
            state, entries, asked = finder.state, finder.entries, handover.read(db,user.tenant)
            me = people.person_of(db,user)
            me, linked = me and str(me["id"]), handover.able(db,user.tenant)
            waits = {}
            for r,items in handover.asks(asked,state,entries,shelves := libraries.libraries(db,user.tenant)):
                for i in items:
                    waits[r["duty"],i] = dict(id=str(r["id"]),to=handover.name(entries,r["party"]),since=r["recorded_at"],mine=bool(me) and me in tasks.members(entries,r["party"]))
            gives = decides(db,user.tenant)

        def row(key):
            answers = {}
            for d in DUTIES:
                party, why = finder.duty(d,key)
                answers[d] = dict(name=party and entries[party]["name"],here=bool(finder.at(d,key)),why=why,waiting=waits.get((d,key)))
            return dict(id=key,name=state["item"][key]["name"],answers=answers)
        services = [k for k,i in state["item"].items() if not retired(state,k) and not i.get("service") and "Service" in parents(state["class"],i["category"])]
        return dict(duties=[dict(id=k,name=n) for k,(n,_) in DUTIES.items()],may=full(user),decides=gives,
                    services=sorted(map(row,services),key=lambda r:r["name"].casefold()),
                    libraries=[dict(id=k,name=l["name"],steward=entries[l["steward"]]["name"] if l["steward"] in entries else None,waiting=waits.get(("library",k)))
                               for k,l in sorted(shelves.items(),key=lambda x:x[1]["name"].casefold()) if l["active"]],
                    choices={d:sorted((dict(id=k,name=e["name"],kind=e["kind"],me=k == me) for k,e in entries.items() if fits(e,d) and tasks.members(entries,k) & linked),
                                      key=lambda r:(not r["me"],r["kind"],r["name"].casefold())) for d in FITS} if full(user) else {})

    @app.post("/duties/decides")
    def choose(c:Choice,user=Depends(identity)):
        if not full(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("INSERT INTO duty_choice(tenant,decides,actor) VALUES (%s,%s,%s)",(user.tenant,c.decides,user.subject))
            db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'duties',%s,'change',true,true,%s)",(user.tenant,user.subject,Jsonb(dict(decides=c.decides))))
        return dict(decides=c.decides)

    @app.get("/duties/item/{ref}")
    def about(ref:str,user=Depends(identity)):
        with connect() as db:
            finder = finder_of(db,user.tenant)
            if ref not in finder.state["item"]:
                raise HTTPException(404,"Unknown CI")
            if retired(finder.state,ref):
                return dict(steps=[],unclear=None,fallback=None,inform=[])
            return on_failure(db,user.tenant,finder,ref)
