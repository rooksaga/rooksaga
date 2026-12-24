"""Websites from Traefik: names, and the machine that gets the requests. Reads its lists of routers and services."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from apps.saved import Told
from apps.web import Web, record, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES = manifest["discovery"]
LABEL, THING = manifest["name"], "Traefik"
WRONG = "Check the address, the short name and the sign-in."
REMOVED = "If you created a sign-in for it, delete that in Traefik too."
PAGE = 100

# Middlewares are not read, because they can hold passwords.
web = Web(manifest,r"/api/(?:http|tcp)/(?:routers|services)\?per_page=100&page=[0-9]{1,2}")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget = web.conflict, web.save_key, web.pause, web.forget
HOSTS = re.compile(r"(!\s*)?\b(?:Host|HostSNI)\(([^)]*)\)")
NAME = re.compile(r"[`\"]([^`\"]+)[`\"]")


def validate(values):
    # People copy the address from the browser, with the page behind it.
    return web.validate(dict(values,endpoint=re.sub(r"/(?:dashboard(?:/.*)?|api(?:/.*)?)?/*$","",values["endpoint"].strip())))


def lists(settings):
    found = {}
    with web.opened(settings,**(dict(auth=(settings["user"],settings["secret"])) if settings.get("user") else {})) as ask:
        for part in ("http/routers","http/services","tcp/routers","tcp/services"):
            found[part] = []
            for page in range(1,51):
                rows = ask(f"/api/{part}?per_page={PAGE}&page={page}")
                if not isinstance(rows,list) or not all(isinstance(r,dict) and isinstance(r.get("name"),str) for r in rows):
                    raise Told("Something answers there, but not as Traefik does. Check the address and the version.")
                found[part] += rows
                if len(rows) < PAGE:
                    break
    return found


def servers(services, name, provider, seen=()):
    """The machines behind a service. A service can stand for several others."""
    key = name if "@" in name else f"{name}@{provider}"
    s = services.get(key)
    if not s or key in seen or len(seen) > 5:
        return []
    if "loadBalancer" in s:
        return [text(x.get("url") or x.get("address")) for x in s["loadBalancer"].get("servers") or [] if isinstance(x,dict)]
    more = [x.get("name","") for x in (s.get("weighted") or {}).get("services") or []]+[(s.get("mirroring") or {}).get("service",""),*((s.get("failover") or {}).get(k,"") for k in ("service","fallback"))]
    return [to for n in more if n for to in servers(services,n,key.split("@")[1],(*seen,key))]


def discover(settings):
    said, rows, seen, sites, left, off = lists(settings), [], set(), 0, 0, 0
    here = urlsplit(settings["endpoint"]).hostname
    for way in ("http","tcp"):
        services = {s["name"]:s for s in said[way+"/services"]}
        for r in sorted(said[way+"/routers"],key=lambda r:(len(r["name"]),r["name"])):
            service, provider = text(r.get("service")), text(r.get("provider"))
            if provider == "internal" or service.endswith("@internal"):
                continue
            if r.get("status") == "disabled":
                off += 1
                continue
            names = [n for no,inside in HOSTS.findall(text(r.get("rule"),4000)) if not no for n in NAME.findall(inside) if n != "*"]
            for n,to in enumerate(dict.fromkeys(servers(services,service,provider)),1):
                url = urlsplit(to if "://" in to else "//"+to)
                try:
                    host, port = url.hostname or "", url.port
                except ValueError:
                    host, port = "", None
                # A container has an address that only its own machine knows. What leads to it leads to this machine.
                if provider == "docker":
                    host, port = here, None
                key = r["name"]+(f" {n}" if n > 1 else "")
                if names:
                    # With and without encryption there are often two routers for the same. The shorter name comes first.
                    same = (way,tuple(sorted(names)),host,port)
                    row = None if same in seen else web.website(settings,"traefik_websites",key,names,(host,port,url.scheme))
                    if same in seen:
                        continue
                    seen.add(same)
                elif way == "tcp" and host:
                    row = record(LABEL,settings["cluster"],"traefik_ports",key,r["name"].split("@")[0],dict(backend=web.machine(settings,host),port=port,kind="port"),RULES)
                else:
                    row = None
                if row:
                    rows.append(row)
                else:
                    left += 1
    sites = sum(r["source"] == "traefik_websites" for r in rows)
    return rows, {"Websites":str(sites),"Forwarded ports":str(len(rows)-sites),**({"Not working there":str(off)} if off else {}),**({"Without a plain name":str(left)} if left else {})}


def dots(settings):
    return web.arriving(discover(settings)[0],settings,("traefik_websites",))


def welcome(rows):
    sites = sum(r["source"] == "traefik_websites" for r in rows)
    return f"Connected. Traefik has {sites} website{'' if sites == 1 else 's'}."


def test_connection(settings):
    return web.test(discover)
