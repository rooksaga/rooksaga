"""Confidential OIDC client for a single HTTPS development instance."""
import hashlib
import json
import logging
import os
import re
import secrets
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.sessions import SessionMiddleware

import connecting
import refused
import sessions
from groups import decide, remember
from personal import end_keys
from rights import Principal, recovery
import vault

log = logging.getLogger("rooksaga.sign_in")


FIELDS = ("ORIGIN", "ISSUER", "CLIENT_ID", "CLIENT_SECRET", "READER_GROUP", "REVIEWER_GROUP",
          "EDITOR_GROUP", "ADMIN_GROUP", "AGENT_GROUP")


def store_path(tenant=None):
    """Bound to the organization only, so changing the administrator keeps the sign-in."""
    name = hashlib.sha256(json.dumps(["oidc", tenant or os.getenv("APP_STORE_TENANT")]).encode()).hexdigest()
    return Path(os.getenv("NODE64_PRIVATE_DIR", "/var/lib/muninn-private")) / name


def stored():
    """Settings entered in the App Store, or None. They are data and never part of the code."""
    if not os.getenv("APP_STORE_TENANT"):
        return None
    try:
        values = json.loads(vault.read(store_path()))
        return {name: str(values.get(name, "")) for name in FIELDS} | {"TENANT": os.environ["APP_STORE_TENANT"]}
    except FileNotFoundError:
        return None
    except vault.Locked:
        raise RuntimeError("The saved sign-in cannot be opened. " + vault.reason() +
                           " Put the right main key back, or enter the sign-in again in the App Store.") from None
    except (OSError, ValueError, AttributeError):
        raise RuntimeError("The saved sign-in settings cannot be read. Enter them again in the App Store.") from None


def save(values):
    vault.write(store_path(), json.dumps({name: values.get(name, "") for name in FIELDS}))


def current():
    """Saved settings win as a whole. The server's OIDC_ variables count only without them."""
    values = stored()
    if values is not None:
        return values
    return {name: os.getenv("OIDC_" + name, "").strip() for name in (*FIELDS, "TENANT", "GROUP")}


def origin():
    """The public address of this installation. It is known only while people sign in at an access provider."""
    return current()["ORIGIN"].rstrip("/") if os.getenv("AUTH_PLUGIN","basic") == "oidc" else ""


def setting(values, name):
    value = values.get(name, "")
    if not value:
        raise RuntimeError("Missing OIDC_" + name)
    return value


def https(values, name):
    value = setting(values, name)
    url = urlsplit(value)
    if (url.scheme != "https" or not url.hostname or url.username or url.password
            or url.query or url.fragment):
        raise RuntimeError("Expected HTTPS for OIDC_" + name)
    return value


def role_groups(values=None):
    """Read which provider group grants which role."""
    values = current() if values is None else values
    names = {role: values.get(key + "_GROUP", "") for role, key in (
        ("agent", "AGENT"), ("administrator", "ADMIN"), ("editor", "EDITOR"), ("reviewer", "REVIEWER"),
        ("reader", "READER"))}
    # The original single setting keeps its meaning: its members can review.
    original = values.get("GROUP", "")
    if original and names["reviewer"]:
        raise RuntimeError("Use OIDC_REVIEWER_GROUP instead of OIDC_GROUP, not both")
    names["reviewer"] = names["reviewer"] or original
    names = {role: name for role, name in names.items() if name}
    if not names:
        raise RuntimeError("Set at least one group, such as OIDC_REVIEWER_GROUP")
    if len(set(names.values())) != len(names):
        raise RuntimeError("Use a different group for each role")
    return names


def granted(claim, names):
    """The agent group always restricts. Otherwise the highest role applies."""
    if not isinstance(claim, list) or not all(isinstance(name, str) for name in claim):
        return None
    return next((role for role, name in names.items() if name in claim), None)


def origin_url(values):
    origin = https(values, "ORIGIN").rstrip("/")
    if urlsplit(origin).path:
        raise RuntimeError("OIDC_ORIGIN must be an origin without a path")
    return origin


# The functions below also serve sign_in_check.py, so a passed check means the
# same rules will apply after the switch.
def configuration(values=None):
    values = current() if values is None else values
    return SimpleNamespace(
        issuer=https(values, "ISSUER"), origin=origin_url(values), names=role_groups(values),
        tenant=setting(values, "TENANT"), client_id=setting(values, "CLIENT_ID"),
        client_secret=setting(values, "CLIENT_SECRET"))


def make_client(cfg):
    return OAuth().register(
        name="openid", client_id=cfg.client_id, client_secret=cfg.client_secret,
        server_metadata_url=cfg.issuer.rstrip("/") + "/.well-known/openid-configuration",
        client_kwargs={"scope": "openid profile", "code_challenge_method": "S256",
                       "token_endpoint_auth_method": "client_secret_basic"},
    )


def account(claims, cfg):
    """Return subject, display name and expiry of a verified ID token, or raise."""
    sub = claims["sub"]
    aud = claims["aud"]
    if (claims["iss"] != cfg.issuer or not isinstance(sub, str) or not sub.strip()
            or cfg.client_id not in (aud if isinstance(aud, list) else [aud])
            or claims.get("azp", cfg.client_id) != cfg.client_id):
        raise ValueError("Unexpected account")
    now = time.time()
    until = min(now + 900, int(claims["exp"]))
    if until <= now:
        raise ValueError("Expired")
    return sub, str(claims.get("preferred_username") or claims.get("name") or sub), until


# To ask later, without the person. The sign-in asks for it, and each renewal has to name it again: some providers refuse without.
LATER = "openid profile offline_access"


def without_key(app):
    """The application starts, and says why nobody can sign in. It never falls back to another sign-in by itself."""
    def say(request: Request = None):
        raise HTTPException(503, "Nobody can sign in, because the saved sign-in cannot be opened. " + vault.reason() +
                            " Put the right main key back on the server and restart Rooksaga. If it is lost, SSO.md has the way back.")
    app.get("/auth/login")(say)
    return say


def oidc_plugin(app, connect):
    if os.getenv("APP_STORE_TENANT") and vault.closed(store_path()):
        return without_key(app)
    cfg = configuration()
    issuer, origin = cfg.issuer, cfg.origin
    client = make_client(cfg)
    settings = sessions.fingerprint(cfg)
    # Only for the way to the provider and back. A restart in between means starting again.
    app.add_middleware(SessionMiddleware, secret_key=secrets.token_urlsafe(48),
                       session_cookie="__Host-rooksaga", max_age=900,
                       same_site="lax", https_only=True)

    def leave(request):
        request.session.clear()
        sessions.end(connect, request.cookies.get(sessions.COOKIE))

    def forget(response):
        response.delete_cookie(sessions.COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return response

    async def asks():
        """Whether this provider can be asked later, without the person."""
        try:
            return "offline_access" in ((await client.load_server_metadata()).get("scopes_supported") or [])
        except Exception:
            return False

    @app.get("/auth/login")
    async def login(request: Request):
        return await begin(request)

    @app.get(connecting.CONFIRM)
    async def confirm(request: Request, ticket: str = Query(max_length=200)):
        """The person pressed Allow for an assistant. The provider answers once more, for this connection."""
        return await begin(request, ticket)

    async def begin(request, ticket=None):
        request.session.clear()
        try:
            meta = await client.load_server_metadata()
            if meta["issuer"] != issuer or any(not meta[k].startswith("https://") for k in
                    ("authorization_endpoint", "token_endpoint", "jwks_uri")):
                raise ValueError()
            more = {"scope": LATER} if ticket and await asks() else {}
            answer = await client.authorize_redirect(request, origin + "/auth/callback", **more)
            if ticket:
                request.session["assistant"] = ticket
            return answer
        except Exception:
            raise HTTPException(503, "Identity provider unavailable") from None

    def admit(sub, name, until, claim):
        with connect() as db:
            role, base, matching = decide(db, cfg.tenant, claim, cfg.names)
            user = Principal(cfg.tenant, issuer + "#" + sub, name, role, until)
            if role not in (None, "agent"):
                remember(db, user, base, matching)
            elif not recovery(user):
                # Whoever does not get in any more has no assistants here either.
                end_keys(db, cfg.tenant, user.subject, user.subject)
        # It is decided. This only says which services somebody sees first.
        from entitled import belongs
        belongs(connect, cfg.tenant, user.subject, claim if role not in (None, "agent") else None)
        return user

    async def still(renewal, subject):
        """Asks the provider whether this person may still come in, and with which groups. Gives the next renewal,
        or None for no. An answer that says neither raises, and then nothing is decided."""
        try:
            more = {"scope": LATER} if await asks() else {}
            token = await client.fetch_access_token(grant_type="refresh_token", refresh_token=renewal, **more)
        except OAuthError as why:
            if why.error == "invalid_grant":
                return None
            # Neither yes nor no: the provider does not accept the question. The name of the reason is no secret.
            log.warning("The access provider refuses to renew: %s", re.sub(r"[^a-z_]", "", str(why.error))[:40])
            raise
        if token.get("id_token"):
            claims = await client.parse_id_token(token, None)
            sub, name, until = account(claims, cfg)
            user = await run_in_threadpool(admit, sub, name, until, claims.get("groups")) if issuer + "#" + sub == subject else None
            if not user or user.role in (None, "agent"):
                return None
        return token.get("refresh_token") or renewal

    # What connecting.py needs from the provider that people sign in with.
    app.state.provider = SimpleNamespace(asks=asks, still=still)

    @app.get("/auth/callback")
    async def callback(request: Request):
        ticket = request.session.get("assistant")
        try:
            token = await client.authorize_access_token(request)
            if not token.get("id_token"):
                raise ValueError()
            claims = token["userinfo"]
            sub, name, until = account(claims, cfg)
        except Exception:
            request.session.clear()
            await run_in_threadpool(refused.note, connect, "provider", cfg.tenant)
            raise HTTPException(401, "Sign-in failed. Restart at /auth/login") from None
        # The provider has answered for this browser, so its earlier session ends in any case.
        await run_in_threadpool(leave, request)
        user = await run_in_threadpool(admit, sub, name, until, claims.get("groups"))
        if user.role is None and not recovery(user):
            await run_in_threadpool(refused.note, connect, "group", cfg.tenant, name)
            raise HTTPException(403, "Required group missing")
        key = await run_in_threadpool(sessions.create, connect, user, settings)
        # Back to the assistant only for the person who allowed it, and only to the address that was checked then.
        back = connecting.finish(ticket, user, token.get("refresh_token")) if ticket else None
        response = RedirectResponse(back or "/", 303)
        response.set_cookie(sessions.COOKIE, key, max_age=900, path="/", secure=True,
                            httponly=True, samesite="lax")
        return response

    @app.post("/auth/logout")
    async def logout(request: Request):
        await run_in_threadpool(leave, request)
        # The provider's own session is separate. Its sign-out page can end that one too.
        try:
            url = (await client.load_server_metadata()).get("end_session_endpoint") or ""
        except Exception:
            url = ""
        if url.startswith("https://"):
            url += ("&" if "?" in url else "?") + urlencode({"client_id": cfg.client_id})
        else:
            url = None
        return forget(JSONResponse({"signed_out": True, "provider": url}))

    def authenticate(request: Request):
        user = sessions.find(connect, request.cookies.get(sessions.COOKIE), settings, time.time())
        if user is None:
            if request.url.path == "/":
                raise HTTPException(303, headers={"Location": "/auth/login"})
            raise HTTPException(401, "Sign in at /auth/login")
        return user

    return authenticate
