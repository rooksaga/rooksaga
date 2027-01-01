"""Enter and check the OpenID Connect settings while another sign-in stays active.

Uses the same settings, client and token rules as the real plugin. A test
sign-in creates no session and changes no setting. Saved settings are data in the
private volume. The secret goes in and is never sent back.
"""
import os
import re
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from authlib.integrations.base_client import OAuthError
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from core.rights import recovery, Principal
from core.groups import decide
from core.rights import manager
from core.oidc_plugin import (FIELDS, account, configuration, current, https, make_client,
                         origin_url, role_groups, save, setting, store_path, stored)
from core import vault

COOKIE = "__Host-rooksaga-check"
LIFETIME = 600


def problems(values):
    """Name every setting that would stop the switch. Never include its value."""
    found = []
    for read in (lambda: https(values, "ISSUER"), lambda: origin_url(values), lambda: setting(values, "CLIENT_ID"),
                 lambda: setting(values, "CLIENT_SECRET"), lambda: setting(values, "TENANT"),
                 lambda: role_groups(values)):
        try:
            read()
        except RuntimeError as exc:
            found.append(str(exc))
    tenant = values.get("TENANT")
    if tenant and tenant != os.getenv("APP_STORE_TENANT"):
        found.append("OIDC_TENANT and APP_STORE_TENANT differ. After the switch the existing "
                     "records would be hidden and nobody could administer.")
    return found


def settings():
    """Return the settings, where they come from, and what is wrong with them."""
    try:
        saved = stored()
        values = current()
    except RuntimeError as exc:
        return {}, "app", [str(exc)]
    source = "app" if saved is not None else "server" if any(values.get(n) for n in FIELDS) else "none"
    return values, source, problems(values)


def entered(body, previous):
    """Check a submitted form. Messages name the setting and never repeat a value."""
    if not isinstance(body, dict) or set(body) != {n.lower() for n in FIELDS}:
        raise ValueError("Fill in the form again.")
    values = {}
    for name in FIELDS:
        value = body[name.lower()]
        if not isinstance(value, str) or not re.fullmatch(r"[^\x00-\x1f\x7f]{0,1024}", value.strip()):
            raise ValueError("Check OIDC_" + name + ".")
        values[name] = value.strip()
    if not values["CLIENT_SECRET"]:
        # A kept secret must not travel to another provider or client.
        if any(values[n] != previous.get(n) for n in ("ISSUER", "CLIENT_ID")):
            raise ValueError("Enter the client secret again, because the provider or the client ID changed.")
        values["CLIENT_SECRET"] = previous.get("CLIENT_SECRET", "")
    found = problems(dict(values, TENANT=os.environ["APP_STORE_TENANT"]))
    if found:
        raise ValueError(found[0])
    return values


async def provider_problem(issuer):
    """Return one plain sentence about what is wrong, or None."""
    async def fetch(client, url, what):
        try:
            response = await client.get(url)
        except httpx.TimeoutException:
            raise ValueError(f"The provider did not answer in time ({what}).") from None
        except (httpx.HTTPError, httpx.InvalidURL):
            raise ValueError(f"The provider cannot be reached ({what}). Check the address, "
                             "the network and its certificate.") from None
        if response.status_code >= 500:
            raise ValueError(f"The provider has a problem of its own at the moment, HTTP {response.status_code} ({what}). Try again later.")
        if response.status_code != 200:
            raise ValueError(f"The provider answered with HTTP {response.status_code} ({what}). "
                             "Check the application name in OIDC_ISSUER.")
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise ValueError(f"The provider's answer is not readable ({what}). Is OIDC_ISSUER the right address?")
        return data

    try:
        async with httpx.AsyncClient(timeout=6) as client:
            meta = await fetch(client, issuer.rstrip("/") + "/.well-known/openid-configuration", "discovery")
            if meta.get("issuer") != issuer:
                raise ValueError(f"The issuer does not match. The provider calls itself {str(meta.get('issuer'))[:200]!r}. "
                                 "OIDC_ISSUER must be exactly the same, including a final slash.")
            for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
                if not str(meta.get(name)).startswith("https://"):
                    raise ValueError(f"The provider's {name} does not use HTTPS.")
            keys = (await fetch(client, meta["jwks_uri"], "signing keys")).get("keys")
            if not isinstance(keys, list) or not any(
                    isinstance(k, dict) and k.get("kty") in ("RSA", "EC", "OKP") for k in keys):
                raise ValueError("The provider offers no signing key. Select a signing key for this application there.")
    except ValueError as exc:
        return str(exc)


async def own_name(issuer):
    """What people copy at a provider is often the address of its settings, or it lacks the slash at the end. The provider says how it
    calls itself, and that counts if nothing else differs."""
    issuer = issuer.strip().removesuffix("/.well-known/openid-configuration")
    try:
        async with httpx.AsyncClient(timeout=6) as client:
            named = (await client.get(https({"ISSUER": issuer}, "ISSUER").rstrip("/") + "/.well-known/openid-configuration")).json()["issuer"]
        return named if named.rstrip("/") == issuer.rstrip("/") else issuer
    except (RuntimeError, httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError, AttributeError):
        # provider_problem() says what is wrong.
        return issuer


def explain(exc, refused):
    """Turn a failed sign-in into advice. Provider text and codes stay out."""
    code = getattr(exc, "error", None) if isinstance(exc, OAuthError) else None
    if refused:
        reason = refused if re.fullmatch(r"[a-z_]{1,40}", refused) else "unknown reason"
        return f"The provider refused the sign-in ({reason}). Check who may use the application there."
    if code in ("invalid_client", "unauthorized_client"):
        return "The provider did not accept OIDC_CLIENT_ID or OIDC_CLIENT_SECRET."
    if code == "invalid_grant":
        return "The provider did not accept the sign-in code. Check the redirect address there, then try again."
    return "The provider's answer could not be verified. Check the signing key and OIDC_CLIENT_ID."


def report(claims, cfg, connect):
    sub, name, _ = account(claims, cfg)
    subject = cfg.issuer + "#" + sub
    groups = claims.get("groups")
    with connect() as db:
        role = decide(db, cfg.tenant, groups, cfg.names)[0]
    readable = isinstance(groups, list) and all(isinstance(g, str) for g in groups)
    if groups is None:
        message = "Signed in, but the provider sent no groups. Add them to the ID token as a list named groups."
    elif not readable:
        message = "Signed in, but the groups are not a list of names."
    elif role is None:
        message = "Signed in, but none of the configured groups arrived: " + ", ".join(cfg.names.values())
    else:
        message = f"Sign-in works. This account would get the role {role}."
    user = Principal(cfg.tenant, subject, name, role)
    return dict(ok=role is not None, message=message, name=name, subject=subject, role=role,
                groups=groups[:50] if readable else None,
                binding="APP_STORE_ADMIN=oidc:" + subject, bound=recovery(user))


class Trials:
    """Sign-ins as a test, from the way to the provider until the person is back. They live in the memory of the program."""
    def __init__(self):
        self.pending = {}

    def tidy(self):
        for key in [k for k, value in self.pending.items() if value["until"] <= time.time()]:
            del self.pending[key]

    async def begin(self, request, cfg, owner, done, browser, lasts=LIFETIME):
        """Returns the address at the provider. `done` gets the result and says which page comes next. One test for each owner."""
        client = make_client(cfg)
        # The plugin keeps this in a session. Here it stays on the server.
        request.scope["session"] = {}
        try:
            target = (await client.authorize_redirect(request, cfg.origin + "/auth/callback")).headers["location"]
        except Exception:
            raise HTTPException(502, "The test sign-in could not be started.") from None
        self.tidy()
        for key in [k for k, value in self.pending.items() if value["owner"] == owner]:
            del self.pending[key]
        self.pending[parse_qs(urlsplit(target).query)["state"][0]] = dict(
            until=time.time() + lasts, owner=owner, browser=browser, client=client, cfg=cfg, done=done,
            session=request.scope["session"])
        return target

    async def back(self, request, connect):
        self.tidy()
        key = request.query_params.get("state", "")
        entry = self.pending.get(key)
        if not entry or not secrets.compare_digest(
                request.cookies.get(COOKIE, "").encode(), entry["browser"].encode()):
            return None
        del self.pending[key]
        request.scope["session"] = entry["session"]
        try:
            token = await entry["client"].authorize_access_token(request)
            result = await run_in_threadpool(report, token["userinfo"], entry["cfg"], connect)
        except Exception as exc:
            result = dict(ok=False, message=explain(exc, request.query_params.get("error")))
        return await run_in_threadpool(entry["done"], result)


def trials(app):
    """The same ones for the first page and for the App Store, because the provider sends everybody back to one address."""
    if not hasattr(app.state, "trials"):
        app.state.trials = Trials()
    return app.state.trials


def register_check(app, identity, connect):
    from core import first_provider
    active = os.getenv("AUTH_PLUGIN", "basic")
    tests, results = trials(app), {}

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        return user

    def tidy():
        for key in [k for k, value in results.items() if value["until"] <= time.time()]:
            del results[key]

    def state(user):
        tidy()
        values, source, found = settings()
        try:
            callback = origin_url(values) + "/auth/callback"
        except RuntimeError:
            callback = None
        saved = results.get((user.tenant, user.subject))
        result = saved and saved["result"]
        # A result counts only for the exact settings it was made with, whoever changed them.
        if saved and saved["values"] != values:
            result = dict(ok=False, message="The settings changed after this test. Test the sign-in again.")
        shown = {n.lower(): values.get(n, "") for n in FIELDS if n != "CLIENT_SECRET"}
        shown["reviewer_group"] = shown["reviewer_group"] or values.get("GROUP", "")
        return dict(settings=shown, has_secret=bool(values.get("CLIENT_SECRET")), source=source, active=active, callback=callback, problems=found,
                    result=result, can_sign_in=active != "oidc" and not found,
                    can_switch=active == "local" and first_provider.allowed() and bool(result and result["ok"] and result["role"] == "administrator"))

    @app.get("/auth/check")
    def show(user=Depends(administrator)):
        return state(user)

    @app.post("/auth/check")
    async def check(user=Depends(administrator)):
        answer = state(user)
        problem = None
        try:
            problem = await provider_problem(https(settings()[0], "ISSUER"))
        except RuntimeError:
            problem = "Set OIDC_ISSUER first."
        return dict(answer, provider=dict(ok=problem is None, message=problem or
                    "The provider answers, the issuer matches and signing keys load."),
                    can_sign_in=answer["can_sign_in"] and problem is None)

    def record(user, action, change):
        """Keep who changed the sign-in and when, without any value."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('oidc'))", (user.tenant,))
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                          VALUES (%s,'oidc',%s,%s,true,%s,%s)""",
                       (user.tenant, user.subject, action, active == "oidc", Jsonb({})))
            change()
        owner = (user.tenant, user.subject)
        results.pop(owner, None)
        tests.pending.clear()

    @app.post("/auth/check/settings")
    async def enter(request: Request, user=Depends(administrator)):
        # Parsed here so that a refused form is never echoed.
        try:
            body = await request.json()
            values = entered(body, settings()[0])
        except (UnicodeDecodeError, RecursionError):
            raise HTTPException(422, "Fill in the form again.") from None
        except ValueError as exc:
            known = "Fill in the form again." if type(exc) is not ValueError else str(exc)
            raise HTTPException(422, known) from None
        await run_in_threadpool(record, user, "connect", lambda: save(values))
        return state(user)

    @app.post("/auth/check/forget")
    def forget(user=Depends(administrator)):
        if active == "oidc":
            raise HTTPException(409, "This sign-in is active. Switch to another one first.")
        record(user, "remove", lambda: vault.remove(store_path()))
        return state(user)

    if active == "oidc":
        return  # The real plugin owns the callback address. Signing in is the test.

    @app.post("/auth/check/sign-in")
    async def start(request: Request, user=Depends(administrator)):
        values, _, found = settings()
        if found:
            raise HTTPException(409, found[0])
        cfg = configuration(values)
        if request.headers.get("origin", cfg.origin) != cfg.origin:
            raise HTTPException(409, "Open Rooksaga at " + cfg.origin + " to test the sign-in.")
        problem = await provider_problem(cfg.issuer)
        if problem:
            raise HTTPException(502, problem)
        owner, browser = (user.tenant, user.subject), secrets.token_urlsafe(32)
        results.pop(owner, None)

        def done(result):
            results[owner] = dict(until=time.time() + LIFETIME, result=result, values=values)
            return "/#sign-in-check"
        response = JSONResponse({"url": await tests.begin(request, cfg, owner, done, browser)})
        response.set_cookie(COOKIE, browser, max_age=LIFETIME, path="/", secure=True,
                            httponly=True, samesite="lax")
        return response

    @app.post("/auth/check/switch")
    def switch(user=Depends(administrator)):
        """Only right after a test that worked, for exactly the saved settings, and by the person who made it."""
        if not state(user)["can_switch"]:
            raise HTTPException(409, "Test the sign-in first, with an account in the group of the administrators.")
        try:
            first_provider.switch(connect, user, results[(user.tenant, user.subject)]["result"])
        except (OSError, ValueError):
            raise HTTPException(503, first_provider.NOT_KEPT) from None
        return dict(message="People sign in at the access provider from now on. Rooksaga starts again.")

    @app.get("/auth/callback")
    async def callback(request: Request):
        to = await tests.back(request, connect)
        if not to:
            return PlainTextResponse("No test sign-in is waiting here. Start it again on the page where you began.", 400)
        # Leave the address that carries the code.
        response = RedirectResponse(to, 303)
        if to == "/#sign-in-check":
            response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="lax")
        return response
