"""Libraries of articles, and the way through them.

A library has no categories. Where an article appears follows from what it is linked to: services, places and
kinds of things. If the inventory changes, the way changes with it. Nothing of that is stored.
The team reads every library. Guests read those that are open to them, see reading.py."""
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core.rights import full, manager
from core.inventory import USES, parents, retired, snapshot

# Every organization starts with this one. Articles that were never moved are in it.
FIRST = "00000000-0000-4000-8000-000000000002"
RESERVED = "rooksaga"
WAYS = {"service":"Service","place":"Place","kind":"Kind of thing"}
GENERAL = "general"
DIRECT, PART, ABOVE = range(3)


def refuse(status, text):
    raise HTTPException(status,text)


def libraries(db, tenant):
    start = dict(library=FIRST,revision=0,name="Our knowledge",description="",active=True,audience=[],contact="",steward=None)
    return {FIRST:start} | {str(r["library"]):dict(r,library=str(r["library"]),steward=r["steward"] and str(r["steward"])) for r in db.execute("""SELECT DISTINCT ON (library)
        library,revision,name,description,active,audience,contact,steward FROM library_revision WHERE tenant=%s ORDER BY library,revision DESC""",(tenant,))}


def keep(db, user, l):
    """The next revision of a library. l: all of it, with the revision before."""
    db.execute("""INSERT INTO library_revision(tenant,library,revision,name,description,active,actor,audience,contact,steward)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(user.tenant,l["library"],l["revision"]+1,l["name"],l["description"],l["active"],user.subject,l["audience"],l["contact"],l["steward"]))


def homes(db, tenant):
    return {str(r["article"]):str(r["library"]) for r in db.execute("""SELECT DISTINCT ON (article) article,library
        FROM library_article WHERE tenant=%s ORDER BY article,id DESC""",(tenant,))}


def kept(db, tenant):
    """Articles that stay with the team although their library is open."""
    return {str(r["article"]) for r in db.execute("""SELECT DISTINCT ON (article) article,team_only
        FROM library_article WHERE tenant=%s ORDER BY article,id DESC""",(tenant,)) if r["team_only"]}


def lock(db, tenant):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('libraries'))",(tenant,))


def settle(db, user, article, library, team_only, opens, shown_before, shown_after):
    """Puts an article into a library. Whoever can read it from now on must have been named and confirmed."""
    from core.reading import gain
    known, before, held = libraries(db,user.tenant), homes(db,user.tenant).get(str(article),FIRST), str(article) in kept(db,user.tenant)
    target, start = known.get(str(library)), known[before]
    if not target or not target["active"] and str(library) != before:
        refuse(422,"Choose a library that is in use.")
    team_only = held if team_only is None else team_only
    more = gain(db,user.tenant,start["audience"] if shown_before and start["active"] and not held else [],
                target["audience"] if shown_after and target["active"] and not team_only else [])
    if more and not opens:
        refuse(409,"This opens the article to: "+", ".join(more)+". Confirm it on the page.")
    if str(library) != before or team_only != held:
        db.execute("INSERT INTO library_article(tenant,article,library,actor,team_only) VALUES (%s,%s,%s,%s,%s)",(user.tenant,article,library,user.subject,team_only))


class Shelf:
    """Where each article belongs, with the closest reason per position."""
    def __init__(self, state, articles):
        self.state, items = state, state["item"]
        self.live = {k for k in items if not retired(state,k)}
        self.services = {k for k in self.live if "Service" in parents(state["class"],items[k]["category"])}
        self.at = {w:{} for w in WAYS}
        self.general = {}
        partof = {}
        for e in state["relation"].values():
            if e["active"] and e["name"] in USES and e["subject"] in self.services and e["target"] in self.live:
                partof.setdefault(e["target"],[]).append(e)
        above = {}
        for k in self.live:
            for w,tree,field in (("place","place","place"),("kind","class","category")):
                for p in parents(state[tree],items[k][field]):
                    above.setdefault((w,p),set()).add(k)
        for doc in articles:
            key, alive = str(doc["article"]), False
            links = [(l["kind"],l["ref"],bool(l.get("inherit"))) for l in doc["links"] if l["ref"] in state[l["kind"]]]
            if doc["scope"]:
                links.append(("item",UUID(str(doc["scope"])).hex,False))
            for kind,ref,inherit in links:
                if kind == "item":
                    if ref not in self.live:
                        continue
                    alive, item = True, items[ref]
                    about = "about "+item["name"]
                    if ref in self.services:
                        self.put("service",ref,key,DIRECT,"about this service")
                    for e in partof.get(ref,[]):
                        self.put("service",e["subject"],key,PART,f"about {item['name']}, which this service {e['label']}")
                    if item["place"]:
                        self.put("place",item["place"],key,DIRECT,about)
                    self.put("kind",item["category"],key,DIRECT,about)
                    continue
                alive = True
                way = "place" if kind == "place" else "kind"
                self.put(way,ref,key,DIRECT,"about "+state[kind][ref]["name"])
                if inherit:
                    why = "applies to everything in "+state[kind][ref]["name"]
                    for k in above.get((way,ref),()):
                        if k in self.services:
                            self.put("service",k,key,ABOVE,why)
                    for p in state[kind]:
                        if p != ref and ref in parents(state[kind],p):
                            self.put(way,p,key,ABOVE,why)
            if not alive:
                self.general[key] = "about something no longer in use" if links else ""

    def put(self, way, position, article, rank, why):
        here = self.at[way].setdefault(position,{})
        if article not in here or rank < here[article][0]:
            here[article] = (rank,why)

    def children(self, way, key):
        if way == "service":
            return [k for k in self.services if self.state["item"][k].get("service","") == (key or "")]
        tree = self.state["place" if way == "place" else "class"]
        return [k for k,r in tree.items() if r["parent"] == (key or "")]

    def name(self, way, key):
        return self.state[{"service":"item","place":"place","kind":"class"}[way]][key]["name"]

    def exists(self, way, key):
        return key in (self.services if way == "service" else self.state["place" if way == "place" else "class"])

    def path(self, way, key):
        if way == "service":
            up = self.state["item"][key].get("service")
            return ([up] if up and up in self.services else [])+[key]
        return list(reversed(list(parents(self.state["place" if way == "place" else "class"],key))))

    def under(self, way, key, allowed, own=True):
        """Articles in this position and below. What only comes from above makes no branch."""
        found = {a for a,(rank,_) in self.at[way].get(key,{}).items() if a in allowed and (own or rank != ABOVE)}
        for child in self.children(way,key):
            found |= self.under(way,child,allowed,False)
        return found

    def branches(self, way, key, allowed):
        result = []
        for child in self.children(way,key):
            found = self.under(way,child,allowed,False)
            # A step with nothing of its own and a single way on is skipped.
            while found and way != "service" and not any(a in allowed and r != ABOVE for a,(r,_) in self.at[way].get(child,{}).items()):
                on = [c for c in self.children(way,child) if self.under(way,c,allowed,False)]
                if len(on) != 1:
                    break
                child = on[0]
            if found:
                result.append(dict(key=child,name=self.name(way,child),count=len(found)))
        return sorted(result,key=lambda b:(b["name"].casefold(),b["key"]))


def browse(db, tenant, library, by, at):
    """One page of a library: the ways on, and the articles that belong right here."""
    from core.articles import COLUMNS, PUBLIC
    known, home = libraries(db,tenant), homes(db,tenant)
    if library and library not in known:
        refuse(404,"Unknown library")
    docs = {str(r["article"]):r for r in db.execute(f"SELECT {COLUMNS} FROM ({PUBLIC}) a WHERE status='published'",(tenant,))
            if not library or home.get(str(r["article"]),FIRST) == library}
    state = snapshot(db,tenant)
    shelf = Shelf(state,docs.values())
    allowed = set(docs)
    for way,key in at.items():
        if key == GENERAL and way == "service":
            allowed &= set(shelf.general)
        elif not shelf.exists(way,key):
            refuse(404,"This is not in use any more. Start from the library.")
        else:
            allowed &= shelf.under(way,key,allowed)
    ways = []
    for way,label in WAYS.items():
        if at.get("service") != GENERAL and (way in at or shelf.branches(way,None,allowed)):
            ways.append(dict(way=way,label=label))
    if not any(w["way"] == by for w in ways):
        by = next((w["way"] for w in ways if w["way"] not in at),ways[0]["way"] if ways else None)
    here = at.get(by) if by else None
    chosen = [dict(way=w,label=WAYS[w],path=[dict(key=k,name=shelf.name(w,k)) for k in shelf.path(w,key)]) if key != GENERAL
              else dict(way=w,label="",path=[dict(key=GENERAL,name="General")]) for w,key in at.items()]
    rows = []
    for a in allowed:
        reasons = [shelf.at[w][k][a] for w,k in at.items() if k != GENERAL and a in shelf.at[w].get(k,{})]
        # On a page with branches below, an article that sits only in a branch is found there.
        if here and here != GENERAL and a not in shelf.at[by].get(here,{}):
            continue
        rank, why = min(reasons) if reasons else (DIRECT,shelf.general.get(a,""))
        d = docs[a]
        rows.append(dict(article=a,title=d["title"],revision=d["revision"],why=why,group=("direct","part","above")[rank],
                         overdue=d["overdue"],expired=d["expired"],library=known.get(home.get(a,FIRST),known[FIRST])["name"]))
    if not at:
        # At the start only the ways on are shown, and what fits nowhere.
        rows = []
    rows.sort(key=lambda r:(("direct","part","above").index(r["group"]),r["title"].casefold(),r["article"]))
    general = len(set(shelf.general) & allowed) if not at else 0
    return dict(library=known[library] if library else None,by=by,ways=ways,chosen=chosen,total=len(allowed),
                branches=shelf.branches(by,here,allowed) if by and here != GENERAL else [],general=general,articles=rows,
                about=state["item"][here]["reason"] if by == "service" and here and here != GENERAL else "")


class Library(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    library: UUID | None = None
    revision: int = Field(default=0,ge=0)
    name: str = Field(min_length=1,max_length=80,pattern=r"^[^\x00-\x1f]*$")
    description: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")
    active: bool = True
    # Left out means unchanged.
    audience: list[str] = Field(default_factory=list,max_length=50)
    contact: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")
    # More people can read something after this. The page says who, and somebody agreed.
    opens: bool = False


class Move(BaseModel):
    model_config = ConfigDict(extra="forbid")
    before: UUID
    library: UUID
    team_only: bool | None = None
    opens: bool = False


def register_libraries(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        return user

    @app.get("/libraries.js")
    def script(user=Depends(identity)):
        return FileResponse("libraries.js",media_type="text/javascript")

    @app.get("/knowledge/libraries")
    def show(user=Depends(identity)):
        from core.articles import PUBLIC
        from core.groups import latest_roles
        from core.reading import EVERY, audience_groups
        audiences, team = [], set()
        with connect() as db:
            if manager(user):
                roles, team = latest_roles(db,user.tenant).values(), kept(db,user.tenant)
                audiences = [dict(id=EVERY,name="All guests",people=sum(r["role"] == "guest" for r in roles))]+[
                    dict(id=k,name=e["name"],people=sum(k in map(str,r["groups"]) for r in roles)) for k,e in audience_groups(db,user.tenant).items()]
            known, home, count = libraries(db,user.tenant), homes(db,user.tenant), {}
            for r in db.execute(f"SELECT article FROM ({PUBLIC}) a WHERE status='published'",(user.tenant,)):
                at = home.get(str(r["article"]),FIRST)
                count[at] = count.get(at,0)+1
        if not manager(user):
            known = {k:{x:v for x,v in l.items() if x != "audience"} for k,l in known.items()}
        return dict(manager=full(user),edits=manager(user),audiences=audiences,team_only=sorted(team),first=FIRST,of=home if manager(user) else {},
                    libraries=sorted((dict(l,count=count.get(k,0)) for k,l in known.items() if manager(user) or l["active"] or count.get(k)),
                                     key=lambda l:(l["library"] != FIRST,l["name"].casefold())))

    @app.get("/knowledge/browse")
    def way(library:str="",by:Literal["","service","place","kind"]="",service:str="",place:str="",kind:str="",user=Depends(identity)):
        with connect() as db:
            return browse(db,user.tenant,library,by,{w:k for w,k in (("service",service),("place",place),("kind",kind)) if k})

    @app.post("/knowledge/libraries")
    def save(l:Library,user=Depends(administrator)):
        with connect() as db:
            lock(db,user.tenant)
            known, key = libraries(db,user.tenant), str(l.library) if l.library else str(uuid4())
            before = known.get(key)
            if bool(before) != bool(l.library) or l.revision != (before or {}).get("revision",0):
                refuse(409,"Someone changed this library meanwhile. Reload before saving.")
            if l.name.casefold() == RESERVED:
                refuse(422,"Rooksaga is the library that comes with the application. Choose another name.")
            if any(k != key and o["active"] and o["name"].casefold() == l.name.casefold() for k,o in known.items()) and l.active:
                refuse(422,"A library with this name exists already.")
            if not l.active and key == FIRST:
                refuse(422,"New articles start in this library, so it stays. You can rename it.")
            from core.reading import EVERY, audience_groups, gain
            old = before or dict(audience=[],contact="",active=False,steward=None)
            audience = list(dict.fromkeys(l.audience)) if "audience" in l.model_fields_set else list(old["audience"])
            contact = l.contact if "contact" in l.model_fields_set else old["contact"]
            if not set(audience) <= {EVERY,*audience_groups(db,user.tenant),*old["audience"]}:
                refuse(422,"Choose from the listed audiences.")
            more = gain(db,user.tenant,old["audience"] if old["active"] else [],audience if l.active else [])
            if more and not l.opens:
                refuse(409,"This opens the library to: "+", ".join(more)+". Confirm it on the page.")
            keep(db,user,dict(library=key,revision=l.revision,name=l.name,description=l.description,active=l.active,audience=audience,contact=contact,steward=old["steward"]))
        return dict(library=key,revision=l.revision+1)

    @app.post("/knowledge/articles/{article}/library")
    def move(article:UUID,m:Move,user=Depends(administrator)):
        """The article itself does not change: no new version, no new approval."""
        with connect() as db:
            lock(db,user.tenant)
            if not db.execute("SELECT 1 FROM knowledge_revision WHERE tenant=%s AND article=%s LIMIT 1",(user.tenant,article)).fetchone():
                refuse(404,"Unknown article")
            if homes(db,user.tenant).get(str(article),FIRST) != str(m.before):
                refuse(409,"Someone moved this article meanwhile. Reload.")
            if not libraries(db,user.tenant).get(str(m.library),{}).get("active"):
                refuse(422,"Choose a library that is in use.")
            settle(db,user,article,m.library,m.team_only,m.opens,True,True)
        return dict(library=m.library)
