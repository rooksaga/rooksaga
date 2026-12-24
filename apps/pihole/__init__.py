"""Names and fixed addresses from Pi-hole 6. Reads three lists of its settings. Lookups and visitors' devices are never asked for."""
import json
from pathlib import Path
import re

from apps.saved import Told
from apps.web import Web, record, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES = manifest["discovery"]
LABEL, THING = manifest["name"], "Pi-hole"
WRONG = "Check the address, the short name and the password."
REMOVED = "Delete the app password in Pi-hole too."

web = Web(manifest,"/api/config/(?:dns/hosts|dns/cnameRecords|dhcp/hosts)",("/api/auth",))
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget = web.conflict, web.save_key, web.pause, web.forget
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
IP = re.compile(r"[0-9]{1,3}(?:\.[0-9]{1,3}){3}|\[[0-9a-f:]+\]")
FOR = re.compile(r"infinite|[0-9]+[smhdw]?")


def validate(values):
    # People copy the address from the browser, with the page behind it.
    return web.validate(dict(values,endpoint=re.sub(r"/(?:admin(?:/.*)?|api)?/*$","",values["endpoint"].strip())))


def lists(settings):
    """The lists as Pi-hole keeps them: lines of text. The sign-in ends right after it, because Pi-hole has room for few."""
    from httpx import HTTPError
    with web.opened(settings) as ask:
        said = ask("/api/auth",post={"password":settings["secret"]})
        session = said.get("session") if isinstance(said,dict) else None
        if not isinstance(session,dict):
            raise Told("Something answers there, but not as Pi-hole 6 does. Check the address and the version.")
        if not session.get("valid"):
            raise Told("Pi-hole does not accept this sign-in. With a second factor, create an app password there.")
        # A Pi-hole without a password needs no sign-in, and gives none.
        way = {"headers":{"X-FTL-SID":session["sid"]}} if session.get("sid") else {}
        try:
            found = {}
            for part,name in (("dns","hosts"),("dns","cnameRecords"),("dhcp","hosts")):
                rows = ask(f"/api/config/{part}/{name}",**way)["config"][part][name]
                if not isinstance(rows,list):
                    raise ValueError()
                found[part,name] = [r for r in rows if isinstance(r,str)]
            return found
        finally:
            if way:
                try:
                    ask("/api/auth",leave=True,**way)
                except HTTPError:
                    pass


def discover(settings):
    alias, said = settings["cluster"], lists(settings)
    names = [(name,line.split()[0]) for line in said["dns","hosts"] if line.split() for name in line.split("#")[0].split()[1:]]
    for line in said["dns","cnameRecords"]:
        # Several names, the target, and maybe how long it is true.
        parts = [p.strip() for p in line.split(",")]
        if len(parts) > 2 and parts[-1].isdigit():
            parts.pop()
        names += [(name,parts[-1]) for name in parts[:-1]]
    rows, left = web.names(alias,"pihole_names",names)
    devices = 0
    for line in said["dhcp","hosts"]:
        parts = [p.strip() for p in line.lower().split(",")]
        mac = next((p for p in parts if MAC.fullmatch(p)),None)
        if not mac:
            left += 1
            continue
        address = next((p.strip("[]") for p in parts if IP.fullmatch(p)),"")
        # Between the settings of a line only the name is a free word.
        name = next((p for p in parts if p and p != mac and not IP.fullmatch(p) and not FOR.fullmatch(p) and ":" not in p and p != "ignore"),"")
        rows.append(record(LABEL,alias,"pihole_devices",mac,name or address or mac,dict(mac=mac,address=address,hostname=text(name)),RULES))
        devices += 1
    return rows, {"Names":str(len(rows)-devices),"Fixed addresses":str(devices),**({"Lines that could not be read":str(left)} if left else {})}


def welcome(rows):
    devices = sum(r["source"] == "pihole_devices" for r in rows); n = len(rows)-devices
    return f"Connected. Pi-hole knows {n} name{'' if n == 1 else 's'} and {devices} fixed address{'' if devices == 1 else 'es'}."


def test_connection(settings):
    return web.test(discover)
