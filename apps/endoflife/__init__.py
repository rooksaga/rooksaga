"""The public list endoflife.date. Two kinds of GET requests to one fixed address, and a product name is all it learns."""
import json
from pathlib import Path
import re

manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
# What people call the list, and where the page of a product is.
LABEL="endoflife.date"
PAGE="https://endoflife.date/"
BASE="https://endoflife.date/api/v1/products/"
NAME=re.compile(r"[a-z0-9][a-z0-9.+_-]{0,80}")
DAY=re.compile(r"\d{4}-\d\d-\d\d")


def ready():
    return True


def fetch(product=""):
    import httpx
    if product and not NAME.fullmatch(product):
        raise ValueError()
    with httpx.Client(timeout=15,trust_env=False,follow_redirects=False) as client, client.stream("GET",BASE+product,headers={"Accept":"application/json"}) as response:
        response.raise_for_status()
        raw=bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw)>4_000_000:
                raise ValueError()
    return json.loads(raw)["result"]


def text(value,most=120):
    if not isinstance(value,str) or "\0" in value:
        raise ValueError()
    return " ".join(value.split())[:most]


def products():
    """Every product with the names it is known by."""
    rows=[dict(name=p["name"],label=text(p["label"]),aliases=[text(a) for a in p.get("aliases") or []]) for p in fetch() if NAME.fullmatch(p["name"])]
    if not rows:
        raise ValueError()
    return rows


def versions(product):
    """Per version line: until when it gets security updates. A line without a date only says yes or no."""
    said=fetch(product)
    rows=[]
    for r in said["releases"]:
        ends=r.get("eolFrom")
        if ends is not None and not DAY.fullmatch(str(ends)) or type(r.get("isEol")) not in (bool,type(None)):
            raise ValueError()
        rows.append(dict(name=text(r["name"],40),ends=ends,ended=r.get("isEol"),newest=text((r.get("latest") or {}).get("name") or "",40)))
    return dict(label=text(said["label"]),releases=rows)


def test_connection(settings):
    return f"The list answers and knows {len(products())} products."
