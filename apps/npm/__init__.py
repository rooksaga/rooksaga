"""Websites from Nginx Proxy Manager: names, and the machine that gets the requests. A user who may only look is enough."""
import json
from pathlib import Path
from urllib.parse import urlsplit

from apps.saved import Told
from apps.web import Web, record

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES = manifest["discovery"]
LABEL, THING = manifest["name"], "Nginx Proxy Manager"
WRONG = "Check the address, the short name, the email address and the password."
REMOVED = "Delete the user for Rooksaga in Nginx Proxy Manager too."

web = Web(manifest,"/api/nginx/(?:proxy-hosts|redirection-hosts|streams)",("/api/tokens",))
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget, validate = web.conflict, web.save_key, web.pause, web.forget, web.validate
PARTS = (("proxy-hosts","Proxy Hosts"),("redirection-hosts","Redirection Hosts"),("streams","Streams"))


def lists(settings):
    from httpx import HTTPStatusError
    with web.opened(settings) as ask:
        try:
            said = ask("/api/tokens",post={"identity":settings["user"],"secret":settings["secret"]})
        except HTTPStatusError as e:
            # It says 400 to a wrong sign-in.
            if e.response.status_code != 400:
                raise
            raise Told("Nginx Proxy Manager does not accept this sign-in. Check it, or create a new user there.") from None
        if isinstance(said,dict) and said.get("requires_2fa"):
            raise Told("This user has a second factor. Create a user for Rooksaga in Nginx Proxy Manager, who may only look.")
        if not isinstance(said,dict) or not isinstance(said.get("token"),str):
            raise Told("Something answers there, but not as Nginx Proxy Manager does. Check the address and the version.")
        found = {part:ask("/api/nginx/"+part,hidden=True,headers={"Authorization":"Bearer "+said["token"]}) for part,_ in PARTS}
    if found["proxy-hosts"] is None:
        raise Told("This user may not see the proxy hosts. In Nginx Proxy Manager open Users, Permissions, and choose All Items, and View Only for Proxy Hosts.")
    if any(rows is not None and not (isinstance(rows,list) and all(isinstance(r,dict) and "id" in r for r in rows)) for rows in found.values()):
        raise ValueError()
    return found


def discover(settings):
    alias, said, rows, off, left = settings["cluster"], lists(settings), [], 0, 0
    # Only the named fields are read. Own settings of a website can hold secrets, they are not looked at.
    for part,_ in PARTS:
        for r in said[part] or []:
            if not r.get("enabled",True):
                off += 1
                continue
            if part == "streams":
                row = record(LABEL,alias,"npm_streams",r["id"],f"Port {r['incoming_port']}",dict(backend=web.machine(settings,r["forwarding_host"]),port=r["forwarding_port"],kind="port"),RULES)
            elif part == "redirection-hosts":
                onward = str(r.get("forward_domain_name") or "")
                row = web.website(settings,"npm_websites",f"to {r['id']}",r["domain_names"],kind="redirect",onward=urlsplit(onward if "://" in onward else "//"+onward).hostname or "")
            else:
                row = web.website(settings,"npm_websites",r["id"],r["domain_names"],(r["forward_host"],r["forward_port"],r["forward_scheme"]))
            if row:
                rows.append(row)
            else:
                left += 1
    sites = sum(r["source"] == "npm_websites" for r in rows)
    hidden = [name for part,name in PARTS if said[part] is None]
    return rows, {"Websites":str(sites),"Forwarded ports":str(len(rows)-sites),**({"Switched off there":str(off)} if off else {}),**({"Could not be read":str(left)} if left else {}),**({"Hidden from this user":", ".join(hidden)} if hidden else {})}


def dots(settings):
    return web.arriving(discover(settings)[0],settings,("npm_websites",))


def welcome(rows):
    sites = sum(r["source"] == "npm_websites" for r in rows)
    return f"Connected. Nginx Proxy Manager has {sites} website{'' if sites == 1 else 's'}."


def test_connection(settings):
    return web.test(discover)
