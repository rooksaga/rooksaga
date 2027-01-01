"""Select one authentication plugin per deployment. No fallback between modes. Only a command on the server opens another way in, see emergency.py."""
import json
import os
import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic
from core.rights import ROLES, Principal, role


def basic_plugin(app, connect=None):
    accounts = json.loads(os.environ["ACCOUNTS"])
    if not accounts or any(not a["tenant"] or len(a["token"]) < 24 for a in accounts.values()):
        raise RuntimeError("Configure a tenant and long random token for each account")
    if any(a.get("role") not in (None, *ROLES) for a in accounts.values()):
        raise RuntimeError("Use one of these roles for an account: " + ", ".join(ROLES))

    def authenticate(auth=Depends(HTTPBasic(auto_error=False))):
        account = accounts.get(auth.username) if auth else None
        if not account or not secrets.compare_digest(auth.password, account["token"]):
            if auth:
                from core import refused
                refused.note(connect, "account", account and account["tenant"], auth.username if account else "")
            raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Basic"})
        return Principal(account["tenant"], auth.username, auth.username, account.get("role"))

    return authenticate


def demo_plugin(app, connect=None):
    """Nobody signs in. Whoever opens the address is a visitor, reads, and changes nothing. For a demo with invented records.
    What changes comes from a command on the server. For a look through the pages of an administrator there is emergency.sh."""
    from fastapi.responses import RedirectResponse
    if not os.getenv("APP_STORE_TENANT"):
        raise RuntimeError("AUTH_PLUGIN=demo needs APP_STORE_TENANT, so it is clear whose records everybody reads")
    if os.getenv("APP_STORE_ADMIN") == "demo:visitor":
        raise RuntimeError("APP_STORE_ADMIN names the visitor of the demo. Everybody would be an administrator")
    # Whoever switched it on by mistake finds it in the log.
    print("\n    This is a demo: whoever opens the address reads every record, without a sign-in. Nobody can change anything.\n    To end it, change AUTH_PLUGIN in .env and start again.\n", flush=True)

    @app.get("/auth/login")
    def nothing_to_do():
        return RedirectResponse("/", 303)

    def authenticate(request: Request):
        return Principal(os.environ["APP_STORE_TENANT"], "visitor", "Visitor", "reader", visitor=True)

    return authenticate


def auth_apps():
    from core.local_accounts import local_plugin
    from core.oidc_plugin import oidc_plugin
    return {
        "local": ("Local account", "Sign in with an account that lives in Rooksaga. It is made in the browser at the first start.", local_plugin),
        "basic": ("Basic", "Sign in with a local account and token.", basic_plugin),
        "demo": ("Demo without a sign-in", "Whoever opens the address reads what a reader reads, and nobody can change anything. Only for invented records.", demo_plugin),
        "oidc": ("Access provider (OpenID Connect)", "Sign in through Authentik or another provider that supports OpenID Connect.", oidc_plugin),
    }


def missing(mode):
    """Whether there is no sign-in at all, as after a restore without passwords. A wrong one still stops the start."""
    if mode == "basic":
        return not os.getenv("ACCOUNTS")
    if mode in ("local", "demo"):
        # The setup page is the way in, or nobody needs one.
        return False
    from core import vault
    from core.oidc_plugin import current, store_path
    return not (os.getenv("APP_STORE_TENANT") and vault.closed(store_path())) and not current()["CLIENT_SECRET"]


def nobody(app):
    def say(request: Request = None):
        from core.door import NOBODY
        raise HTTPException(503, NOBODY)
    app.get("/auth/login")(say)
    return say


def install_auth(app, connect):
    from core import emergency
    plugins = auth_apps()
    mode = os.getenv("AUTH_PLUGIN", "basic")
    if mode not in plugins:
        raise RuntimeError("Unknown authentication plugin")
    chosen = nobody(app) if missing(mode) else plugins[mode][2](app, connect)
    emergency.register_emergency(app, connect)
    by_name = "auth" in chosen.__code__.co_varnames[:chosen.__code__.co_argcount]

    def authenticate(request: Request, auth=Depends(HTTPBasic(auto_error=False))):
        return emergency.found(connect, request) or chosen(auth if by_name else request)

    @app.get("/auth/me")
    def me(user=Depends(authenticate)):
        from core.first_page import first
        from core.people import arrive
        granted = role(user)
        if user.visitor:
            # Nobody under People, and no preferences.
            return {"mode": mode, "name": user.display_name, "subject": user.subject, "role": granted, "until": None, "person": None, "visitor": True}
        if user.subject == emergency.WHO and granted == "administrator":
            # Nobody under People, and no preferences.
            return {"mode": mode, "name": user.display_name, "subject": user.subject, "role": granted, "until": user.until, "person": None, "emergency": {"until": user.until}}
        result = {"mode": mode, "name": user.display_name, "subject": user.subject, "role": granted,
                "until": user.until, "person": None if first.waits() else arrive(connect, user, granted)}
        if result["person"]:
            from core.people import keeper
            with connect() as db:
                result["people"] = keeper(db, user)
        if granted == "administrator":
            with connect() as db:
                if at := emergency.lately(db):
                    result["emergency"] = {"used": at}
                from core import refused
                if at := refused.many(db, user.tenant):
                    result["refused"] = at
        if mode == "oidc" and user.role not in (None, "agent"):
            from core.groups import through
            with connect() as db:
                if names := through(db, user):
                    result["through"] = names
        if user.role != "agent":
            from core.people import preferences
            if (wanted := preferences(connect, user)) is not None:
                result["preferences"] = wanted
        return result

    return authenticate
