"""What an installation was started with, if nobody wrote it down in .env.

The one file from install/ needs no value at all. It leaves a setting empty that nobody filled in, and then this order counts:
what stands in .env, what came back with a backup, what a new installation begins with. An installation that update-dev.sh
looks after has all its values in .env, and nothing here touches it."""
import json
import os
import sys

NAME = "settings"
# What .env brought along. It is known only before the rest is filled in.
GIVEN = set()
FIRST = dict(APP_STORE_TENANT="home",APP_STORE_ADMIN="local:owner",AUTH_PLUGIN="local",TZ="UTC")


def kept():
    """Whether this is an installation from the one file."""
    return os.getenv("ROOKSAGA_SETTINGS") == "kept"


def keep(settings):
    """Encrypted like every private file, because the secret of the sign-in is one of them."""
    from core import vault
    vault.write(place(),json.dumps({k:v for k,v in settings.items() if isinstance(v,str)}))


def place():
    from core import vault
    return vault.folder()/NAME


def value(name):
    return os.getenv(name,"").strip()


def before():
    """What this installation keeps already."""
    from core import vault
    return json.loads(vault.read(place())) if place().exists() else {}


def choose(values=None):
    """From the next start on people sign in at the access provider. `values` are its settings, if nobody saved them in the App Store.
    Which organization this is and whose keys the apps use stay as they are."""
    same = {n:os.environ[n] for n in ("APP_STORE_TENANT","APP_STORE_ADMIN")}
    keep(before() | same | {"AUTH_PLUGIN":"oidc"} | {"OIDC_"+n:v for n,v in (values or {}).items()})


def chosen():
    """The sign-in that somebody chose on the first page of an installation that is still empty."""
    return {n:v for n,v in before().items() if n == "AUTH_PLUGIN" or n.startswith("OIDC_")}


def fill():
    if not kept():
        return
    from core import vault
    from core.rescue import SETTINGS
    path = place()
    raw = vault.text(path)
    if raw is None and path.exists() and not all(os.getenv(n) for n in ("APP_STORE_TENANT","APP_STORE_ADMIN","AUTH_PLUGIN")):
        # With the values of a new installation it would look empty, although everything is there.
        sys.exit("The settings that came with the backup cannot be opened, because the main key does not fit. Write APP_STORE_TENANT, APP_STORE_ADMIN and AUTH_PLUGIN into .env. RESTORE.md says more.")
    GIVEN.update(n for n in SETTINGS if os.getenv(n))
    was = json.loads(raw or "{}")
    for name in SETTINGS:
        if not os.getenv(name) and (value := was.get(name) or FIRST.get(name)):
            os.environ[name] = value
    if not os.getenv("OIDC_TENANT"):
        os.environ["OIDC_TENANT"] = os.environ["APP_STORE_TENANT"]
