"""The first page: what matters to the person who opens it, in one answer.

It counts nothing itself. Tasks, sources, responsibility and conflicts come from the functions that decide them
elsewhere. What a task of this person covers already is not listed a second time."""
import logging
from typing import Literal

from fastapi import Depends
from fastapi.responses import FileResponse

import care
import planned
import ends
import dots
import leaving
import people
from rights import full, manager
from inventory import lifecycle, parents, resolve, snapshot
from quality import Guidance
from responsible import Finder, members, recorded
from tasks import waiting

log = logging.getLogger("rooksaga.overview")
MOST = 8
# Things that are not in use need no steward and no article.
RESTING = ("retired", "planned", "archived")


def responsible(finder, key):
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
    from articles import directory, scopes
    me = people.person_of(db,user)
    if not me:
        return []
    entries = directory(db,user.tenant)
    finder = Finder(state,entries,scopes(db,user.tenant),recorded(db,user.tenant,"owner"))
    found = {k for k in state["item"] if lifecycle(state["item"][k]) != "retired" and any(str(me["id"]) in members(entries,p) for p in responsible(finder,k))}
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


def cut(rows, most=MOST):
    return dict(total=len(rows),rows=rows[:most])


class Page:
    def __init__(self, db, user, view):
        from articles import COLUMNS, directory, scopes
        self.db, self.user, self.view, self.tenant = db, user, view, user.tenant
        self.boss = manager(user)
        self.tasks, me, self.missing = waiting(db,user)
        self.me = str(me["id"]) if me else None
        self.state = snapshot(db,self.tenant)
        resolve(self.state)
        self.entries, self.scopes = directory(db,self.tenant), scopes(db,self.tenant)
        self.finder = Finder(self.state,self.entries,self.scopes,recorded(db,self.tenant,"owner"))
        self.items = {k:i for k,i in self.state["item"].items() if lifecycle(i) != "retired"}
        self.who = {k:responsible(self.finder,k) for k in self.items}
        # The latest version of each article. A draft is for administrators, as everywhere.
        self.articles = [r for r in db.execute(f"""SELECT DISTINCT ON (article) {COLUMNS} FROM knowledge_revision
            WHERE tenant=%s ORDER BY article,revision DESC""",(self.tenant,)).fetchall()
            if r["status"] == "published" or r["status"] == "draft" and self.boss]
        guidance = Guidance(self.state,[r for r in self.articles if r["status"] == "published"])
        self.covered = {k for k in self.items if guidance.of(k)}
        self.open = {}
        for t in self.tasks:
            if t["mine"] and not t["later"] and t.get("item"):
                self.open[t["item"]] = self.open.get(t["item"],0)+1

    def service(self, key):
        return "Service" in parents(self.state["class"],self.items[key]["category"])

    def mine(self, parties):
        """Own responsibility, or the name of the group it comes through. None if it is someone else's."""
        if self.me in parties:
            return ""
        return next((self.entries[p]["name"] for p in sorted(parties) if self.me and self.me in members(self.entries,p)),None)

    def steward(self, row):
        party = self.scopes[str(row["scope"])]["effective"] if row["scope"] else row["steward"]
        return {str(party)} if party and members(self.entries,party) else set()

    def scope(self):
        """Items this view is about."""
        if self.view == "mine":
            return [k for k in self.items if self.mine(self.who[k]) is not None]
        return [k for k in self.items if self.view == "everything" or self.service(k)]

    def for_you(self):
        own = [t for t in self.tasks if t["mine"] and not t["later"]]
        keep = ("key","kind","title","ask","overdue","since","article","revision","item","discovery","page")
        return dict(cut([{k:t[k] for k in keep if k in t} for t in own],3),person=self.me is not None,missing=self.missing,
                    others=sum(not t["mine"] for t in self.tasks) if self.boss else 0)

    def look_after(self):
        rows, meant = [], planned.should(self.state)
        for key in self.scope():
            item, state = self.items[key], lifecycle(self.items[key])
            who = self.who[key]
            rows.append(dict(type="item",id=key,name=item["name"],service=self.service(key),tasks=self.open.get(key,0),
                             kind=self.state["class"][item["category"]]["name"],state=care.STATES[state]["label"],resting=state != "active",
                             now=meant[key]["says"] if key in meant and meant[key]["state"] != "running" else "",
                             who=sorted(self.entries[p]["name"] for p in who),through=self.mine(who) or None,
                             article=key in self.covered))
        if self.view == "mine":
            for r in self.articles:
                through = self.mine(self.steward(r))
                if through is not None:
                    rows.append(dict(type="article",id=str(r["article"]),name=r["title"],service=False,kind="Article",
                                     tasks=sum(t["mine"] and not t["later"] and t.get("article") == str(r["article"]) for t in self.tasks),
                                     state="Draft" if r["status"] == "draft" else "Published",resting=False,who=[],through=through or None,article=True))
        rows.sort(key=lambda r:(-r["tasks"],not r["service"],r["name"].casefold(),r["id"]))
        return cut(rows,25 if self.view == "services" else MOST)

    def attention(self):
        """Gaps without a task: nobody is asked for these yet."""
        rows, alone, wrong = [], [], leaving.warnings(self.state,ends.noted(self.db,self.tenant,self.state),dots.having(dots.stored(self.db,self.tenant),"watched_as"))
        for key in self.scope():
            item = self.items[key]
            said = next((w["text"] for w in wrong.get(key,[]) if w["level"] == "gap"),None)
            if said:
                rows.append(dict(what="care",item=key,name=item["name"],text=said))
            fields = sorted(f for f,v in item["resolved"].items() if v["conflict"] and not v["decided"])
            if fields:
                rows.append(dict(what="conflict",item=key,name=item["name"],fields=fields))
            if self.service(key) and lifecycle(item) not in RESTING:
                if not self.who[key]:
                    alone.append(dict(what="nobody",item=key,name=item["name"]))
                if key not in self.covered:
                    rows.append(dict(what="article",item=key,name=item["name"]))
        # One line for each of many services would hide everything else.
        rows += alone if len(alone) <= 3 else [dict(what="nobody",count=len(alone),name=f"{len(alone)} services")]
        if self.view != "mine":
            rows += [dict(what="nobody",article=str(r["article"]),name=r["title"]) for r in self.articles
                     if r["status"] == "published" and not self.steward(r)
                     and not any(t.get("article") == str(r["article"]) for t in self.tasks)]
        order = ("care","conflict","nobody","article")
        rows.sort(key=lambda r:(order.index(r["what"]),r["name"].casefold()))
        return cut(rows)

    def to_ask(self):
        """Two answers that decide where an incident goes: who repairs when nobody was chosen, and how many services lack “can be missing for”."""
        import assign
        import questions
        if not self.items:
            return dict(repairs=False,soon=0)
        rules = assign.read(self.db,self.tenant,self.entries) if full(self.user) else None
        # Rules that somebody saved once are an answer, also if they say “The administrators”.
        return dict(repairs=bool(rules) and not rules["revision"] and not rules["rest"]["party"],
                    soon=len(questions.unsaid(self.db,self.user,self.state,self.finder,self.entries)))

    def sources(self):
        """Everything records come from. Only for administrators, because only they can decide about it."""
        if not full(self.user) or self.view == "services":
            return None
        from findings import sources
        import autopilot
        # A short note about the last week. Nobody has to confirm it.
        own = {(r["provider"],r["connection"]):r["changes"] for r in autopilot.added(self.db,self.tenant)}
        rows = [dict(type="app",provider=s["provider"],connection=s["connection"],at=s["run"]["finished_at"] if s["run"] else None,
                     outcome=s["run"]["outcome"] if s["run"] else None,problem=s["run"]["problem"] if s["run"] else None,
                     waiting=len(s["findings"]),missing=len(s["missing"]),added=own.get((s["provider"],s["connection"]),0)) for s in sources(self.db,self.user,self.state)]
        rows += [dict(type="import",name=r["source"],at=r["at"],records=r["n"]) for r in self.db.execute("""
            SELECT source,max(received_at) AS at,(SELECT count(DISTINCT external_id) FROM sighting s
                WHERE s.tenant=c.tenant AND s.source=c.source) AS n
            FROM collection c WHERE tenant=%s GROUP BY tenant,source ORDER BY source""",(self.tenant,))]
        linked = {l["target"] for l in self.state["link"].values() if l.get("target")}
        by_hand = [i for k,i in self.items.items() if k not in linked]
        if by_hand:
            rows.append(dict(type="hand",at=max(i["observed"] for i in by_hand),records=len(by_hand)))
        return dict(total=len(rows),rows=rows)

    def changes(self):
        """The latest changes. Everything saved in one step counts as one change."""
        keys = set(self.scope()) if self.view != "everything" else None
        names = {a:r["name"] for a,r in people.links(self.db,self.tenant).items()} | {"autopilot":"Autopilot"}
        items, steps = self.state["item"], {}
        def step(row, kind, verb, ref, name, reason):
            at = steps.setdefault((row["recorded_at"],row["actor"],kind,verb),
                                  dict(at=row["recorded_at"],by=names.get(row["actor"]),you=row["actor"] == self.user.subject,
                                       kind=kind,verb=verb,count=0,id=ref,name=name,reason=(reason or "")[:200]))
            at["count"] += 1
        for r in self.db.execute("""SELECT kind,ref,body,actor,recorded_at,NOT EXISTS (SELECT 1 FROM inventory_revision b
                WHERE b.tenant=a.tenant AND b.kind=a.kind AND b.ref=a.ref AND b.revision<a.revision) AS first
            FROM inventory_revision a WHERE tenant=%s AND kind IN ('item','relation') ORDER BY revision DESC LIMIT 400""",(self.tenant,)):
            body = r["body"]
            if r["kind"] == "item":
                if keys is None or r["ref"] in keys:
                    gone = body.get("life",{}).get("state") == "retired"
                    step(r,"item","added" if r["first"] else "retired" if gone else "changed",r["ref"],body["name"],body.get("reason"))
            elif body.get("subject") in items and (keys is None or {body["subject"],body.get("target")} & keys):
                step(r,"relation","added" if r["first"] else "changed" if body.get("active",True) else "removed",
                     body["subject"],items[body["subject"]]["name"],body.get("reason"))
        for r in self.db.execute("""SELECT article,revision,title,status,links,steward,scope,author AS actor,recorded_at,note
            FROM knowledge_revision WHERE tenant=%s ORDER BY recorded_at DESC LIMIT 100""",(self.tenant,)):
            near = keys is None or any(l["kind"] == "item" and l["ref"] in keys for l in r["links"])
            own = self.view == "mine" and self.mine(self.steward(r)) is not None
            if (near or own) and (r["status"] != "draft" or self.boss):
                step(r,"article",{"draft":"drafted","published":"published","archived":"archived"}[r["status"]],str(r["article"]),r["title"],r["note"])
        rows = sorted(steps.values(),key=lambda s:s["at"],reverse=True)
        return cut(rows,10)


def register_overview(app, identity, connect):
    @app.get("/overview.js")
    def script(user=Depends(identity)):
        return FileResponse("overview.js",media_type="text/javascript")

    @app.get("/overview")
    def overview(view:Literal["mine","everything","services"]="mine",user=Depends(identity)):
        with connect() as db:
            page = Page(db,user,view)
            result = dict(view=view,manager=page.boss,empty=not page.state["item"] and not page.articles,**page.to_ask())
            for name in ("for_you","look_after","attention","sources","changes"):
                try:
                    # One failed block does not take the others with it.
                    with db.transaction():
                        result[name] = getattr(page,name)()
                except Exception as exc:
                    log.error("Overview block %s failed: %s",name,type(exc).__name__)
                    result[name] = dict(failed=True)
        return result
