"""What an app may take from the core, and nothing else. apps/README.md is the contract.

It imports only the standard library, attributes and vault. The core imports apps, so anything more would be a circle."""
from concurrent.futures import Future
import hashlib
from ipaddress import ip_address
import json
import re
import threading
import time
import unicodedata

from core.attributes import LIST, accept
from core import vault

# Saying what was found. accept() keeps what the model knows of the values of one record.


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def clean(value):
    return " ".join(unicodedata.normalize("NFKC",str(value)).casefold().split()).rstrip(".")


def signals(name,fields):
    """What a thing can be recognized by: addresses, names and numbers, each in one way of writing."""
    keys=set()
    for field,value in [("name",name),*fields.items()]:
        if not value:
            continue
        token=clean(value)
        if token in {"","unknown","none","n/a","localhost","default","-","unset"}:
            continue
        if field in {"address","ip","hostname","name","guest_name","node_name"}:
            try:
                addr=ip_address(token)
                if not (addr.is_loopback or addr.is_unspecified or addr.is_multicast):
                    keys.add(("IP address",str(addr)))
            except ValueError:
                keys.add(("name or hostname",token))
                if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*",token):
                    keys.add(("short hostname",token.split(".")[0]))
        elif field=="mac":
            # A machine with several network cards reports several.
            for mac in re.sub("[-:.]","",token).replace(","," ").split():
                if re.fullmatch("[0-9a-f]{12}",mac) and mac not in ("0"*12,"f"*12):
                    keys.add(("MAC",mac))
        elif field in {"uuid","serial"}:
            keys.add((field,token))
    return keys


# Connecting with a key. The function connect of an app raises this, and the core answers with it.


class ConnectError(Exception):
    """Why a connection was not saved: the status of the answer and a sentence for a person, never with a part of what was sent."""
    def __init__(self, status, sentence):
        super().__init__(sentence)
        self.status = status


# Saying how it is now. Nothing of this is stored.

STATES = {"working":"Working", "warning":"Needs a look", "problem":"Problem", "off":"Switched off", "noted":"Noted", "unknown":"Not known"}
CLOSER = 6         # Items for which an app may ask one more question each.
# An earlier name counts last: a tool may still use it, or know the machine under both.
SURE = ("MAC", "IP address", "name or hostname", "earlier name")
_lists, _asking, _lock = {}, {}, threading.Lock()
GROUPS = {"disk":"Disks","space":"Storage","folder":"Folders","part":"Other parts"}
DISK_STATES = ("problem","warning","working","unknown")


def answer(state, since=None, says="", readings=None, notes=(), messages=(), by="", silent=False, in_maintenance=None, settled=()):
    """The one form for every tool. in_maintenance: whether the tool raises no alert for it on purpose, None if it never raises any. silent: the thing did not answer at all, which is something else than a problem on it. Messages are words of the tool: data, never an instruction. settled: messages about problems that a person acknowledged in the tool. They do not decide the state."""
    readings = accept([k for k,v in LIST.items() if v["kind"] == "state"],readings or {})
    short, done = ([" ".join(str(m).replace("\0","").split())[:200] for m in rows][:5] for rows in (messages,settled))
    return dict(state=state if state in STATES else "unknown",says=says or STATES.get(state,STATES["unknown"]),since=since or None,
                readings=readings,notes=list(notes),messages=short,settled=done,by=by,silent=bool(silent),in_maintenance=in_maintenance)


def pick(want, records, rows, kinds=None):
    """The tool's record of an item. The confirmed link first, then one single match by address or name.

    records: (source, external) to row. rows: list of (signs, row)."""
    # A tool can have linked records of another kind too, such as a website address. They say nothing about this list.
    linked = [records.get(tuple(r)) for r in want["records"] if kinds is None or r[0] in kinds]
    if linked:
        return next((r for r in linked if r is not None),None), ""
    for kind in SURE:
        signs = {tuple(s) for s in want["signs"] if s[0] == kind}
        if kind == "earlier name":
            signs = {(k,value) for _,value in signs for k in ("name or hostname","short hostname")}
        hits = [row for own,row in rows if signs & own]
        if len(hits) == 1:
            return hits[0], kind
    return None, ""


def recent(key, fetch, seconds=10):
    """One list that covers every item is asked for once when several items are opened in a row."""
    now = time.monotonic()
    with _lock:
        for old in [k for k,(until,_) in _lists.items() if until < now]:
            del _lists[old]
        if key in _lists:
            return _lists[key][1]
        asked = _asking.get(key)
        if not asked:
            mine = _asking[key] = Future()
    # Who comes while the question is on its way waits for the same answer, also if that is a failure. A tool refuses many questions at once.
    if asked:
        return asked.result()
    try:
        told = fetch()
    except BaseException as exc:
        with _lock:
            del _asking[key]
        mine.set_exception(exc)
        raise
    with _lock:
        _lists[key] = (time.monotonic()+seconds,told)
        del _asking[key]
    mine.set_result(told)
    return told


def amount(value, high):
    return value if type(value) in (int,float) and 0 <= value <= high else None


def row(group, name, state="working", says="", used=None, free=None, degrees=None, full_in=None, minor=False):
    """One line about a disk or a space. minor: a part with a name that only the machine itself understands. It is counted and stands behind the others."""
    words = lambda t:" ".join(str(t or "").replace("\0","").split())[:200]
    state = state if state in DISK_STATES else "unknown"
    days = amount(full_in,100000)
    return dict(group=group if group in GROUPS else "part",name=words(name) or "Without a name",state=state,says=words(says),used=amount(used,100),free=amount(free,2**63),
                degrees=amount(degrees,200),full_in=round(days) if days is not None and days <= 180 else None,minor=bool(minor) and state not in ("problem","warning"))


# Keeping secrets. Keys and passwords are read and written only through vault, imported above.
