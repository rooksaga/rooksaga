"""Who somebody is and what the role may do. Everything may ask here, and this asks nobody."""
import os
from dataclasses import dataclass

ROLES = ("guest", "reader", "reviewer", "editor", "administrator", "agent")


@dataclass(frozen=True)
class Principal:
    tenant: str
    subject: str
    display_name: str
    # Granted by the sign-in plugin. None means signed in without any access.
    role: str | None = None
    # When the session ends, in seconds since 1970. None if the plugin has no sessions.
    until: float | None = None
    # An editor, at an address that editing.py lists. Set by the check of every request and never by a sign-in.
    edits: bool = False
    # Somebody who only looks around in a demo, see demo_plugin(). No record of this person exists.
    visitor: bool = False


def recovery(user):
    """The one account named in the server settings. It never depends on a group."""
    # A Basic username must never inherit privileges from an OIDC subject.
    return (user.tenant == os.getenv("APP_STORE_TENANT") and
            os.getenv("AUTH_PLUGIN", "basic") + ":" + user.subject ==
            os.getenv("APP_STORE_ADMIN"))


def role(user):
    return "administrator" if recovery(user) else user.role


def full(user):
    """An administrator, and nobody else."""
    # App credentials belong to one organization, so the role alone is not enough.
    return user.tenant == os.getenv("APP_STORE_TENANT") and role(user) == "administrator"


def assistant(account):
    """Who made a suggestion: the assistant of this account, not the person."""
    return "assistant:"+account


def manager(user):
    """Who keeps the records: an administrator, or an editor at one of the addresses in editing.py."""
    return full(user) or user.edits and user.tenant == os.getenv("APP_STORE_TENANT")
