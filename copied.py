"""Copies that a backup server really holds, beside the plans that a person wrote down.

A copy belongs to a CI only if its number and its name fit exactly one, or if a person said so. How old it may be comes from
the plan. Its age is counted up to the moment the server answered, so a server that rests at night makes no copy late."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import logging
import os
import re
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from integrations import current
from inventory import retired
from reconcile import signals

log = logging.getLogger("rooksaga.copied")
AGAIN, QUIET = timedelta(minutes=55), timedelta(hours=48)
SILENT = "It did not answer."
# A job does not always start at the same minute, and it takes its time.
LATE = lambda hours:timedelta(hours=hours+max(6,hours//4))


def span(hours):
    n, word = (hours//24,"day") if hours >= 48 or hours == 24 else (hours,"hour")
    return f"{n} {word}{'' if n == 1 else 's'}"


def often(hours):
    return "every "+re.sub("^1 ","",span(hours))


def old(server, copy):
    return span(max(1,int((server["read_at"]-copy["last"]).total_seconds()//3600)))


def read_copies(app, settings, before):
    rows, closed = app.copies(settings)
    # A place that is closed for a while keeps what it said before. Its copies are not gone.
    return rows+[r for r in before if r["store"].split("/")[0] in closed]


# What an app can be asked every hour: its capability, the table and the column for the last answer, and how it is asked.
COPIES = "copies.read", "copy_seen", "copies", read_copies
JOBS = "jobs.read", "copy_job_seen", "jobs", lambda app,settings,before:app.jobs(settings)


def sources(what=COPIES):
    """Apps that can name copies or jobs. Each says so in its manifest."""
    from integrations import REGISTRY
    return {k:a for k,a in REGISTRY.items() if what[0] in a.manifest.get("capabilities",())}


def servers(db, tenant, what=COPIES):
    return [dict(source=k,app=a,connection=n,settings=c,title=a.manifest["name"]+" · "+n) for k,a in sources(what).items() if current(db,tenant,k)["enabled"] for n,c in a.connections().items()]


def refresh(connect, tenant, force=False, what=COPIES):
    """Once an hour. No transaction is open while a server is asked."""
    _, table, column, read = what
    now, asked = datetime.now(timezone.utc), 0
    with connect() as db:
        known = {(r["source"],r["connection"]):r for r in db.execute(f"SELECT * FROM {table} WHERE tenant=%s",(tenant,)).fetchall()}
        due = [s for s in servers(db,tenant,what) if not s["settings"].get("paused") and (force or not (r := known.get((s["source"],s["connection"]))) or now-r["asked_at"] >= AGAIN)]
    for s in due:
        before = known.get((s["source"],s["connection"])) or {column:[],"read_at":None}
        try:
            rows, read_at, problem = read(s["app"],s["settings"],before[column]), now, ""
        except Exception as exc:
            from apps.saved import Told
            # Only the kind of failure, or a sentence that the app wrote for a person. Anything else can repeat an address.
            log.warning("%s not read: %s",column.capitalize(),type(exc).__name__)
            rows, read_at, problem = before[column], before["read_at"], str(exc) if isinstance(exc,Told) else SILENT
        asked += 1
        with connect() as db:
            db.execute(f"""INSERT INTO {table}(tenant,source,connection,{column},read_at,asked_at,problem) VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (tenant,source,connection) DO UPDATE SET {column}=EXCLUDED.{column},read_at=EXCLUDED.read_at,asked_at=EXCLUDED.asked_at,problem=EXCLUDED.problem""",
                (tenant,s["source"],s["connection"],Jsonb(rows),read_at,now,problem))
    return asked


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return sum(refresh(connect,tenant,what=w) for w in (COPIES,JOBS)) if tenant else 0


def words(value):
    return set(re.split(r"[\s,;()]+",value.casefold()))-{""}


class Seen:
    """What the servers said last, for one state of the inventory. Nothing here asks a server."""
    def __init__(self, db, tenant, state):
        self.state, self.by, self.open, self.servers = state, {}, [], []
        told = {(r["source"],r["connection"]):r for r in db.execute("SELECT * FROM copy_seen WHERE tenant=%s",(tenant,)).fetchall()}
        said = {(r["source"],r["connection"],r["copy"]):r["item"] for r in db.execute("""SELECT DISTINCT ON (source,connection,copy) * FROM copy_choice
            WHERE tenant=%s ORDER BY source,connection,copy,id DESC""",(tenant,)).fetchall()}
        rows = [(s,told[s["source"],s["connection"]]) for s in servers(db,tenant) if (s["source"],s["connection"]) in told]
        self.read_names()
        for s,r in rows:
            at = s["source"], s["connection"]
            host = urlsplit(s["settings"]["endpoint"]).hostname or ""
            own = said.get((*at,""))
            server = dict(source=at[0],connection=at[1],title=s["title"],item=own if own in state["item"] else self.only(self.named(host)),read_at=r["read_at"],asked_at=r["asked_at"],problem=r["problem"],
                          paused=bool(s["settings"].get("paused")),count=len(r["copies"]))
            self.servers.append(server)
            for c in r["copies"]:
                c, chosen = dict(c,last=datetime.fromisoformat(c["last"]),server=server), said.get((*at,c["copy"]))
                item = chosen if chosen in state["item"] else None if chosen == "" else self.only(self.fits(c))
                if item:
                    self.by.setdefault(item,[]).append(c)
                elif chosen is None or chosen:
                    self.open.append(dict(c,maybe=self.only(self.numbers.get((c["guest_type"],c["number"]),set()))))

    def read_names(self):
        self.numbers, self.guests, self.names = {}, {}, {}
        linked = {}
        for ref,link in self.state["link"].items():
            # What nobody needed has an answer, but no CI and sometimes no record either.
            if link.get("target") and ref in self.state["source"]:
                linked.setdefault(link["target"],[]).append(self.state["source"][ref])
        for key,item in self.state["item"].items():
            own = [(item["name"],item["fields"]),*((s["name"],s["fields"]) for s in linked.get(key,()))]
            called = {n.casefold() for n in (item["name"],*item.get("known_as",()),*(s["name"] for s in linked.get(key,())),*(f.get("guest_name") for _,f in own)) if n}
            for _,f in own:
                if f.get("vmid"):
                    self.numbers.setdefault((f.get("guest_type") or "",str(f["vmid"])),set()).add(key)
            self.guests[key] = called
            for kind,value in set().union(*(signals(n,f) for n,f in own)):
                self.names.setdefault((kind,str(value)),set()).add(key)

    def named(self, name):
        """CIs with this name or address. The full name counts before its first part."""
        signs = {(k,str(v)) for k,v in signals(name,{})}
        for kind in ("IP address","name or hostname","short hostname"):
            if found := set().union(*(self.names.get(s,()) for s in signs if s[0] == kind)):
                return found
        return set()

    def fits(self, c):
        if not c["number"]:
            return self.named(c["name"])
        return {k for k in self.numbers.get((c["guest_type"],c["number"]),()) if any(n == c["name"].casefold() or n in words(c["name"]) for n in self.guests[k])}

    def only(self, keys):
        """The one that is in use, else the one that was retired. Two are none."""
        use = [k for k in keys if not retired(self.state,k)]
        return use[0] if len(use) == 1 else next(iter(keys)) if not use and len(keys) == 1 else None

    def newest(self, key):
        return max(self.by.get(key,()),key=lambda c:c["last"],default=None)

    def about(self, key, plans):
        """What stands out about the copies of a CI: (what, text, server). plans: those that copy it, each with its server."""
        found, planned = [], set()
        for p in plans:
            for s in self.servers:
                # An export or a database is no copy of the machine, also if it lies on the same server.
                if s["item"] != p["store"] or not s["read_at"] or p["what"] in ("export","database"):
                    continue
                planned.add(id(s))
                mine = max((c for c in self.by.get(key,()) if c["server"] is s),key=lambda c:c["last"],default=None)
                # A new plan first gets the time to make a copy.
                if not mine and s["read_at"]-p["recorded_at"] > LATE(p["hours"]):
                    found.append(("none",f"The plan says {often(p['hours'])}, but {s['title']} holds no copy of it.",s))
                elif mine and s["read_at"]-mine["last"] > LATE(p["hours"]):
                    found.append(("late",f"The last copy is {old(s,mine)} old. The plan says {often(p['hours'])}.",s))
        for s in self.servers:
            mine = max((c for c in self.by.get(key,()) if c["server"] is s),key=lambda c:c["last"],default=None)
            if mine and id(s) not in planned and mine["every"] and s["read_at"]-mine["last"] > 2*LATE(mine["every"]):
                found.append(("late",f"The last copy is {old(s,mine)} old. Before, one was made {often(mine['every'])}.",s))
            if mine and (bad := next((c for c in self.by[key] if c["server"] is s and c["checked"] and not c["checked"]["worked"]),None)):
                found.append(("broken",f"{s['title']} checked the copy from {bad['checked']['copy'][:10]}, and it is damaged.",s))
        return found

    def last(self, key):
        c = self.newest(key)
        return c and dict(at=c["last"],count=c["count"],checked=c["checked"] and dict(c["checked"],newest=datetime.fromisoformat(c["checked"]["copy"]) == c["last"]),server=c["server"]["title"],item=c["server"]["item"],read_at=c["server"]["read_at"],problem=c["server"]["problem"])

    def suggested(self, copies, busy=()):
        """busy: machines that a backup job covers or leaves out, so the job is confirmed instead. Plans that nobody wrote down yet, from the copies that are made: one for a whole host if several of its machines are copied."""
        result = []
        for s in self.servers:
            groups = {}
            for key,rows in self.by.items():
                mine = [c for c in rows if c["server"] is s and c["number"] and c["every"]]
                if mine and key not in busy and s["item"] and copies.usable(key) and s["item"] != key and not any(p["store"] == s["item"] for p in copies.direct.get(key,())):
                    host = next((h for h,on in copies.on.items() if key in on),"")
                    groups.setdefault(host,{})[key] = max(mine,key=lambda c:c["last"])["every"]
            for host,found in groups.items():
                hours = Counter(min((1,12,24,168,720),key=lambda h:abs(h-n)) for n in found.values()).most_common(1)[0][0]
                whole = bool(host) and len(found) > 1 and not copies.on[host] & set(busy) and not any(p["group"] and p["target"] == host and p["store"] == s["item"] for p in copies.plans.values())
                more = dict(what="machine",store=s["item"],hours=hours,every=span(hours),server=s["title"])
                if whole:
                    rest = [k for k in copies.on[host] if copies.usable(k) and k not in found]
                    result.append(dict(more,target=host,group=True,count=len(found),exceptions=[dict(item=k,reason=f"{s['title']} holds no copy of it") for k in rest]))
                else:
                    result += [dict(more,target=k,group=False,count=1,exceptions=[]) for k in found]
        return sorted(result,key=lambda r:(-r["count"],copies.name(r["target"]).casefold()))


def tasks(seen, copies):
    """One task for each server, however many machines it is about: (key, version, title, ask, since, server)."""
    found = {}
    for key in {*copies.direct,*seen.by}:
        # Whoever decided that it goes without needs no word about an old copy.
        if copies.usable(key) and not copies.without(key):
            for what,_,s in seen.about(key,copies.direct.get(key,())):
                found.setdefault((s["source"],s["connection"]),(s,{}))[1].setdefault(what,set()).add(key)
    for (source,connection),(s,rows) in found.items():
        say = {"none":"no copy of ","late":"only an old copy of ","broken":"a damaged copy of "}
        text = [say[w]+(copies.name(next(iter(rows[w]))) if len(rows[w]) == 1 else f"{len(rows[w])} machines") for w in say if w in rows]
        yield (f"copied:{source}:{connection}",sha256(repr(sorted((w,sorted(k)) for w,k in rows.items())).encode()).hexdigest()[:32],"Backups that did not happen" if set(rows) != {"broken"} else "Backups that are damaged",
               s["title"]+" holds "+" and ".join(text)+".",s["read_at"],s)
    now = datetime.now(timezone.utc)
    for s in seen.servers:
        if s["problem"] and not s["paused"] and s["read_at"] and now-s["read_at"] > QUIET:
            yield (f"copied:quiet:{s['source']}:{s['connection']}",s["read_at"].isoformat(),"Nobody knows about new backups",f"{s['title']} did not answer since {s['read_at'].date()}. Look whether it runs.",s["read_at"],s)
