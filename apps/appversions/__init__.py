"""Applications that tell everybody their version. One GET request without a key, to a name that a tool reported.

known.json lists them: the page, what its answer has to say, and where the version stands. A new one needs no code."""
import json
import re
from pathlib import Path

manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
KNOWN={k["software"]:k for k in json.loads((Path(__file__).parent/"known.json").read_text())}
NAME=re.compile(r"(?=.{4,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")
VERSION=re.compile(r"[0-9][0-9A-Za-z.~+-]{0,40}")


def ready():
    return True


def fetch(name,path):
    """The answer as a dictionary, or None if this page is not there or is something else. Raises if nobody answered at all."""
    import httpx
    if not NAME.fullmatch(name):
        raise ValueError()
    with httpx.Client(timeout=6,trust_env=False,follow_redirects=False) as client, client.stream("GET",f"https://{name}{path}",headers={"Accept":"application/json"}) as response:
        if response.status_code>=500:
            response.raise_for_status()
        if response.status_code!=200:
            return None
        raw=bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw)>50_000:
                return None
    try:
        said=json.loads(raw)
    except ValueError:
        return None
    return said if isinstance(said,dict) else None


def fits(rule,said):
    """The version, if this really is the answer of that application."""
    if not said or any(said.get(k)!=v for k,v in rule["is"].items()):
        return ""
    parts=[said.get(k) for k in rule["version"]]
    # Several parts are whole numbers, one part is a text.
    if any(isinstance(p,bool) or not isinstance(p,int if len(parts)>1 else str) for p in parts):
        return ""
    version=".".join(str(p) for p in parts)
    return version if VERSION.fullmatch(version) else ""


def look(name,first=""):
    """(software, version), or two empty texts if nothing known answers there. first: what answered the last time."""
    for rule in sorted(KNOWN.values(),key=lambda r:r["software"]!=first):
        if version:=fits(rule,fetch(name,rule["path"])):
            return rule["software"],version
    return "",""


def test_connection(settings):
    return f"Knows {len(KNOWN)} applications: {', '.join(KNOWN)}."
