"""The names in a public library of device types. One GET request to one fixed address, always for the whole list."""
import json
from pathlib import Path
import re

manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
URL="https://api.github.com/repos/netbox-community/devicetype-library/git/trees/master?recursive=1"
FILE=re.compile(r"device-types/([^/]{1,80})/([^/]{1,120})\.ya?ml")
LEAST=1000


def ready():
    return True


def fetch():
    import httpx
    with httpx.Client(timeout=30,trust_env=False,follow_redirects=False) as client, client.stream("GET",URL,headers={"Accept":"application/vnd.github+json"}) as response:
        response.raise_for_status()
        raw=bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw)>40_000_000:
                raise ValueError()
    return json.loads(raw)


def names():
    """Maker and model of every device. A list that is cut off or far too short is refused, so the one before stays."""
    said=fetch()
    if said.get("truncated") is not False:
        raise ValueError()
    rows=set()
    for entry in said["tree"]:
        found=FILE.fullmatch(entry["path"]) if entry.get("type")=="blob" else None
        if found and found[0].isprintable():
            maker,model=found.groups()
            # Some files begin with the name of the maker, and that is said already.
            rows.add((maker,re.sub("^"+re.escape(maker)+r"[ _-]+(?=.)","",model,flags=re.I)))
    if len(rows)<LEAST:
        raise ValueError()
    return sorted(rows)


def test_connection(settings):
    return f"The library answers and knows {len(names())} devices."
