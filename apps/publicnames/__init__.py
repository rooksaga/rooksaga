"""The public name service. One kind of GET request to one fixed address, and a public name is all it learns."""
import json
from pathlib import Path
import re
from ipaddress import ip_address

manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
BASE="https://cloudflare-dns.com/dns-query"
NAME=re.compile(r"(?=.{4,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")
ADDRESS={1:"A",28:"AAAA"}


def ready():
    return True


def fetch(name,kind):
    import httpx
    if not NAME.fullmatch(name):
        raise ValueError()
    with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as client, client.stream("GET",BASE,params=dict(name=name,type=kind),headers={"Accept":"application/dns-json"}) as response:
        response.raise_for_status()
        raw=bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw)>100_000:
                raise ValueError()
    return json.loads(raw)


def look(name):
    """Where a name leads: the names on the way, and the addresses at the end. Both empty if nobody outside knows it."""
    via,to=[],[]
    for kind in ("A","AAAA"):
        said=fetch(name,kind)
        # 3: there is no such name. Everything else but 0 means that it could not be found out.
        if said.get("Status")==3:
            return dict(via=[],to=[])
        if said.get("Status")!=0:
            raise ValueError()
        for row in said.get("Answer") or []:
            if row.get("type")==5:
                step=str(row["data"]).rstrip(".").lower()
                if NAME.fullmatch(step) and step not in via:
                    via.append(step)
            elif row.get("type") in ADDRESS:
                to.append(str(ip_address(row["data"])))
        if to:
            break
    return dict(via=via[:8],to=sorted(set(to))[:8])


def test_connection(settings):
    look("example.com")
    return "The public name service answers."
