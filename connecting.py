"""Connect an assistant with only the address.

The assistant finds everything else by open standards: where to sign in (RFC 9728 and RFC 8414), how to introduce itself
(RFC 7591) and how to get its access (OAuth 2.1 with PKCE). A person signs in here as usual, sees which address gets the
access and presses Allow. Rooksaga then makes a personal key for this one connection that nobody sees. What the assistant
holds are an access for an hour and a renewal, and it still has the rights of its person at that moment (personal.py).

Introducing itself stores nothing. The client ID is the introduction itself, only written differently. It proves nothing and
does not need to: what counts is the address that the person sees and that gets the code.

Whoever loses the access at the access provider loses it here too: before each renewal, so at least once an hour, Rooksaga
asks the provider. What it needs for that lies in the private folder next to the settings of the sign-in, never in the
database. A provider that cannot be asked gives a connection for a few days only."""
import asyncio
import base64
from datetime import timedelta
import hashlib
import hmac
import logging
import json
import os
from pathlib import Path
import re
import secrets
import time
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from core.rights import role
from core import people
import personal
from core import vault

log = logging.getLogger("uvicorn.error")
ACCESS, RENEWAL = "oma_", "omr_"
HOUR = timedelta(hours=1)
# A code is for the next moment. It lives in the memory of this process and works once.
MINUTE = 60
# So long a person has to come back from the provider after pressing Allow.
WAIT = 5*60
JUST = "1 minute"
# Days, when the provider cannot be asked whether the person may still come in.
UNASKED = 7
START, TOKEN, INTRODUCE = "/assistants/authorize", "/assistants/token", "/assistants/register"
CONFIRM = "/assistants/confirm"
# Programs call these two without a browser. They change nothing without a valid code or renewal.
OPEN = (TOKEN,INTRODUCE)
PATH = "/mcp"
ABOUT = "/.well-known/oauth-authorization-server"
FIRST = "oc1."
# The page reads the request from here after the person signed in. It holds nothing secret.
COOKIE = "rooksaga_connect"
LOCAL = ("localhost","127.0.0.1","::1")
ASKED = ("response_type","client_id","redirect_uri","code_challenge","code_challenge_method","state","resource")
_codes, _allowed, _asking = {}, {}, {}


class Refused(Exception):
    pass


class Later(Exception):
    """The access provider did not answer. Nothing was decided and nothing was used up."""


def origin():
    from core import oidc_plugin
    return oidc_plugin.origin()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def back_to(address):
    """An address that may get a code: on the web only encrypted, or a program on the same computer. Returns its parts."""
    if not isinstance(address,str) or not 8 <= len(address) <= 300 or not re.fullmatch(r"[!-~]+",address) or "\\" in address:
        raise Refused("The return address is not valid.")
    try:
        u = urlsplit(address); port = u.port
    except ValueError:
        raise Refused("The return address is not valid.") from None
    if not u.hostname or u.username is not None or u.password is not None or "#" in address or not (u.scheme == "https" or u.scheme == "http" and u.hostname in LOCAL):
        raise Refused("The return address has to be encrypted, or belong to a program on the same computer.")
    return u, port


def same(address, known):
    """Exactly the same address. Only a program on the same computer may choose another port each time (RFC 8252)."""
    if address == known:
        return True
    a, b = back_to(address)[0], back_to(known)[0]
    return a.scheme == b.scheme == "http" and a.hostname == b.hostname and a.hostname in LOCAL and (a.path,a.query) == (b.path,b.query)


def introduce(name, addresses):
    # The introduction travels in every request, so it stays small.
    if not isinstance(addresses,list) or not 1 <= len(addresses) <= 5 or sum(len(str(a)) for a in addresses) > 900:
        raise Refused("Give 1 to 5 short return addresses.")
    for a in addresses:
        back_to(a)
    name = re.sub(r"[^\w .()-]+"," ",name if isinstance(name,str) else "").strip()[:40].strip()
    return FIRST+base64.urlsafe_b64encode(json.dumps([name,addresses],separators=(",",":")).encode()).decode().rstrip("=")


def known(client):
    """Name and return addresses of a client ID, or a refusal."""
    try:
        if not client.startswith(FIRST) or len(client) > 4000:
            raise ValueError
        raw = client[len(FIRST):]
        name, addresses = json.loads(base64.urlsafe_b64decode(raw+"="*(-len(raw)%4)))
        if introduce(name,addresses) != client:
            raise ValueError
    except (ValueError,TypeError,AttributeError,RecursionError):
        raise Refused("Rooksaga does not know this client ID. Remove the connection in the assistant and add it again, only with the address.") from None
    return name, addresses


def checked(asked):
    """What an assistant asked for, checked. Nothing is ever sent to an address that was not checked here."""
    name, addresses = known(asked.get("client_id") or "")
    address = asked.get("redirect_uri") or ""
    u, _ = back_to(address)
    if not any(same(address,a) for a in addresses):
        raise Refused("The return address is not the one this assistant introduced itself with.")
    if asked.get("response_type") != "code" or asked.get("code_challenge_method") != "S256" or not re.fullmatch(r"[A-Za-z0-9_-]{43}",asked.get("code_challenge") or ""):
        raise Refused("This assistant does not use the protected way to sign in (PKCE with S256).")
    if (asked.get("resource") or origin()+PATH).rstrip("/") != origin()+PATH:
        raise Refused("This assistant asks for another address than this Rooksaga.")
    if len(asked.get("state") or "") > 2000:
        raise Refused("The request is too long.")
    here = u.hostname in LOCAL
    return dict(name=name,address=address,host=u.hostname,here=here,client=asked["client_id"],challenge=asked["code_challenge"],state=asked.get("state"))


def forget():
    now = time.monotonic()
    for box in (_codes,_allowed):
        for k in [k for k,r in list(box.items()) if r["ends"] <= now]:
            box.pop(k,None)


def finish(ticket, user, renewal):
    """The person who pressed Allow is back from the provider. Gives the address of the assistant with its code, or None."""
    forget()
    a = _allowed.pop(digest(ticket),None)
    if not a or a["account"] != user.subject:
        return None
    code = secrets.token_urlsafe(32)
    _codes[digest(code)] = a | dict(renewal=renewal,ends=time.monotonic()+MINUTE)
    more = urlencode(dict(code=code,iss=origin()) | ({"state":a["back"]} if a["back"] is not None else {}))
    return a["address"]+("&" if urlsplit(a["address"]).query else "?")+more


# What Rooksaga shows the provider when it asks. One file for each connection, readable by the application alone.
def folder():
    return Path(os.getenv("NODE64_PRIVATE_DIR","/var/lib/muninn-private"))


def keep(key, renewal):
    vault.write(folder()/f"assistant-{int(key)}",json.dumps(dict(renewal=renewal)))


def kept(key):
    try:
        return json.loads(vault.read(folder()/f"assistant-{int(key)}"))["renewal"]
    except (OSError,ValueError,KeyError,TypeError):
        return None


def tidy(db):
    """Removes what belongs to connections that ended."""
    here = {int(p.name[10:]):p for p in folder().glob("assistant-*") if p.name[10:].isdecimal()}
    live = {r["id"] for r in db.execute("""SELECT id FROM personal_key k WHERE id=ANY(%s) AND expires_at>now()
        AND NOT EXISTS (SELECT 1 FROM personal_key_end e WHERE e.key=k.id)""",(list(here),))}
    for key in here.keys()-live:
        vault.remove(here[key])


def give(db, key, client, ends):
    """A new pair for one connection. The renewal never outlives the connection."""
    access, renewal = ACCESS+secrets.token_urlsafe(32), RENEWAL+secrets.token_urlsafe(32)
    db.execute("DELETE FROM personal_token WHERE expires_at < now()-interval '1 day'")
    for kind,token,until in (("access",access,"LEAST(now()+interval '1 hour',%s)"),("renewal",renewal,"%s")):
        db.execute(f"INSERT INTO personal_token(key,kind,token_hash,client_hash,expires_at) VALUES (%s,%s,%s,%s,{until})",(key,kind,digest(token),digest(client),ends))
    left = db.execute("SELECT GREATEST(1,floor(extract(epoch FROM LEAST(interval '1 hour',%s-now()))))::int AS s",(ends,)).fetchone()["s"]
    return dict(access_token=access,token_type="Bearer",expires_in=left,refresh_token=renewal)


def held(db, tenant, token, kind, settings):
    """The connection behind a token, or None."""
    return db.execute("SELECT t.id AS token,t.client_hash,t.expires_at<=now() AS late,EXISTS (SELECT 1 FROM personal_token_used u WHERE u.token=t.id) AS used,"
                      "EXISTS (SELECT 1 FROM personal_token_used u WHERE u.token=t.id AND u.recorded_at>now()-%(just)s::interval) AS just,c.* FROM personal_token t JOIN ("
                      +personal.KEY_ROWS+") c ON c.id=t.key WHERE t.token_hash=%(hash)s AND t.kind=%(kind)s",
                      dict(tenant=tenant,days=personal.days(settings),hash=digest(token),kind=kind,just=JUST)).fetchone() if len(token) < 200 else None


def by_access(connect, token, settings):
    """The assistant that shows an access, as a Caller, or None."""
    from core.callers import tenant
    if not personal.direct(settings):
        return None
    with connect() as db:
        row = held(db,tenant(),token,"access",settings)
        return personal.as_caller(db,row) if row and not row["late"] else None


def exchange(connect, settings, form):
    """A code for the first access. Only the program that started can do this, because it alone knows the verifier."""
    from core.callers import tenant
    forget()
    code = _codes.pop(digest(form.get("code") or ""),None)
    proof = base64.urlsafe_b64encode(hashlib.sha256((form.get("code_verifier") or "").encode()).digest()).decode().rstrip("=")
    if not code or not hmac.compare_digest(code["challenge"],proof) or code["client"] != form.get("client_id") or code["address"] != form.get("redirect_uri"):
        raise Refused("The code is not valid.")
    with connect() as db:
        user = people.person_now(db,tenant(),code["account"],code["shown"])
        if not user:
            raise Refused("Sign in again.")
        try:
            row = personal.new_key(db,user,settings,code["program"],secrets.token_urlsafe(32),client=code["host"],asks=bool(code["renewal"]),last=None if code["renewal"] else UNASKED)
        except HTTPException as why:
            raise Refused(why.detail) from None
        said = personal.chosen(db,tenant(),code["account"]).get(("key",code["program"]),{}).get("state","suggest")
        # What an earlier program with this name was left never counts by itself.
        if said != code["state"]:
            db.execute("INSERT INTO personal_access(tenant,account,way,program,state) VALUES (%s,%s,'key',%s,%s)",(tenant(),code["account"],code["program"],code["state"]))
        if code["renewal"]:
            keep(row["id"],code["renewal"])
        tidy(db)
        return give(db,row["id"],code["client"],row["expires_at"])


async def renewed(connect, settings, form, provider):
    """Asks the provider first, then renews. One after the other for each connection, because both renewals count once."""
    from core.callers import tenant
    from starlette.concurrency import run_in_threadpool
    def look():
        with connect() as db:
            row = held(db,tenant(),token,"renewal",settings) if token.startswith(RENEWAL) else None
        return row if row and not row["used"] and not row["late"] and row["client_hash"] == digest(form.get("client_id") or "") else None
    token = form.get("refresh_token") or ""
    first = await run_in_threadpool(look)
    if not first or not first["asks"]:
        return await run_in_threadpool(renew,connect,settings,form)
    turn = _asking.setdefault(first["id"],[asyncio.Lock(),0]); turn[1] += 1
    try:
        async with turn[0]:
            if await run_in_threadpool(look):
                mine = await run_in_threadpool(kept,first["id"])
                try:
                    fresh = await asyncio.wait_for(provider.still(mine,first["account"]),12) if mine and provider else None
                except Exception as why:
                    log.info("Access provider did not answer: %s",type(why).__name__)
                    raise Later() from None
                if not fresh:
                    await run_in_threadpool(over,connect,first["id"])
                    raise Refused("Sign in again.")
                await run_in_threadpool(keep,first["id"],fresh)
            return await run_in_threadpool(renew,connect,settings,form)
    finally:
        turn[1] -= 1
        if not turn[1]:
            _asking.pop(first["id"],None)


def over(connect, key):
    with connect() as db:
        db.execute("INSERT INTO personal_key_end(key,actor) VALUES (%s,'access provider') ON CONFLICT DO NOTHING",(key,))
        tidy(db)


def renew(connect, settings, form):
    from core.callers import tenant
    token = form.get("refresh_token") or ""
    with connect() as db:
        row = held(db,tenant(),token,"renewal",settings) if token.startswith(RENEWAL) else None
        if row:
            # Two at the same time wait for each other. Only the first one counts.
            db.execute("SELECT pg_advisory_xact_lock(hashtext('personal-token'),%s)",(row["id"] % 2147483647,))
            row = held(db,tenant(),token,"renewal",settings)
        if not row or row["client_hash"] != digest(form.get("client_id") or "") or row["late"]:
            raise Refused("Sign in again.")
        if not row["used"]:
            if not personal.as_caller(db,row):
                raise Refused("Sign in again.")
            db.execute("INSERT INTO personal_token_used(token) VALUES (%s)",(row["token"],))
            return give(db,row["id"],form["client_id"],row["until"])
        # Twice in the same moment is a program that asked twice. It gets nothing, and the connection goes on.
        # Later somebody has a copy, and nobody can tell who. So the connection ends for both.
        if not row["just"]:
            db.execute("INSERT INTO personal_key_end(key,actor) VALUES (%s,'used twice') ON CONFLICT DO NOTHING",(row["id"],))
    raise Refused("Sign in again.")


class Asked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(max_length=8000)


class Allow(Asked):
    program: str = Field(min_length=1,max_length=40,pattern=r"^[^\x00-\x1f]*$")
    state: Literal["accept","suggest","read"]


def register_connecting(app, identity, connect):
    if provider := getattr(app.state,"provider",None):
        provider.back = finish

        @app.get(CONFIRM)
        async def confirm(request: Request, ticket: str = Query(max_length=200)):
            """The person pressed Allow for an assistant. The provider answers once more, for this connection."""
            return await provider.begin(request,ticket)

    def settings_now():
        from core.callers import switched_on
        settings = switched_on(connect)
        if not personal.direct(settings):
            raise HTTPException(404,"Not Found")
        return settings

    async def body(request, most=8000):
        data = b""
        async for part in request.stream():
            data += part
            if len(data) > most:
                raise HTTPException(413,"Too long")
        return data.decode("utf-8","replace")

    def wrong(error, text, status=400):
        return JSONResponse(dict(error=error,error_description=str(text)),status)

    @app.get(ABOUT)
    @app.get(ABOUT+"/mcp")
    def about():
        """Public by design: it says where to sign in and which protections count."""
        settings_now()
        return dict(issuer=origin(),authorization_endpoint=origin()+START,token_endpoint=origin()+TOKEN,registration_endpoint=origin()+INTRODUCE,
                    response_types_supported=["code"],grant_types_supported=["authorization_code","refresh_token"],code_challenge_methods_supported=["S256"],
                    token_endpoint_auth_methods_supported=["none"],authorization_response_iss_parameter_supported=True)

    @app.post(INTRODUCE)
    async def register(request:Request):
        from starlette.concurrency import run_in_threadpool
        await run_in_threadpool(settings_now)
        try:
            said = json.loads(await body(request))
            client = introduce(said.get("client_name"),said.get("redirect_uris"))
        except Refused as why:
            return wrong("invalid_redirect_uri",why)
        except (ValueError,AttributeError,RecursionError):
            return wrong("invalid_client_metadata","Send the name and the return addresses as JSON.")
        name, addresses = known(client)
        return JSONResponse(dict(client_id=client,client_id_issued_at=int(time.time()),client_name=name,redirect_uris=addresses,token_endpoint_auth_method="none",
                                 grant_types=["authorization_code","refresh_token"],response_types=["code"]),201)

    @app.post(TOKEN)
    async def token(request:Request):
        from starlette.concurrency import run_in_threadpool
        settings = await run_in_threadpool(settings_now)
        form = {k:v[0] for k,v in parse_qs(await body(request),max_num_fields=20).items() if len(v) == 1}
        try:
            if form.get("grant_type") == "authorization_code":
                return await run_in_threadpool(exchange,connect,settings,form)
            if form.get("grant_type") == "refresh_token":
                return await renewed(connect,settings,form,getattr(app.state,"provider",None))
            return wrong("unsupported_grant_type","Use authorization_code or refresh_token.")
        except Refused as why:
            return wrong("invalid_grant",why)
        except Later:
            return wrong("temporarily_unavailable","The access provider does not answer. Try again later.",503)

    @app.get(START)
    def start(request:Request):
        """Remembers the request for ten minutes and opens the application, which lets the person sign in first."""
        settings_now()
        query = request.url.query
        # What a browser keeps in one cookie.
        if len(query) > 2900:
            raise HTTPException(413,"Too long")
        answer = RedirectResponse("/",303)
        answer.set_cookie(COOKIE,base64.urlsafe_b64encode(query.encode()).decode().rstrip("="),max_age=600,path="/",secure=True,samesite="lax")
        return answer

    def read(query):
        try:
            fields = parse_qs(query,keep_blank_values=True,max_num_fields=20)
            if any(len(fields.get(k,[])) > 1 for k in ASKED):
                raise Refused("The request is not clear.")
            return checked({k:fields[k][0] for k in ASKED if k in fields})
        except Refused as why:
            raise HTTPException(422,str(why)) from None
        except ValueError:
            raise HTTPException(422,"The request is not clear.") from None

    def earlier(db, user, settings, host):
        """What the person left the connections of the same address, so that reconnecting keeps it. Any program can take any name."""
        said = personal.chosen(db,user.tenant,user.subject)
        return {k["program"]:said.get(("key",k["program"]),{}).get("state","suggest") for k in personal.keys(db,user.tenant,settings,user.subject) if k["client"] == host}

    @app.post("/me/assistants/asked")
    async def look(a:Asked,user=Depends(identity)):
        """Who wants to connect, for the person who decides."""
        from starlette.concurrency import run_in_threadpool
        provider = getattr(app.state,"provider",None)
        return await run_in_threadpool(asking,a,user,bool(provider) and await provider.asks())

    def asking(a, user, asks):
        from core.duties import looks_after
        settings = settings_now()
        q = read(a.query)
        with connect() as db:
            helps = looks_after(db,user)
            before = earlier(db,user,settings,q["host"])
            taken = sorted({k["program"] for k in personal.keys(db,user.tenant,settings,user.subject) if not k["over"]})
        no = urlencode(dict(error="access_denied",iss=origin()) | ({"state":q["state"]} if q["state"] is not None else {}))
        return dict(name=q["name"],host=q["host"],here=q["here"],asks=asks,days=min(personal.days(settings),366 if asks else UNASKED),before=before,taken=taken,
                    suggests=role(user) in ("administrator","editor") or helps,no=q["address"]+("&" if urlsplit(q["address"]).query else "?")+no)

    @app.post("/me/assistants/allow")
    def allow(a:Allow,user=Depends(identity)):
        """The person says yes. Gives the address to go to next."""
        settings = settings_now()
        q = read(a.query)
        with connect() as db:
            if a.state == "accept" and earlier(db,user,settings,q["host"]).get(a.program) != "accept":
                raise HTTPException(403,"Choose this later, under Connected.")
            personal.may_connect(db,user,settings,a.program)
        forget()
        if sum(c["account"] == user.subject for box in (_codes,_allowed) for c in box.values()) >= 10:
            raise HTTPException(429,"Wait a few minutes, then try again.")
        ticket = secrets.token_urlsafe(32)
        _allowed[digest(ticket)] = dict(account=user.subject,shown=user.display_name,program=a.program,state=a.state,client=q["client"],address=q["address"],
                                        host=q["host"],challenge=q["challenge"],back=q["state"],ends=time.monotonic()+WAIT)
        # The provider answers once more, usually without asking anything, so that Rooksaga can ask it later.
        return dict(to=CONFIRM+"?"+urlencode(dict(ticket=ticket)) if getattr(app.state,"provider",None) else finish(ticket,user,None))
