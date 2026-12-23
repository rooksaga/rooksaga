"""Select one authentication plugin per deployment. No fallback between modes."""
import json
import os
import secrets
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBasic

ROLES = ("guest", "reader", "reviewer", "administrator", "agent")


@dataclass(frozen=True)
class Principal:
    tenant: str
    subject: str
    display_name: str
    # Granted by the sign-in plugin. None means signed in without any access.
    role: str | None = None
    # When the session ends, in seconds since 1970. None if the plugin has no sessions.
    until: float | None = None


def recovery(user):
    """The one account named in the server settings. It never depends on a group."""
    # A Basic username must never inherit privileges from an OIDC subject.
    return (user.tenant == os.getenv("APP_STORE_TENANT") and
            os.getenv("AUTH_PLUGIN", "basic") + ":" + user.subject ==
            os.getenv("APP_STORE_ADMIN"))


def role(user):
    return "administrator" if recovery(user) else user.role


def basic_plugin(app, connect=None):
    accounts = json.loads(os.environ["ACCOUNTS"])
    if not accounts or any(not a["tenant"] or len(a["token"]) < 24 for a in accounts.values()):
        raise RuntimeError("Configure a tenant and long random token for each account")
    if any(a.get("role") not in (None, *ROLES) for a in accounts.values()):
        raise RuntimeError("Use one of these roles for an account: " + ", ".join(ROLES))

    def authenticate(auth=Depends(HTTPBasic(auto_error=False))):
        account = accounts.get(auth.username) if auth else None
        if not account or not secrets.compare_digest(auth.password, account["token"]):
            raise HTTPException(401, "Login required", headers={"WWW-Authenticate": "Basic"})
        return Principal(account["tenant"], auth.username, auth.username, account.get("role"))

    return authenticate


def auth_apps():
    from oidc_plugin import oidc_plugin
    return {
        "basic": ("Basic", "Sign in with a local account and token.", basic_plugin),
        "oidc": ("Authentik sign-in (OpenID Connect)", "Sign in through Authentik or another provider that supports OpenID Connect.", oidc_plugin),
    }


def install_auth(app, connect):
    plugins = auth_apps()
    mode = os.getenv("AUTH_PLUGIN", "basic")
    if mode not in plugins:
        raise RuntimeError("Unknown authentication plugin")
    authenticate = plugins[mode][2](app, connect)

    @app.get("/auth/me")
    def me(user=Depends(authenticate)):
        from people import arrive
        granted = role(user)
        result = {"mode": mode, "name": user.display_name, "subject": user.subject, "role": granted,
                "until": user.until, "person": arrive(connect, user, granted)}
        if result["person"]:
            from people import keeper
            with connect() as db:
                result["people"] = keeper(db, user)
        if mode == "oidc" and user.role not in (None, "agent"):
            from groups import through
            with connect() as db:
                if names := through(db, user):
                    result["through"] = names
        if user.role != "agent":
            from mypage import preferences
            if (wanted := preferences(connect, user)) is not None:
                result["preferences"] = wanted
        return result

    return authenticate
