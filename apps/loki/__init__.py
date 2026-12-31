"""Counts and messages from one Loki log server. GET requests to four paths, nothing else, and no message is kept."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from apps.kit import answer, pick, recent, signals
from apps.saved import Saved

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text())
LABEL = "Loki"
WRONG = "Check the address. Use https, or http with an address inside your own network."
saved = Saved("loki","LOKI_PRIVATE_DIR")
key_path, ready, connections, config = saved.key_path, saved.ready, saved.connections, saved.config
# It says what a machine complains about, not whether it works. So it is not asked for the first page or for neighbours.
WIDE = False
PATHS = {"label/host/values","query","query_range","series"}
BAD, SOME = ("error","err","critical","crit","fatal","emerg","emergency","alert","severe","panic"), ("warn","warning")
LARGEST, LINES = 4_000_000, 500


def validate(values):
    address = values["endpoint"].strip().rstrip("/")
    if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?",address):
        raise ValueError()
    url = urlsplit(address)
    if (url.port or 443) > 65535:
        raise ValueError()
    if url.scheme == "http":
        # Unprotected only where nobody outside can listen.
        ip = ip_address(url.hostname)
        if not ip.is_private or ip.is_link_local or ip.is_loopback or ip.is_unspecified:
            raise ValueError()
    return dict(endpoint=address,cluster="")


def save_key(settings):
    saved.store({"":settings})


def card():
    """One server, so the card says its address and not a list of connections."""
    return dict(endpoint=config()["endpoint"])


def ask(settings, path, **query):
    import httpx
    if path not in PATHS:
        raise ValueError()
    with httpx.Client(timeout=8,trust_env=False,follow_redirects=False) as client, \
            client.stream("GET",settings["endpoint"]+"/loki/api/v1/"+path,params=query) as response:
        response.raise_for_status()
        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw) > LARGEST:
                raise ValueError()
    data = json.loads(raw)
    if data["status"] != "success":
        raise ValueError()
    return data["data"]


def moment(when):
    return str(int(when.timestamp()))+"000000000"


def hosts(settings):
    """Names of the machines that sent something in the last day."""
    now = datetime.now(timezone.utc)
    found = ask(settings,"label/host/values",start=moment(now-timedelta(days=1)),end=moment(now)) or []
    return [h for h in found if isinstance(h,str) and 0 < len(h) <= 255][:2000]


def containers(settings, start, end):
    """Machine to the containers that wrote something in this time, each with the name and version of its image if the collector
    sends them. Only these labels are read, never a line."""
    found = {}
    for row in ask(settings,"series",**{"match[]":'{container=~".+",host=~".+"}'},start=moment(start),end=moment(end)):
        host, name = row["host"], row["container"]
        if all(isinstance(v,str) and 0 < len(v) <= 255 and v.isprintable() for v in (host,name)):
            said = found.setdefault(host,{}).setdefault(name,(set(),set()))
            for values,label in zip(said,("image","image_version")):
                if isinstance(v := row.get(label),str) and 0 < len(v) <= 120 and v.isprintable():
                    values.add(v)
    # Two versions within one day are an update. Which one came last is seen with the next look.
    one = lambda values:next(iter(values)) if len(values) == 1 else ""
    return {h:{n:[one(v) for v in said] for n,said in sorted(names.items())[:500]} for h,names in sorted(found.items())[:2000]}


def test_connection(_):
    return f"The log server answers. {len(hosts(config()))} machines sent something in the last day."


def match(settings, wanted):
    """Item to the one machine with its name. Two with the same name are none."""
    names = recent(("loki-hosts",settings["endpoint"]),lambda:hosts(settings),60)
    rows = [(signals(h,{}),h) for h in names]
    return {k:h for k,w in wanted.items() if (h := pick(dict(w,records=[]),{},rows)[0])}


def live(settings, wanted):
    found = match(settings,wanted)
    if not found:
        return {}
    data = recent(("loki",settings["endpoint"]),lambda:ask(settings,"query",query='sum by (host,detected_level) (count_over_time({host=~".+"}[1h]))'))
    counts = {}
    for r in data["result"]:
        level = str(r["metric"].get("detected_level","")).casefold()
        of = counts.setdefault(r["metric"].get("host"),[0,0,0])
        of[0 if level in BAD else 1 if level in SOME else 2] += int(float(r["value"][1]))
    said = {}
    for key,host in found.items():
        bad, some, rest = counts.get(host,(0,0,0))
        total = bad+some+rest
        said[key] = answer("noted",says=(f"{bad} error{'' if bad == 1 else 's'} in the last hour" if bad else "No errors in the last hour") if total else "Nothing arrived in the last hour",
                           notes=([f"{some} warning{'' if some == 1 else 's'}"] if some else [])+([f"{total} lines"] if total else [])+["Found by the name "+host])
    return said


def lines(settings, host, minutes):
    """The newest errors and warnings of one machine, unfiltered. Only for the one place that filters them.
    A week is read day by day. Otherwise one loud hour would hide the other days. Also says whether there was more."""
    now = datetime.now(timezone.utc)
    days = max(1,minutes//1440)
    part = timedelta(minutes=minutes)/days
    spans = [(now-part*(n+1),now-part*n) for n in range(days)]
    # The name comes from the log server's own list, and is still written as a quoted text.
    query = "{host="+json.dumps(host)+'} | detected_level=~"(?i)('+"|".join(BAD+SOME)+')"'
    with ThreadPoolExecutor(3) as pool:
        parts = list(pool.map(lambda s:ask(settings,"query_range",query=query,start=moment(s[0]),end=moment(s[1]),limit=LINES,direction="backward")["result"],spans))
    rows = []
    for stream in (s for p in parts for s in p):
        labels = stream["stream"]
        level = str(labels.get("detected_level","")).casefold()
        where = str(labels.get("container") or labels.get("unit") or labels.get("service_name") or "")[:80]
        rows += [(int(at),where,"error" if level in BAD else "warning",str(text)) for at,text,*_ in stream["values"]]
    return sorted(rows,reverse=True)[:LINES*days], any(sum(len(s["values"]) for s in p) >= LINES for p in parts)
