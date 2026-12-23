"""Personal access: the assistants a person connected for themselves, and what the person leaves them.

An assistant of a person sees what the person sees and suggests in their name. It never gives a right. It saves nothing,
except what its person accepts in a talk, if an administrator left exactly this one that much (proposals.settle).
An administrator allows this and says how long a connection lasts. The way in is a personal key from the profile. Once
an access provider is set up for assistants it takes both: the sign-in there says who the person is, the key says which
assistant asks. The person can narrow each one. Nothing here can widen it."""
from datetime import datetime, timedelta, timezone
import json
import os
import re
import secrets
import time
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from auth import Principal, role

PREFIX = "omp_"
# Where the key goes when the sign-in needs the usual place.
HEADER = "X-Rooksaga-Key"
ORDER = ("off","read","suggest","accept")
UNNAMED = "Unnamed program"
MOST = 20
KEYS = 10
# How long a connection can last, in days. After that the person connects again.
DAYS = (7,30,90,180,365)
USUAL = 30


def allowed(settings):
    return bool(settings) and settings.get("personal") == "on"


def days(settings):
    given = (settings or {}).get("personal_days")
    return given if given in DAYS else USUAL


# A new key can be looked at again for ten minutes. Until then it stays in the memory of this process and nowhere else:
# not in the database, not in a backup, and gone after a restart.
AGAIN = 10*60
_new = {}


def remember(tenant, account, key, token, kind):
    forget()
    _new[key] = dict(tenant=tenant,account=account,token=token,kind=kind,ends=time.monotonic()+AGAIN,until=datetime.now(timezone.utc)+timedelta(seconds=AGAIN))


def forget(key=None):
    now = time.monotonic()
    for k in [k for k,r in list(_new.items()) if k == key or r["ends"] <= now]:
        _new.pop(k,None)


def still_shown(tenant, account, key):
    """The new key, only for the person who created it and only within the ten minutes."""
    forget()
    row = _new.get(key)
    return row if row and (row["tenant"],row["account"]) == (tenant,account) else None


class KeyMissing(Exception):
    """Signed in, but without a valid key of the same person. Only somebody who signed in ever reads this."""
    TEXT = f"You are signed in, but the personal key is missing, has ended or belongs to somebody else. Send it in the header {HEADER}. You create one under Personal access in your profile."


def pair(settings):
    """Whether it takes both, the key and the sign-in at the access provider."""
    from agents import same_provider
    return bool(settings) and bool(settings.get("client_id")) and same_provider(settings.get("issuer"))


def alone(settings):
    """Whether an administrator also lets assistants in that sign in but cannot send a key."""
    return bool(settings) and settings.get("personal_alone") == "on"


def direct(settings):
    """Whether an assistant can connect with only the address (connecting.py). An older setup with a client ID stays as it is."""
    from mcp_server import origin
    return allowed(settings) and bool(origin()) and not settings.get("client_id")


def program(agent):
    """What a program calls itself, without version and details. Only a label: any program can claim any name."""
    name = re.match(r"[A-Za-z][A-Za-z0-9 ._-]{0,39}(?=/|$)",str(agent or ""))
    return UNNAMED if not name or name[0].casefold() == "mozilla" else name[0].strip()


def actor(account):
    """Who made a suggestion: the assistant of this account, not the person."""
    return "assistant:"+account


def caller(account):
    return "person:"+account


def lock(db, tenant, account):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(tenant,"assistants:"+account))


def chosen(db, tenant, account):
    return {(r["way"],r["program"]):r for r in db.execute("""SELECT DISTINCT ON (way,program) id AS revision,way,program,state,since
        FROM personal_access WHERE tenant=%s AND account=%s ORDER BY way,program,id DESC""",(tenant,account))}


def smaller(said, way, name):
    """The smaller of what the person said about this one and about all of them."""
    every, own = (said[k]["state"] if k in said else "suggest" for k in (("",""),(way,name)))
    # "Suggest" for all of them is what new ones get. It takes nothing from one that was left more on purpose.
    return own if every == "suggest" else min(every,own,key=ORDER.index)


def signed_in(db, tenant, account, name, last):
    """What an assistant that signed in at the provider may do now, or None. Its first visit begins the connection."""
    said = chosen(db,tenant,account)
    if ("provider",name) not in said:
        lock(db,tenant,account)
        said = chosen(db,tenant,account)
        if ("provider",name) not in said and said.get(("",""),{}).get("state") != "off":
            if sum(way == "provider" for way,_ in said) >= MOST:
                return None
            db.execute("INSERT INTO personal_access(tenant,account,way,program,state) VALUES (%s,%s,'provider',%s,'suggest')",(tenant,account,name))
    row = said.get(("provider",name))
    if row and row["since"]+timedelta(days=last) <= db.execute("SELECT now() AS at").fetchone()["at"]:
        return None
    left = smaller(said,"provider",name)
    return None if left == "off" else left


# Without days a key has no end of its own: next to it a person signs in, and that sign-in runs out at the access provider.
# A connection that was made by signing in here (connecting.py) has an end always, because Rooksaga itself renews it.
KEY_ROWS = """SELECT r.*,COALESCE(r.until<=now(),false) AS over FROM (
        SELECT k.id,k.tenant,k.account,k.name,k.program,k.client,k.asks,k.key_hash,
            CASE WHEN l.last IS NOT NULL THEN LEAST(k.expires_at,k.recorded_at+make_interval(days=>l.last)) END AS until
        FROM personal_key k CROSS JOIN LATERAL (SELECT CASE WHEN k.client IS NULL THEN %(days)s::int ELSE %(last)s::int END AS last) l
        WHERE k.tenant=%(tenant)s AND NOT EXISTS (SELECT 1 FROM personal_key_end e WHERE e.key=k.id)) r WHERE true """


def key_days(settings):
    """How long a key lasts, or None. When it takes both, renewing the sign-in is enough, and the key stays as it is."""
    return None if pair(settings) else days(settings)


def keys(db, tenant, settings, account=None):
    """Keys that nobody ended. A shorter validity counts for them at once, a longer one never extends them."""
    return db.execute(KEY_ROWS+("AND r.account=%(account)s " if account else "")+"ORDER BY r.id DESC LIMIT 500",
                      dict(tenant=tenant,days=key_days(settings),last=days(settings),account=account)).fetchall()


def end_keys(db, tenant, account, by, name=None):
    return db.execute("""INSERT INTO personal_key_end(key,actor) SELECT k.id,%(by)s FROM personal_key k WHERE k.tenant=%(tenant)s AND k.account=%(account)s
        AND (%(name)s::text IS NULL OR k.program=%(name)s) AND NOT EXISTS (SELECT 1 FROM personal_key_end e WHERE e.key=k.id) ON CONFLICT DO NOTHING""",
        dict(by=by,tenant=tenant,account=account,name=name)).rowcount


def person_now(db, tenant, account, name):
    """The person behind a key with their role of this moment, or None. With an access provider it is the role of the last sign-in."""
    from agents import accounts, connected_provider
    from articles import directory
    from groups import HIGHEST, latest_roles
    from people import links
    from shared_graph import alias
    if os.getenv("AUTH_PLUGIN","basic") == "oidc":
        row = latest_roles(db,tenant).get(account) if account.startswith(connected_provider()+"#") else None
    else:
        row = json.loads(os.getenv("ACCOUNTS") or "{}").get(account)
        row = row if row and row.get("tenant") == tenant else None
    user = Principal(tenant,account,name,row and row.get("role"))
    if role(user) not in HIGHEST or alias(user) is not None or accounts(db,tenant).get(account,{}).get("agent"):
        return None
    link = links(db,tenant).get(account)
    entry = link and link["state"] == "linked" and directory(db,tenant).get(str(link["person"]))
    return None if entry and not entry["active"] else Principal(tenant,account,name,role(user))


def with_key(db, tenant, account, token, settings):
    """Which assistant asks for somebody who signed in, and what it may do. A key of somebody else is worth nothing."""
    from agents import digest
    row = db.execute(KEY_ROWS+"AND r.key_hash=%(hash)s",dict(tenant=tenant,days=key_days(settings),last=days(settings),hash=digest(token))).fetchone() if token.startswith(PREFIX) and len(token) < 200 else None
    if not row or row["over"] or row["account"] != account or not person_now(db,tenant,account,row["name"]):
        raise KeyMissing()
    return row["program"], smaller(chosen(db,tenant,account),"key",row["program"])


def as_caller(db, row):
    """The assistant behind a key, with what its person has at this moment, or None."""
    from agents import Caller, tenant
    from reading import audience
    user = person_now(db,tenant(),row["account"],row["name"]) if not row["over"] else None
    left = user and smaller(chosen(db,tenant(),user.subject),"key",row["program"])
    if not user or left == "off":
        return None
    guest = user.role == "guest"
    return Caller(tenant(),caller(user.subject),user.display_name,"key","guest" if guest else "personal",True,
                  audience=tuple(audience(db,user)) if guest else (),subject=user.subject,role=user.role,program=row["program"],limited=left == "read",accepts=left == "accept")


def by_key(connect, token, settings):
    """The assistant that shows a personal key, as a Caller, or None. Not enough once the sign-in is set up too."""
    from agents import digest, tenant
    if not allowed(settings) or pair(settings):
        return None
    with connect() as db:
        row = db.execute(KEY_ROWS+"AND r.key_hash=%(hash)s",dict(tenant=tenant(),days=key_days(settings),last=days(settings),hash=digest(token))).fetchone()
        return as_caller(db,row) if row else None


def may_connect(db, user, settings, name):
    """Refuses with the reason when this person cannot connect one more assistant. One under the same name is replaced."""
    if not person_now(db,user.tenant,user.subject,user.display_name):
        raise HTTPException(409,"Your role is not known here yet. Sign out and in again, then try again.")
    if chosen(db,user.tenant,user.subject).get(("",""),{}).get("state") == "off":
        raise HTTPException(409,"You chose “Nothing” for all of your assistants. Change that first.")
    if sum(not k["over"] and k["program"] != name for k in keys(db,user.tenant,settings,user.subject)) >= KEYS:
        raise HTTPException(409,f"You have {KEYS} connections already. End one that you do not need.")


def new_key(db, user, settings, name, token, client=None, asks=False, last=None):
    """Makes the key of one assistant. client is the address that got its access, when nobody ever sees the key itself."""
    from agents import digest
    from people import shown
    lock(db,user.tenant,user.subject)
    may_connect(db,user,settings,name)
    end_keys(db,user.tenant,user.subject,user.subject,name)
    if chosen(db,user.tenant,user.subject).get(("key",name),{}).get("state") == "off":
        db.execute("INSERT INTO personal_access(tenant,account,way,program,state) VALUES (%s,%s,'key',%s,'suggest')",(user.tenant,user.subject,name))
    return db.execute("""INSERT INTO personal_key(tenant,key_hash,account,name,program,client,asks,expires_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,now()+%s) RETURNING id,expires_at""",
        (user.tenant,digest(token),user.subject,shown(user.display_name),name,client,asks,timedelta(days=min(days(settings),last or 366)))).fetchone()


def connections(db, tenant, settings, account=None):
    """Every connection with its end, the newest first. The tokens of a provider are not known here, only who used them."""
    used = {(r["caller"],r["way"],r["program"]):r["at"] for r in db.execute("""SELECT caller,way,program,max(recorded_at) AS at FROM agent_call
        WHERE tenant=%s AND program<>'' GROUP BY caller,way,program""",(tenant,))}
    now = db.execute("SELECT now() AS at").fetchone()["at"]
    found = [dict(way="key",key=k["id"],account=k["account"],program=k["program"],client=k["client"],until=k["until"],over=k["over"]) for k in keys(db,tenant,settings,account)]
    for r in db.execute("""SELECT DISTINCT ON (account,program) account,program,state,since FROM personal_access
            WHERE tenant=%s AND way='provider' AND (%s::text IS NULL OR account=%s) ORDER BY account,program,id DESC LIMIT 500""",(tenant,account,account)):
        until = r["since"]+timedelta(days=days(settings))
        found.append(dict(way="provider",key=None,client=None,account=r["account"],program=r["program"],until=until,over=until <= now))
    return [dict(f,used=used.get((caller(f["account"]),f["way"],f["program"]))) for f in found]


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Both empty means every assistant, also those that come later.
    way: Literal["","provider","key"] = ""
    program: str = Field(max_length=40,pattern=r"^[^\x00-\x1f]*$")
    state: Literal["accept","suggest","read","off"]
    revision: int = Field(ge=0)
    # Begins the time of a connection anew. A key is replaced by a new one instead.
    renew: bool = False


class NewKey(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    program: str = Field(min_length=1,max_length=40,pattern=r"^[^\x00-\x1f]*$")
    # Which steps the page shows with it.
    kind: str = Field(default="other",pattern=r"^[a-z-]{1,20}$")


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    revision: int = Field(ge=0)
    on: bool
    days: int
    # Not said means that it stays as it is.
    alone: bool | None = None


class Whose(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(min_length=1,max_length=1000)


def register_personal(app, identity, connect):
    @app.get("/personal.js")
    def script(user=Depends(identity)):
        return FileResponse("personal.js",media_type="text/javascript")

    @app.get("/me/assistants")
    def show(user=Depends(identity)):
        from agents import connected_provider, switched_on
        from integrations import current, manager
        from mcp_server import PATH, origin
        settings = switched_on(connect)
        with connect() as db:
            said = chosen(db,user.tenant,user.subject)
            mine = connections(db,user.tenant,settings,user.subject)
            state = current(db,user.tenant,"mcp")
        every = said.get(("",""),dict(state="suggest",revision=0))
        web = bool(settings and settings.get("client_id") and connected_provider())
        for m in mine:
            row = said.get((m["way"],m["program"]),dict(state="suggest",revision=0))
            fresh = still_shown(user.tenant,user.subject,m["key"]) if m["key"] and not m["over"] else None
            m.update(state=row["state"],revision=row["revision"],shown_until=fresh and fresh["until"])
        # What an administrator needs to allow it from this page.
        rules = dict(ready=state["installed"] and state["enabled"],revision=state["revision"],days=days(state["settings"])) if manager(user) else None
        return dict(on=allowed(settings),days=days(settings),path=PATH,address=origin()+PATH if origin() else None,rules=rules,
                    client_id=settings["client_id"] if web else None,provider=bool(connected_provider()),pair=pair(settings),direct=bool(origin()) and not (settings or {}).get("client_id"),alone=alone(settings),header=HEADER,suggests=role(user) == "administrator",
                    all=dict(state=every["state"],revision=every["revision"]),programs=mine,most=KEYS)

    @app.post("/me/assistants")
    def choose(c:Choice,user=Depends(identity)):
        """Only for the own assistants. It can take something away, and give back at most what the person has."""
        if c.state == "accept":
            from integrations import manager
            if not manager(user):
                raise HTTPException(403,"Only an administrator can accept suggestions, so only their assistant can save them.")
            if not c.way or c.program == UNNAMED:
                raise HTTPException(422,"Choose this for one assistant that you know, not for all of them.")
        with connect() as db:
            lock(db,user.tenant,user.subject)
            said, key = chosen(db,user.tenant,user.subject), (c.way,c.program)
            here = c.way == "key" and any(k["program"] == c.program for k in keys(db,user.tenant,{},user.subject))
            if bool(c.way) != bool(c.program) or c.renew and c.way != "provider" or c.way and key not in said and not here:
                raise HTTPException(404,"This assistant is not connected.")
            now = said.get(key,dict(state="suggest",revision=0,since=None))
            if now["revision"] != c.revision:
                raise HTTPException(409,"This changed in the meantime. Look at the page again.")
            if now["state"] != c.state or c.renew:
                db.execute("""INSERT INTO personal_access(tenant,account,way,program,state,since) VALUES (%s,%s,%s,%s,%s,COALESCE(%s,now()))""",
                           (user.tenant,user.subject,c.way,c.program,c.state,None if c.renew else now["since"]))
        return {"saved":True}

    @app.post("/me/assistants/keys")
    def create(new:NewKey,user=Depends(identity)):
        """A key for one own assistant. A new one under the same name replaces the old one."""
        from agents import switched_on
        settings = switched_on(connect)
        if not allowed(settings):
            raise HTTPException(409,"An administrator has not allowed personal agents.")
        token = PREFIX+secrets.token_urlsafe(32)
        with connect() as db:
            row = new_key(db,user,settings,new.program,token)
        remember(user.tenant,user.subject,row["id"],token,new.kind)
        return look(row["id"],new.program,row["expires_at"] if key_days(settings) else None,user)

    def look(key, program, until, user):
        kept = still_shown(user.tenant,user.subject,key)
        return JSONResponse(jsonable_encoder(dict(token=kept["token"],kind=kept["kind"],program=program,until=until,shown_until=kept["until"])),headers={"Cache-Control":"no-store"})

    @app.post("/me/assistants/keys/{token}/show")
    def once_more(token:int,user=Depends(identity)):
        """The same key again, while it is new. Afterwards nobody can read it, also not an administrator."""
        from agents import switched_on
        settings = switched_on(connect)
        with connect() as db:
            row = next((k for k in keys(db,user.tenant,settings,user.subject) if k["id"] == token and not k["over"]),None)
        if not allowed(settings) or not row or not still_shown(user.tenant,user.subject,token):
            raise HTTPException(410,"This key can no longer be shown. Create a new one.")
        return look(token,row["program"],row["until"],user)

    @app.post("/me/assistants/keys/{token}/end")
    def end(token:int,user=Depends(identity)):
        with connect() as db:
            if not db.execute("SELECT 1 FROM personal_key WHERE id=%s AND tenant=%s AND account=%s",(token,user.tenant,user.subject)).fetchone():
                raise HTTPException(404,"You have no such key.")
            db.execute("INSERT INTO personal_key_end(key,actor) VALUES (%s,%s) ON CONFLICT DO NOTHING",(token,user.subject))
        forget(token)
        return {"ended":True}

    def administrator(user=Depends(identity)):
        from integrations import manager
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/agents/personal")
    def everybody(user=Depends(administrator)):
        """Who connected what. Never a key, a question or an answer."""
        from agents import connected_provider
        from integrations import current
        with connect() as db:
            state = current(db,user.tenant,"mcp")
            return dict(installed=state["installed"],enabled=state["enabled"],revision=state["revision"],on=allowed(state["settings"]),days=days(state["settings"]),
                        choices=DAYS,pair=pair(state["settings"]),alone=alone(state["settings"]),sign_in=bool(state["settings"].get("client_id") and connected_provider()),
                        connections=connections(db,user.tenant,state["settings"]))

    @app.post("/agents/personal")
    def rules(r:Rules,user=Depends(administrator)):
        """Allows personal agents, and says how long a connection lasts. Switching it off stops all of them at once."""
        from integrations import current
        if r.days not in DAYS:
            raise HTTPException(422,"Choose one of the listed times.")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('mcp'))",(user.tenant,))
            state = current(db,user.tenant,"mcp")
            if not state["installed"] or state["revision"] != r.revision:
                raise HTTPException(409,"Agent access changed, or is not installed in the App Store. Reload.")
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,'mcp',%s,'connect',true,%s,%s)""",(user.tenant,user.subject,state["enabled"],
                Jsonb(state["settings"] | dict(personal="on" if r.on else "off",personal_days=r.days) | ({} if r.alone is None else dict(personal_alone="on" if r.alone else "off")))))
        return {"saved":True}

    @app.post("/agents/personal/end")
    def end_all(w:Whose,user=Depends(administrator)):
        """Ends every key of one person. Signing in at the provider is ended there."""
        with connect() as db:
            return {"ended":end_keys(db,user.tenant,w.account,user.subject)}
