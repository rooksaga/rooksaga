"""Connects the dots. No tool knows everything about a machine, but each one knows the next step:
one gives its MAC address, another turns that into an IP address and a switch port, a third knows the names that lead there.

Only a MAC or IP address leads on, never a name. An address that two machines claim leads nowhere. Everything is read when
somebody looks, kept in memory for a few minutes and never written: what belongs in the inventory is accepted in Discovery."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import time

from fastapi import Depends, HTTPException

from reconcile import signals
from websites import host

log = logging.getLogger("rooksaga.dots")
KEEP, AGAIN = 300, 60     # Seconds: an answer, and a tool that did not answer.
MOST = 12                 # Names in one answer.
STRONG = ("MAC", "IP address")
MACHINES = {"pve_nodes","pve_qemu","pve_lxc","unifi_devices","unifi_clients","hosts"}
_told, _locks, _lock = {}, defaultdict(threading.Lock), threading.Lock()


def lists(provider, connection):
    """All records of one tool, and by reference where each is plugged in."""
    from apps import node64, proxmox, unifi
    import discovery
    if provider == "node64":
        return discovery.discover()[0], {}
    if provider == "proxmox":
        return proxmox.discover(proxmox.config(connection))[0], {}
    if provider == "unifi":
        rows, _, wired = unifi.read(unifi.config(connection))
        by_ref, by_mac = {r["ref"]:r for r in rows}, {c["mac"]:c for c in wired}
        plug = {}
        for r in rows:
            c = by_mac.get(r["external"]) if r["source"] == "unifi_clients" else dict(uplink=r.get("uplink"),port=r.get("port"),network=None) if r["source"] == "unifi_devices" else None
            if c and c["uplink"] in by_ref:
                plug[r["ref"]] = dict(switch=by_ref[c["uplink"]]["name"],port=c["port"],network=by_ref[c["network"]]["name"] if c["network"] in by_ref else "")
        return rows, plug
    return [], {}


def read(tenant, source):
    """Asked once for everybody who looks in the next minutes. A tool that fails is left out, and that is said."""
    mark = (tenant,source["provider"],source["connection"])
    with _lock:
        mine = _locks[mark]
    with mine:
        until, told = _told.get(mark,(0,None))
        if time.monotonic() >= until:
            try:
                told = lists(source["provider"],source["connection"])
                until = time.monotonic()+KEEP
            except Exception as exc:
                # Only the type. A message can repeat an address or an answer.
                log.warning("Reading %s to connect the dots failed: %s",source["provider"],type(exc).__name__)
                told, until = None, time.monotonic()+AGAIN
            _told[mark] = (until,told)
        return told


def gather(tenant, able):
    asked = [s for s in able if s["provider"] in ("node64","proxmox","unifi")]
    if not asked:
        return []
    with ThreadPoolExecutor(max_workers=len(asked)) as pool:
        return [(s["title"],told) for s,told in zip(asked,pool.map(lambda s:read(tenant,s),asked))]


def strong(name, fields):
    return {s for s in signals(name,fields) if s[0] in STRONG}


def pretty(sign):
    kind, value = sign
    return ":".join(value[i:i+2] for i in range(0,12,2)) if kind == "MAC" else value


def readable(name):
    try:
        return name.encode("ascii").decode("idna")
    except UnicodeError:
        return name


def follow(state, told):
    """What is known about each machine, step by step, with who said it and how it was found."""
    from live import machine
    items = [k for k in state["item"] if machine(state,k)]
    signs = {k:{} for k in items}       # Sign to where it came from. The first one that said it stays.
    plugs, names = {k:[] for k in items}, {k:{} for k in items}
    rows = [(title,r,got[1].get(r["ref"])) for title,got in told if got for r in got[0]]

    def learn(key, row, title, how):
        for sign in sorted(strong(row["name"],row["fields"])):
            signs[key].setdefault(sign,dict(source=title,how=how))
    for key in items:
        for sign in sorted(strong(state["item"][key]["name"],state["item"][key]["fields"])):
            signs[key][sign] = dict(source="Inventory",how="recorded")
    for ref,link in state["link"].items():
        if link["target"] in signs and ref in state["source"]:
            learn(link["target"],state["source"][ref],state["source"][ref]["feed"],"confirmed record")
    left = []
    for title,row,plug in rows:
        if row["source"] not in MACHINES:
            continue
        link = state["link"].get(row["ref"])
        key = link and link["target"]
        if key in signs:
            learn(key,row,title,"confirmed record")
            if plug:
                plugs[key].append(dict(plug,source=title,how="confirmed record"))
        elif not link:
            left.append((title,row,plug))

    def owner(sign):
        found = [k for k in items if sign in signs[k]]
        return found[0] if len(found) == 1 else None
    # Each round can open the way for the next one: the IP address that UniFi adds is what Node64 is looked up with.
    for _ in range(4):
        rest = []
        for title,row,plug in left:
            own = strong(row["name"],row["fields"])
            hit = None
            for kind in STRONG:
                found = {owner(s) for s in own if s[0] == kind}-{None}
                if found:
                    hit = (next(iter(found)),kind) if len(found) == 1 else None
                    break
            if hit and hit[1] == "IP address":
                macs, known = {s for s in own if s[0] == "MAC"}, {s for s in signs[hit[0]] if s[0] == "MAC"}
                # The same IP address on another network card is another machine, or an old note.
                if macs and known and not macs & known:
                    hit = None
            if not hit:
                rest.append((title,row,plug))
                continue
            how = "same "+("MAC address" if hit[1] == "MAC" else "IP address")
            learn(hit[0],row,title,how)
            if plug:
                plugs[hit[0]].append(dict(plug,source=title,how=how))
        if len(rest) == len(left):
            break
        left = rest

    records = {}
    for title,row,_ in rows:
        if row["source"] == "records" and row["fields"].get("type") in ("A","AAAA"):
            records.setdefault(host(row["name"]),set()).add(host(row["fields"].get("value")))
    for title,row,_ in rows:
        if row["source"] == "routes" and isinstance(row["fields"].get("domains"),str):
            backend = host(row["fields"].get("backend"))
            places = records.get(backend,{backend})
            key = owner(("IP address",next(iter(places)))) if len(places) == 1 else None
            if key:
                for name in row["fields"]["domains"].split(","):
                    names[key].setdefault(readable(name.strip()),dict(source=title,port=row["fields"].get("port")))
    return dict(signs=signs,plugs=plugs,names=names)


def summary(state, found, key):
    """The facts about one machine for a person or an agent."""
    from inventory import parents
    facts = []
    for kind,label in (("MAC","MAC address"),("IP address","IP address")):
        rows = [(pretty(s),w) for s,w in found["signs"][key].items() if s[0] == kind]
        facts += [dict(what=label,value=v,source=w["source"],how=w["how"]) for v,w in rows[:4]]
    host_of = [state["item"][e["target"]]["name"] for e in state["relation"].values() if e["active"] and e["name"] == "runs-on" and e["subject"] == key]
    guest = {"Virtual machine","Container"} & set(parents(state["class"],state["item"][key]["category"]))
    seen = set()
    for p in found["plugs"][key]:
        where = p["switch"]+(f", port {p['port']}" if p["port"] else "")
        if where not in seen:
            seen.add(where)
            facts.append(dict(what="Switch port" if p["port"] else "Switch",value=where+(f" (the cable of {host_of[0]})" if host_of else " (the cable of its host)" if guest else ""),source=p["source"],how=p["how"]))
        if p["network"] and p["network"] not in seen:
            seen.add(p["network"])
            facts.append(dict(what="Network",value=p["network"],source=p["source"],how=p["how"]))
    names = found["names"][key]
    if names:
        by = next(iter(names.values()))["source"]
        facts.append(dict(what="Domain name" if len(names) == 1 else "Domain names",value=", ".join(sorted(names)[:MOST])+(f" and {len(names)-MOST} more" if len(names) > MOST else ""),
                          source=by,how="leads to the IP address" if len(names) == 1 else "lead to the IP address"))
    return facts


def known(tenant, state, able):
    """Everything that is connected now, and the tools that could not be read. Never raises."""
    told = gather(tenant,able)
    return follow(state,told), [title for title,got in told if got is None]


def register_dots(app, identity, connect):
    @app.get("/inventory/dots/{ref}")
    def dots(ref: str, user=Depends(identity)):
        from inventory import snapshot
        from live import able, machine
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            asked = able(db,user.tenant) if machine(state,ref) else []
        if not asked:
            return dict(facts=[],unread=[])
        found, unread = known(user.tenant,state,asked)
        return dict(facts=summary(state,found,ref),unread=unread)
