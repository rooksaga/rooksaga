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
    import vault
    vault.write(vault.folder()/NAME,json.dumps({k:v for k,v in settings.items() if isinstance(v,str)}))


def fill():
    if not kept():
        return
    import vault
    from rescue import SETTINGS
    path = vault.folder()/NAME
    raw = vault.text(path)
    if raw is None and path.exists() and not all(os.getenv(n) for n in ("APP_STORE_TENANT","APP_STORE_ADMIN","AUTH_PLUGIN")):
        # With the values of a new installation it would look empty, although everything is there.
        sys.exit("The settings that came with the backup cannot be opened, because the main key does not fit. Write APP_STORE_TENANT, APP_STORE_ADMIN and AUTH_PLUGIN into .env. RESTORE.md says more.")
    GIVEN.update(n for n in SETTINGS if os.getenv(n))
    before = json.loads(raw or "{}")
    for name in SETTINGS:
        if not os.getenv(name) and (value := before.get(name) or FIRST.get(name)):
            os.environ[name] = value
    if not os.getenv("OIDC_TENANT"):
        os.environ["OIDC_TENANT"] = os.environ["APP_STORE_TENANT"]
