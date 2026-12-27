"""What tools say about backups: the copies that a server holds, the jobs that should make them, and the runs that did or did not.

Everything is asked once an hour, and only the last answer is kept. A copy belongs to a CI only if its number and its name fit
exactly one, or if a person said so."""
from datetime import datetime, timedelta, timezone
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
RUNS = "runs.read", "copy_run_seen", "runs", lambda app,settings,before:app.runs(settings,before)
ALL = COPIES, JOBS, RUNS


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
    return sum(refresh(connect,tenant,what=w) for w in ALL) if tenant else 0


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

    def last(self, key):
        c = self.newest(key)
        return c and dict(at=c["last"],count=c["count"],checked=c["checked"] and dict(c["checked"],newest=datetime.fromisoformat(c["checked"]["copy"]) == c["last"]),server=c["server"]["title"],item=c["server"]["item"],read_at=c["server"]["read_at"],problem=c["server"]["problem"])
