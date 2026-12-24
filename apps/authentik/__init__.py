"""Applications from Authentik: what people sign in to, and under which address. An account that may only view is enough."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from apps.saved import Told
from apps.web import Web, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
LABEL, THING = manifest["name"], "Authentik"
WRONG = "Check the address, the short name and the token."
REMOVED = "Delete its token and the user for Rooksaga in Authentik too. Signing in is not affected."
LIST, PAGE = "/api/v3/core/applications/", 100

web = Web(manifest,r"/api/v3/core/applications/(?:@accessible/)?\?page=[0-9]{1,2}&page_size=(?:100|1)")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget = web.conflict, web.save_key, web.pause, web.forget


def validate(values):
    # People copy the address from the browser, with the page behind it.
    return web.validate(dict(values,endpoint=re.sub(r"/(?:if|api|flows)(?:/.*)?$","",values["endpoint"].strip().split("?")[0].split("#")[0])))


def signins(settings):
    """Every application with its web name. Only the name and the address are used. People, groups and keys are never asked for."""
    found, count, sign = [], 0, {"Authorization":"Bearer "+settings["secret"]}
    with web.opened(settings,headers=sign) as ask:
        for page in range(1,51):
            said = ask(f"{LIST}?page={page}&page_size={PAGE}")
            rows = said.get("results") if isinstance(said,dict) else None
            if not isinstance(rows,list) or not all(isinstance(r,dict) and isinstance(r.get("name"),str) for r in rows):
                raise Told("Something answers there, but not as Authentik does. Check the address and the version.")
            count += len(rows)
            # Without a provider it is only a link on the start page. Nobody signs in to it here.
            found += [dict(name=text(r["name"],120),host=urlsplit(text(r.get("launch_url") or r.get("meta_launch_url"),2000)).hostname or "") for r in rows if r.get("provider") is not None]
            if not isinstance(more := said.get("pagination"),dict) or not more.get("next"):
                break
        try:
            ask(f"{LIST}@accessible/?page=1&page_size=1")
        except Told:
            # Before this version the list held only what the account itself may open, and said nothing about the rest.
            raise Told("This needs Authentik 2026.11 or newer. An older one shows an account that may only view just its own applications.") from None
    if not count:
        raise Told("This account sees no application. In Authentik give it a role with the permission “Can view Application”.")
    return found


def discover(settings):
    rows = signins(settings)
    return [dict(ref=r["name"],name=r["name"]) for r in rows], {"Applications":str(len(rows))}


def welcome(rows):
    return f"Connected. People sign in to {len(rows)} application{'' if len(rows) == 1 else 's'} with Authentik. What is new appears under My tasks."


def test_connection(settings):
    return web.test(discover)
