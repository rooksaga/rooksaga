"""What Uptime Kuma watches and how it is. Reads one page: its own list of values for other tools (/metrics)."""
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from apps.saved import Told
from apps.web import Web, certificate, fingerprint, listed, record, text

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
RULES = manifest["discovery"]
LABEL, THING = manifest["name"], "Uptime Kuma"
WRONG = "Check the address, the short name and the API key."
REMOVED = "Delete the API key in Uptime Kuma too."
ALERTS = True      # It calls somebody, so it has to know when something is meant to be off.

web = Web(manifest,"/metrics")
key_path, ready, connections, config = web.key_path, web.ready, web.connections, web.config
conflict, save_key, pause, forget, validate = web.conflict, web.save_key, web.pause, web.forget, web.validate

LINE = re.compile(r'(monitor_status|monitor_cert_days_remaining|app_version)\{((?:[a-zA-Z_][a-zA-Z0-9_]*="(?:[^"\\]|\\.)*",?)*)\} (-?[0-9.]+)')
PAIR = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')
UP, DOWN, AGAIN, RESTS = 1, 0, 2, 3
SOON = 14          # Days before a certificate ends.


def plain(value):
    value = re.sub(r"\\(.)",lambda m:{"n":" "}.get(m[1],m[1]),value)
    return "" if value == "null" else value


def target(labels):
    """The machine or name that a check asks, with the port."""
    if labels.get("monitor_url") and labels["monitor_url"] != "https://":
        url = urlsplit(labels["monitor_url"])
        try:
            return url.hostname or "", url.port, url.scheme
        except ValueError:
            return "", None, ""
    port = labels.get("monitor_port","")
    return labels.get("monitor_hostname",""), int(port) if port.isdigit() else None, ""


def checks(settings, **how):
    """Every check with its name, target and state. An older version gives no number, then the name has to do."""
    with web.opened(settings,auth=("",settings["secret"]),**how) as ask:
        page = ask("/metrics",raw=True)
    found, days, known = {}, {}, False
    for line in page.splitlines():
        if not (m := LINE.fullmatch(line.strip())):
            continue
        labels = {k:plain(v) for k,v in PAIR.findall(m[2])}
        if m[1] == "app_version":
            known = True
            continue
        key = labels.get("monitor_id") or labels.get("monitor_name")
        if m[1] == "monitor_cert_days_remaining":
            days[key] = float(m[3])
        elif key:
            host, port, scheme = target(labels)
            found[key] = dict(key=key,name=text(labels.get("monitor_name")) or key,kind=labels.get("monitor_type",""),host=host.lower(),port=port,scheme=scheme,state=int(float(m[3])))
    if not found and not known:
        raise Told("Something answers there, but not as Uptime Kuma does. Check the address and the version.")
    for key,left in days.items():
        if key in found:
            found[key]["days"] = left
    return list(found.values())


def discover(settings):
    alias, rows, nowhere = settings["cluster"], [], 0
    for c in checks(settings):
        if not c["host"] or c["host"] == "localhost" or c["host"].startswith("127."):
            nowhere += 1
            continue
        rows.append(record(LABEL,alias,"kuma_checks",c["key"],c["name"],dict(backend=c["host"],port=c["port"],protocol=c["scheme"],watched_as=listed(c["name"])),RULES))
    return rows, {"Checks":str(len(rows)),**({"Checks that lead to no other machine":str(nowhere)} if nowhere else {})}


def welcome(rows):
    return f"Connected. Uptime Kuma watches {len(rows)} address{'' if len(rows) == 1 else 'es'}. Open a CI to see how it is right now."


def live(settings, wanted):
    """How each CI is, from the checks that ask its address or one of its names."""
    from live import answer
    from reconcile import signals
    told = [(signals("",{"address":c["host"]}) | signals("",{"hostname":c["host"]}),c) for c in checks(settings,timeout=6) if c["host"]]
    said = {}
    for key,want in wanted.items():
        mine = {tuple(s) for s in want["signs"] if s[0] in ("IP address","name or hostname")}
        by = [(signs & mine,c) for signs,c in told if signs & mine]
        if by:
            said[key] = judged([c for _,c in by],"IP address" if any(s[0] == "IP address" for signs,_ in by for s in signs) else "name or hostname",answer)
    return said


def judged(rows, by, answer):
    awake = [c for c in rows if c["state"] != RESTS]
    down = [c for c in awake if c["state"] == DOWN]
    count = lambda n:"1 check" if n == 1 else f"{n} checks"
    notes = [f"{count(len(rows))} there"]
    if len(awake) < len(rows):
        notes.append("In maintenance there, so it sends no alert" if not awake else f"{count(len(rows)-len(awake))} in maintenance there")
    notes += [f"The certificate of {c['name']} ends in {int(c['days'])} days" for c in rows if c.get("days") is not None and c["days"] <= SOON]
    if not awake:
        return answer("unknown",says="In maintenance",notes=notes,by=by,in_maintenance=True)
    if down:
        silent = len(down) == len(awake)
        return answer("problem",says="No answer" if silent else f"{len(down)} of {len(awake)} checks fail" if len(down) > 1 else f"1 of {len(awake)} checks fails",
                      notes=notes,messages=[f"{c['name']}: no answer" for c in down],by=by,silent=silent,in_maintenance=False)
    if any(c["state"] == AGAIN for c in awake):
        return answer("warning",says="Being checked again",notes=notes,by=by,in_maintenance=False)
    return answer("working",notes=notes,by=by,in_maintenance=False)


def test_connection(settings):
    return web.test(discover)
