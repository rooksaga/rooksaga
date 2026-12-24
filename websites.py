"""Read-only hypotheses from one connection's approved preview fields. No network I/O."""
from collections import defaultdict
from functools import lru_cache
from ipaddress import ip_address
import re

from providers import ABOUT, NAMES, WATCHED, WEBSITES


def host(value):
    if not isinstance(value, str):
        return ""
    value = value.strip().rstrip(".").lower()
    try:
        return str(ip_address(value))
    except ValueError:
        pass
    try:
        name = value.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    if len(name) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                                  for part in name.split(".")):
        return ""
    return name


def candidates(rows):
    dns, routes, monitors = (defaultdict(list) for _ in range(3))
    for row in rows:
        fields = row["fields"]
        if row["source"] in NAMES:
            key = host(row["name"])
            value = host(fields.get("value"))
            if key and value and fields.get("type") in ("A", "AAAA", "CNAME"):
                dns[key].append((fields["type"], value))
        elif row["source"] in WEBSITES:
            domains = fields.get("domains")
            if not isinstance(domains, str):
                continue
            for domain in domains.split(","):
                key = host(domain)
                if key:
                    routes[key].append(row)
        elif row["source"] in WATCHED:
            key = host(fields.get("address"))
            if key:
                monitors[key].append(row)

    dns = {key: sorted(set(values)) for key, values in dns.items()}

    @lru_cache(maxsize=1024)
    def follow(name):
        chain = []
        seen = set()
        while name in dns:
            if name in seen or len(seen) >= 12:
                return chain, "", "Alias loop or depth limit"
            seen.add(name)
            answers = dns[name]
            chain.append([name, answers[:12]])
            if len(answers) != 1:
                return chain, "", "Multiple DNS answers"
            kind, name = answers[0]
            if kind != "CNAME":
                break
        return chain, name, ""

    result = []
    for name in sorted(dns.keys() | routes.keys(), key=lambda key: (key not in routes, key)):
        chain, _, warning = follow(name)
        paths = []
        for route in routes.get(name, []):
            fields = route["fields"]
            backend = host(fields.get("backend"))
            via, endpoint, issue = follow(backend)
            matches = monitors.get(endpoint, []) if endpoint else []
            paths.append(dict(ref=route["ref"], backend=backend, protocol=fields.get("protocol"),
                              port=fields.get("port"), via=via, warning=issue,
                              matches=[dict(name=r["name"], linked=r.get("linked") if r.get("unchanged") else None)
                                       for r in matches[:5]], count=len(matches)))
        result.append(dict(name=name, dns=chain, warning=warning, routes=paths))
    return result


def connect(state, index, proposals):
    """The machine behind a website address, if exactly one item has the address that the proxy sends requests to."""
    from inventory import retired
    from reconcile import steady
    found, names = [], routes_by_name(state)
    for row in proposals:
        route = row["linked"]
        if row["source"] not in WEBSITES or not route or not steady(state,row) or retired(state,route):
            continue
        behind, why = leads(state,index,names,row["raw"],route)
        known = {e["target"] for e in state["relation"].values() if e["active"] and e["subject"] == route}
        if behind and behind not in known:
            found.append(dict(guest=route,host=behind,name="depends on",ports=[],was=[],previous=[],why=why,sure=True))
    return found


def routes_by_name(state):
    """Every website name of an accepted route. A name on two routes leads nowhere."""
    from inventory import retired
    names = defaultdict(set)
    for ref,link in state["link"].items():
        row = state["source"].get(ref,{})
        if link.get("target") and row.get("source") in WEBSITES and not retired(state,link["target"]):
            for name in str((row.get("raw") or row["fields"]).get("domains") or "").split(","):
                if host(name):
                    names[host(name)].add(link["target"])
    return names


def names_of(row):
    return [n for n in map(host,str(row["raw"].get("domains") or "").split(",")) if n]


def leads(state, index, names, raw, route=""):
    """What answers for a website: the one machine with the address behind it, or the website that visitors are sent on to."""
    from inventory import parents, retired
    if on := host(raw.get("redirects_to")):
        there = names.get(on,set())-{route}
        return (next(iter(there)),"The address that visitors are sent on to") if len(there) == 1 else ("","")
    try:
        address = str(ip_address(host(raw.get("backend"))))
    except ValueError:
        return "", ""
    behind = [k for k in index.get(("IP address",address),()) if k != route and not retired(state,k)
              and "Compute" in parents(state["class"],state["item"][k]["category"])]
    return (behind[0],"IP address") if len(behind) == 1 else ("","")


def preview(rows, complete, state, waiting=False):
    """Use original provider semantics, excluding ignored fields and decisions."""
    evidence = []
    for row in rows:
        kind = row["source"]
        if kind not in ABOUT:
            continue
        mapping = state["mapping"].get(kind, {})
        if mapping.get("category") == "Skip":
            continue
        names = mapping.get("fields", {})
        fields = {k:v for k,v in row.get("raw", row["fields"]).items() if names.get(k) != "Skip"}
        evidence.append(dict(row, fields=fields))
    return dict(complete=complete, waiting=waiting, candidates=candidates(evidence))
