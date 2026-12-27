"""Applications from Authentik: what people sign in to, under which address, and which groups may. An account that may only view is enough."""
from datetime import datetime, timezone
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
MAY = "This account may not see people. In Authentik give its role the permission “Can view User”."
SEE = "This account may not see who may open an application. In Authentik give its role the permission “Can view Policy Binding”."
LIST, PAGE = "/api/v3/core/applications/", 100
# What Authentik calls a binding: it ties a group, a person or a rule to an application.
TIES = "/api/v3/policies/bindings/"
OTHER = "Something answers there, but not as Authentik does. Check the address and the version."

PEOPLE, KIND = "/api/v3/core/users/", ("internal","external")

# The list of people and the list of ties are asked for only if an administrator allowed it. People never come with their groups or roles.
web = Web(manifest,r"/api/v3/core/applications/(?:@accessible/)?\?page=[0-9]{1,2}&page_size=(?:100|1)|/api/v3/core/users/\?page=[0-9]{1,2}&page_size=100&include_groups=false&include_roles=false|/api/v3/policies/bindings/\?page=[0-9]{1,2}&page_size=100&enabled=true")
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


def whole(ask, path, may, more=""):
    """Every row of a list, page by page. Half of a list would say something wrong, so a list that is too long is refused."""
    rows = []
    for page in range(1,51):
        said = ask(f"{path}?page={page}&page_size={PAGE}{more}",hidden=True)
        if said is None:
            raise Told(may)
        found = said.get("results") if isinstance(said,dict) else None
        if not isinstance(found,list) or not all(isinstance(r,dict) for r in found) or not isinstance(then := said.get("pagination"),dict):
            raise Told(OTHER)
        rows += found
        if not then.get("next"):
            return rows
    raise Told("This list is too long to be read.")


def over(tie):
    """A tie can end on a day. After that it lets nobody in any more."""
    return bool(tie.get("expiring") and tie.get("expires")) and datetime.fromisoformat(tie["expires"]) <= datetime.now(timezone.utc)


def lets_in(ties, mode):
    """Whom the ties of one application let in: groups by name, people only as a number, and whether other rules count as well."""
    # Such a tie is only tried out there. Its answer is ignored.
    ties = [t for t in ties if t.get("enabled") is not False and not t.get("dry_run")]
    plain = [t for t in ties if (t.get("group") or t.get("user")) and not t.get("policy") and not t.get("negate") and not over(t)]
    groups = {text((t.get("group_obj") or {}).get("name"),120) for t in plain if t.get("group")}-{""}
    # With "all" somebody has to be in each of several groups, so one name alone would say too much.
    more = len(plain) < len(ties) or len(plain) > 1 and mode != "any"
    return dict(everyone=not ties,groups=sorted(groups,key=str.casefold),more=more,people=len({t["user"] for t in plain if t.get("user")}))


def entitled(settings):
    """Which groups may open each application. A name or an address of a person is dropped at once."""
    with web.opened(settings,headers={"Authorization":"Bearer "+settings["secret"]}) as ask:
        apps = whole(ask,LIST,"This account sees no application. In Authentik give it a role with the permission “Can view Application”.")
        ties = {}
        for t in whole(ask,TIES,SEE,"&enabled=true"):
            ties.setdefault(str(t["target"]),[]).append(t)
    return [dict(name=text(a["name"],120),host=urlsplit(text(a.get("launch_url") or a.get("meta_launch_url"),2000)).hostname or "",
                 **lets_in([t for k in {str(a["pk"]),str(a.get("pbm_uuid") or a["pk"])} for t in ties.get(k,())],a["policy_engine_mode"])) for a in apps if a.get("provider") is not None]


def accounts(settings):
    """Everybody who can have an account here: key, name and whether it is on. The rest of the answer is dropped at once."""
    found = []
    with web.opened(settings,headers={"Authorization":"Bearer "+settings["secret"]}) as ask:
        for page in range(1,51):
            said = ask(f"{PEOPLE}?page={page}&page_size={PAGE}&include_groups=false&include_roles=false",hidden=True)
            if said is None:
                raise Told(MAY)
            rows = said.get("results") if isinstance(said,dict) else None
            if not isinstance(rows,list) or not all(isinstance(r,dict) and isinstance(r.get("uid"),str) and type(r.get("is_active")) is bool for r in rows):
                raise Told("Something answers there, but not as Authentik does. Check the address and the version.")
            found += [dict(key=r["uid"],name=text(r.get("name") or r.get("username"),120),active=r["is_active"]) for r in rows if r.get("type") in KIND]
            if not isinstance(more := said.get("pagination"),dict) or not more.get("next"):
                break
    if not found:
        raise Told(MAY)
    return found


def discover(settings):
    rows = signins(settings)
    return [dict(ref=r["name"],name=r["name"]) for r in rows], {"Applications":str(len(rows))}


def welcome(rows):
    return f"Connected. People sign in to {len(rows)} application{'' if len(rows) == 1 else 's'} with Authentik. What is new appears under My tasks."


def test_connection(settings):
    return web.test(discover)
