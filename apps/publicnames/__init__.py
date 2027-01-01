"""The public name service. One kind of GET request to one fixed address, and a public name is all it learns."""
import json
from pathlib import Path
import re
from ipaddress import ip_address

manifest=json.loads((Path(__file__).parent/"manifest.json").read_text())
BASE="https://cloudflare-dns.com/dns-query"
NAME=re.compile(r"(?=.{4,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")
ADDRESS={1:"A",28:"AAAA"}
MAIL={"MX":15,"TXT":16}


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


def said(name,kind):
    """The records of one kind. None if there is no such name. Everything else that is no answer could not be found out."""
    answer=fetch(name,kind)
    if answer.get("Status")==3:
        return None
    if answer.get("Status")!=0:
        raise ValueError()
    return answer.get("Answer") or []


def look(name):
    """Where a name leads: the names on the way, and the addresses at the end. Both empty if nobody outside knows it."""
    via,to=[],[]
    for kind in ("A","AAAA"):
        rows=said(name,kind)
        if rows is None:
            return dict(via=[],to=[])
        for row in rows:
            if row.get("type")==5:
                step=str(row["data"]).rstrip(".").lower()
                if NAME.fullmatch(step) and step not in via:
                    via.append(step)
            elif row.get("type") in ADDRESS:
                to.append(str(ip_address(row["data"])))
        if to:
            break
    return dict(via=via[:8],to=sorted(set(to))[:8])


def mail(name):
    """Where the mail of a domain arrives, how many SPF records it has, and what its DMARC record asks others to do with forged mail.
    The other texts of a domain can hold private codes. They are dropped here."""
    def texts(at,word):
        found=["".join(re.findall(r'"([^"]*)"',str(r["data"]))) or str(r["data"]) for r in said(at,"TXT") or [] if r.get("type")==MAIL["TXT"]]
        return [t for t in found if re.match(word+r"\s*(;|\s|$)",t,re.I)]
    to=[]
    for row in said(name,"MX") or []:
        if row.get("type")==MAIL["MX"]:
            weight,host=str(row["data"]).split()
            to.append((int(weight),host.rstrip(".").lower()))
    policy=""
    # Without a record of its own a domain follows the one above it.
    parts=name.split(".")
    for n in range(len(parts)-1):
        if found:=texts("_dmarc."+".".join(parts[n:]),"v=DMARC1"):
            tags=dict((k.strip().lower(),v.strip().lower()) for k,_,v in (t.partition("=") for t in found[0].split(";")))
            wish=(n and tags.get("sp")) or tags.get("p")
            # Two of them count as none.
            policy="" if len(found)>1 else wish if wish in ("quarantine","reject") else "none"
            break
    # One dot alone says that the domain takes no mail.
    return dict(mx=[h for _,h in sorted(to) if NAME.fullmatch(h)][:8],spf=len(texts(name,"v=spf1")),dmarc=policy)


def test_connection(settings):
    look("example.com")
    return "The public name service answers."
