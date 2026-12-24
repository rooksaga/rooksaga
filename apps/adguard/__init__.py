"""Names from AdGuard Home. Reads its list of own names (DNS rewrites) and nothing else.

The lists of devices and of fixed addresses are not read: AdGuard Home gives them only together with the devices of visitors."""
import json
from pathlib import Path

from apps.saved import Told
from apps.web import Web

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES = manifest["discovery"]
LABEL, THING = manifest["name"], "AdGuard Home"
WRONG = "Check the address, the short name, the user name and the password."
REMOVED = "If you created a user for it, delete that user in AdGuard Home too."

web = Web(manifest,"/control/rewrite/list")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget, validate = web.conflict, web.save_key, web.pause, web.forget, web.validate


def discover(settings):
    with web.opened(settings,auth=(settings["user"],settings["secret"])) as ask:
        said = ask("/control/rewrite/list")
    # An empty list is null in some versions.
    if said is not None and not (isinstance(said,list) and all(isinstance(r,dict) and "domain" in r and "answer" in r for r in said)):
        raise Told("Something answers there, but not as AdGuard Home does. Check the address and the version.")
    on = [r for r in said or [] if r.get("enabled",True)]
    # "A" and "AAAA" as an answer say: ask outside as usual. Such a line leads nowhere.
    leads = [r for r in on if str(r["answer"]).strip().upper() not in ("A","AAAA")]
    rows, left = web.names(settings["cluster"],"adguard_names",[(str(r["domain"]),str(r["answer"])) for r in leads])
    off = len(said or [])-len(on)
    return rows, {"Names":str(len(rows)),**({"Switched off there":str(off)} if off else {}),**({"Lines that could not be read":str(left)} if left else {})}


def welcome(rows):
    return f"Connected. AdGuard Home knows {len(rows)} name{'' if len(rows) == 1 else 's'} of your own."


def test_connection(settings):
    return web.test(discover)
