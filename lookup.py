"""How long does a device still get updates? An assistant looks it up, a person confirms.

The assistant gets maker and model, nothing else. How sure an answer is follows from the page it names and from the
model on that page, never from what the assistant says about itself. Rooksaga does not open the page."""
import re
from datetime import date, timedelta
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import clock
import owned
from catalogue import called, chosen, fold, made
from core.rights import manager

STATUS = {"full":"All updates","security":"Security updates only","ended":"No more updates"}
NOTHING = {"not found":"Nothing reliable was found.","ask a person":"The maker does not want programs to read the page. Please open it yourself."}
# Collections that name their sources. They are good, but they are not the maker.
LISTS = {"endoflife.date"}
SURE = {"maker":"Confirmed by the maker","likely":"Likely","open":"Not known"}
MOST_OPEN = 200
FRESH = timedelta(days=30)
# An assistant looks again a month before a person would be asked.
AGAIN = owned.UNCONFIRMED-timedelta(days=30)


def refuse(status, text):
    raise HTTPException(status,text)


def words(text):
    return [fold(w) for w in re.split(r"[\s,;/()]+",text) if fold(w)]


def same_model(a, b):
    return bool(fold(a)) and fold(a) == fold(b)


def line_of(model, named):
    """The page names the line this model belongs to, or lists the model among others."""
    m, n = words(model), words(named)
    return bool(m and n) and (m[:len(n)] == n or fold(model) in n or any(n[i:i+len(m)] == m for i in range(len(n))))


def host_of(link):
    try:
        parts = urlsplit(link)
        return (parts.hostname or "").rstrip(".") if parts.scheme == "https" and not parts.username and parts.port in (None,443) else ""
    except ValueError:
        return ""


def belongs(host, sites):
    return any(host == s or host.endswith("."+s) for s in sites)


def sites(db, tenant):
    """Per maker the addresses people know."""
    found = {}
    for r in db.execute("SELECT DISTINCT ON (maker,host) maker,host,active FROM maker_site WHERE tenant=%s ORDER BY maker,host,id DESC",(tenant,)):
        if r["active"]:
            found.setdefault(made(r["maker"]),set()).add(r["host"])
    return found


def sure(row, known):
    """maker, likely or open, and why. Computed when somebody looks, so a newly known address counts at once."""
    b = row["found"]
    if not b or b["status"] in NOTHING:
        return "open", NOTHING[b["status"]] if b else ""
    host, mine = host_of(b["link"]), known.get(made(row["maker"]),set())
    if belongs(host,mine):
        if same_model(row["model"],b["named"]):
            return "maker", "A page of the maker names exactly this model."
        if line_of(row["model"],b["named"]):
            return "likely", f"A page of the maker names “{b['named']}”, not exactly this model."
        return "open", f"The page is about “{b['named']}”. That is another model."
    if belongs(host,LISTS):
        if same_model(row["model"],b["named"]) or line_of(row["model"],b["named"]):
            return "likely", "A public collection says so, not the maker."
        return "open", f"The page is about “{b['named']}”. That is another model."
    return "open", f"Nobody knows {host} as a page of {row['maker']} yet."


def read(db, tenant):
    """Every question with its last state. Finished ones stay readable."""
    rows, choices = {}, chosen(db,tenant)
    for r in db.execute("""SELECT l.*,e.action,e.body,e.actor,e.id AS seen,e.recorded_at AS changed FROM lookup l
            LEFT JOIN LATERAL (SELECT * FROM lookup_event WHERE lookup=l.id ORDER BY id DESC LIMIT 1) e ON true
            WHERE l.tenant=%s ORDER BY l.recorded_at,l.id""",(tenant,)):
        rows[str(r["id"])] = dict(id=str(r["id"]),maker=r["maker"],model=called(choices,r["maker"],r["model"]),asked_by=r["asked_by"],since=r["recorded_at"],seen=r["seen"] or 0,
                                  action=r["action"],found=r["body"] if r["action"] == "found" else None,by=r["actor"],changed=r["changed"],
                                  open=r["action"] in (None,"found"))
    return rows


def key_of(r):
    return made(r["maker"]), fold(r.get("called") or r["model"])


def devices(everything):
    """Devices in use or in stock, by maker and model."""
    found = {}
    for k,r in everything.items():
        if r["type"] == "asset" and r["state"] not in owned.GONE and all(key_of(r)):
            found.setdefault(key_of(r),[]).append((k,r))
    return found


def waiting_for(rows, group, today):
    """Models nobody looked up yet: not known, and no open or refused question about them."""
    settled = {key_of(r) for r in rows.values() if r["open"] or r["action"] == "rejected"}
    return {k:v for k,v in group.items() if k not in settled and any(not r["updates"] for _,r in v)}


def again(rows, group, today):
    """Models an assistant found once. It looks again before a person is asked."""
    last = {}
    for r in rows.values():
        last[key_of(r)] = r
    return [v[0][1] for k,v in group.items() if last.get(k,{}).get("action") == "confirmed"
            and any(r["updates"] in ("full","security") and today-owned.day(r["updates_checked"]) >= AGAIN for _,r in v)]


def ask(db, tenant, actor, maker, model):
    db.execute("INSERT INTO lookup(id,tenant,maker,model,asked_by) VALUES (%s,%s,%s,%s,%s)",(uuid4(),tenant,maker,model,actor))


def lock(db, tenant):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('owned'))",(tenant,))


def day_of(db):
    return db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]


def for_agent(connect, c):
    """Open questions. Maker, model and the known addresses leave, nothing about the devices themselves."""
    with connect() as db:
        lock(db,c.tenant)
        rows, group = read(db,c.tenant), devices(owned.records(db,c.tenant))
        for r in again(rows,group,day_of(db)):
            ask(db,c.tenant,"rooksaga",r["maker"],r["called"])
        rows, known = read(db,c.tenant), sites(db,c.tenant)
        wanted = [r for r in rows.values() if r["open"] and not r["found"] and key_of(r) in group]
        return dict(questions=[dict(id=r["id"],maker=r["maker"],model=r["model"],pages_of_the_maker=sorted(known.get(made(r["maker"]),()))) for r in wanted[:20]],
                    more=max(len(wanted)-20,0),answers=[*STATUS,*NOTHING],
                    rules="Look for a page of the maker that names exactly this model. If a site asks programs not to read it, do not read it and answer “ask a person” with the link. "
                          "Shops and forums are no evidence. If sources disagree or you are not sure, answer “not found” and say what you saw.")


class Found(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    status: Literal[(*STATUS,*NOTHING)]
    link: str = owned.Link
    named: str = Field(default="",max_length=200,pattern=r"^[^\x00-\x1f]*$")
    until: date | None = None
    looked_on: date
    note: str = Field(default="",max_length=600,pattern=r"^[^\x00]*$")


def answer(connect, c, key, f):
    from core.proposals import actor
    with connect() as db:
        lock(db,c.tenant)
        row = read(db,c.tenant).get(str(key))
        if not row or not row["open"]:
            refuse(404,"There is no open question with this ID.")
        if row["found"]:
            refuse(409,"This question has an answer already. A person decides about it.")
        today = day_of(db)
        if not today-FRESH <= f.looked_on <= today:
            refuse(422,"Give the day you looked at the page. It must be within the last 30 days.")
        if f.status in STATUS and not (host_of(f.link) and f.named):
            refuse(422,"Give the https link of the page and the model exactly as it is written there.")
        if f.status == "ask a person" and not host_of(f.link):
            refuse(422,"Give the https link that a person should open.")
        if f.status == "not found" and not f.note:
            refuse(422,"Say what you saw, so nobody has to start again.")
        if f.until and (f.status not in STATUS or f.status == "ended" and f.until > today or not date(1990,1,1) <= f.until <= date(today.year+40,1,1)):
            refuse(422,"The date does not fit the answer. Without a date on the page, leave it out.")
        body = f.model_dump(mode="json")
        db.execute("INSERT INTO lookup_event(lookup,action,body,actor) VALUES (%s,'found',%s,%s)",(key,Jsonb(body),actor(c.agent)))
        level, why = sure(row | dict(found=body),sites(db,c.tenant))
        return dict(status="waiting" if level != "open" else "noted",how_sure=SURE[level],because=why,note="Nothing changed yet. A person confirms.")


def for_people(db, tenant):
    rows, group, known, today = read(db,tenant), devices(owned.records(db,tenant)), sites(db,tenant), day_of(db)
    result = []
    for r in rows.values():
        if not r["open"] or key_of(r) not in group:
            continue
        level, why = sure(r,known)
        b, mine = r["found"], group[key_of(r)]
        host = host_of(b["link"]) if b else ""
        # One small question can make this answer count: is it a page of the maker?
        site = host if level == "open" and b and b["status"] in STATUS and host and not belongs(host,known.get(made(r["maker"]),set()) | LISTS) \
            and (same_model(r["model"],b["named"]) or line_of(r["model"],b["named"])) else ""
        now = {(x["updates"],x["updates_until"]) for _,x in mine}
        result.append(dict(id=r["id"],seen=r["seen"],maker=r["maker"],model=r["model"],since=r["since"],answered=bool(b),level=level if b else "",sure=SURE[level] if b else "",
                           why=why,site=site,found=b,by=r["by"] if b else None,devices=[dict(record=k,name=x["name"]) for k,x in mine],
                           same=bool(b) and now == {(b["status"],b["until"])},differs=bool(b) and any(x and x != b["status"] for x,_ in now)))
    return result, waiting_for(rows,group,today)


def ready(rows):
    """What a person can decide with one look. The rest is only information."""
    return [r for r in rows if r["answered"] and (r["level"] in ("maker","likely") or r["site"])]


def waiting(db, tenant, state):
    """One task for all answers that a person can decide now."""
    if answers := ready(for_people(db,tenant)[0]):
        n = len(answers)
        yield dict(key="lookup",version=max(r["seen"] for r in answers),title="How long devices get updates",count=n,page="Assets",full=True,stays=True,
                   ask=f"An assistant found {'an answer' if n == 1 else f'{n} answers'}. One look each is enough.",
                   since=clock.day_of(min(r["since"] for r in answers)),why="Only an administrator changes assets")


class Ask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset: UUID | None = None


class Decide(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    chosen: dict[UUID,int] = Field(min_length=1,max_length=200)
    outcome: Literal["confirmed","rejected","withdrawn"]
    reason: str = Field(default="",max_length=500,pattern=r"^[^\x00]*$")


class Site(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    maker: str = Field(min_length=1,max_length=200)
    host: str = Field(min_length=4,max_length=253,pattern=r"^([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,61}[a-z0-9]$")
    active: bool = True


def register_lookup(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        return user

    @app.get("/lookup.js")
    def script(user=Depends(identity)):
        return FileResponse("lookup.js",media_type="text/javascript")

    @app.get("/lookups")
    def show(user=Depends(administrator)):
        from core.callers import active_agents, allowed
        with connect() as db:
            rows, missing = for_people(db,user.tenant)
            helpers = any("maintain" == allowed(db,user.tenant,a) for a in active_agents(db,user.tenant))
            known = sites(db,user.tenant)
        names = {made(r["maker"]):r["maker"] for r in rows}
        return dict(rows=rows,missing=len(missing),helpers=helpers,sites=[dict(maker=names.get(m,m),host=h) for m,v in sorted(known.items()) for h in sorted(v)])

    @app.post("/lookups")
    def start(a:Ask,user=Depends(administrator)):
        """For one device, or for every model of which nobody knows it."""
        with connect() as db:
            lock(db,user.tenant)
            everything, rows = owned.records(db,user.tenant), read(db,user.tenant)
            group = devices(everything)
            if a.asset:
                one = everything.get(str(a.asset))
                if not one or one["type"] != "asset" or key_of(one) not in group:
                    refuse(422,"Enter the maker and the exact model first. Nothing else is needed.")
                if any(r["open"] and key_of(r) == key_of(one) for r in rows.values()):
                    refuse(409,"Somebody asked this already.")
                wanted = [one]
            else:
                wanted = [v[0][1] for v in waiting_for(rows,group,day_of(db)).values()]
            free = MOST_OPEN-sum(r["open"] for r in rows.values())
            if len(wanted) > free:
                refuse(422,"Too many questions are open. Decide about the answers first.")
            for r in wanted:
                ask(db,user.tenant,user.subject,r["maker"],r["called"])
        return dict(asked=len(wanted))

    @app.post("/lookups/decide")
    def decide(d:Decide,user=Depends(administrator)):
        """Confirming saves the answer on every device of this model. Several at once only if the maker says so."""
        with connect() as db:
            lock(db,user.tenant)
            rows, known, everything = read(db,user.tenant), sites(db,user.tenant), owned.records(db,user.tenant)
            group, changed = devices(everything), 0
            if d.outcome == "rejected" and not d.reason:
                refuse(422,"Say what is wrong with it.")
            for key,seen in d.chosen.items():
                row = rows.get(str(key))
                if not row or not row["open"] or row["seen"] != seen:
                    refuse(409,"This changed meanwhile. Reload before deciding.")
                if d.outcome == "confirmed":
                    level = sure(row,known)[0]
                    if level == "open" or level != "maker" and len(d.chosen) > 1:
                        refuse(422,"This is not sure enough. Look at it on its own.")
                    b = row["found"]
                    for record,r in group.get(key_of(row),[]):
                        owned.updated(db,user.tenant,user.subject,record,r,dict(updates=b["status"],updates_until=b["until"],updates_from=b["link"],updates_checked=b["looked_on"]))
                        changed += 1
                db.execute("INSERT INTO lookup_event(lookup,action,body,actor) VALUES (%s,%s,%s,%s)",(key,d.outcome,Jsonb(dict(reason=d.reason,answer=row["found"])),user.subject))
        return dict(devices=changed)

    @app.post("/lookups/sites")
    def site(s:Site,user=Depends(administrator)):
        """A person says which addresses belong to a maker."""
        with connect() as db:
            lock(db,user.tenant)
            if (s.host in sites(db,user.tenant).get(made(s.maker),())) == s.active:
                refuse(409,"This is known already.")
            db.execute("INSERT INTO maker_site(tenant,maker,host,active,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,made(s.maker),s.host,s.active,user.subject))
        return dict(saved=True)
