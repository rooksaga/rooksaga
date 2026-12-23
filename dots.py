"""Connects the dots. No tool knows everything about a machine, but each one knows the next step: one gives its MAC address,
another turns that into an IP address, a third knows the names that lead there.

The model decides, not the tools. model/catalog.json says what a fact is called, what it means, whether it can recognize a
machine (identifies), whether it points at one (leads_to) and what a person wants to see first (glance). An app only maps to it.
Its manifest says under "dots" for each kind of record whether it "is" the machine or only "leads_to" one. This file names no tool.
An app that knows more than its discovery list offers `dots(settings)`, with the same kind of records.

Only a MAC address, a serial number or an address leads on, never a plain name. An address that two machines claim leads nowhere.
Everything is read when somebody looks, kept in memory for a few minutes and never written: what belongs in the inventory is
accepted in Discovery."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address
import logging
import threading
import time

from fastapi import Depends, HTTPException

from attributes import LIST
from reconcile import signals
from websites import host

log = logging.getLogger("rooksaga.dots")
KEEP, AGAIN = 300, 60     # Seconds: an answer, and a tool that did not answer.
ROUNDS = 6                # Steps from one tool to the next.
FOUND = {"mac":"MAC address", "number":"serial number", "address":"IP address", "dns":"domain name"}
IDENTIFIES = {k:v["identifies"] for k,v in LIST.items() if "identifies" in v}
LEADS_TO = {k:v["leads_to"] for k,v in LIST.items() if "leads_to" in v}
_told, _locks, _lock = {}, defaultdict(threading.Lock), threading.Lock()


def wrong(manifest):
    """What is not right in the mapping of an app. A build fails on it."""
    said, rules = manifest.get("dots"), manifest.get("discovery",{})
    if said is None:
        return ["dots: say for each kind of record whether it is a machine, leads to one, or leave it empty"] if rules else []
    found = []
    for source,how in said.items():
        names = set(rules.get(source,{}).get("attributes",[]))
        if source not in rules:
            found.append(f"dots: {source} is not a kind of record of this app")
        elif how not in ("is","leads_to"):
            found.append(f"dots: {source} can be a machine (is) or lead to one (leads_to)")
        elif how == "leads_to" and not names & set(LEADS_TO):
            found.append(f"dots: {source} reports nothing that leads anywhere")
    return found


def feeds(db, tenant):
    """Every connected tool that declares something. A new app is found here by itself."""
    from integrations import REGISTRY, current
    from providers import LABELS
    result = []
    for provider,app in REGISTRY.items():
        if app.manifest.get("dots") and current(db,tenant,provider)["enabled"]:
            names = app.connections() if hasattr(app,"connections") else {"":{}}
            result += [dict(provider=provider,connection=n,title=LABELS.get(provider,app.manifest["name"])+(" · "+n if n else ""),app=app)
                       for n,saved in names.items() if not saved.get("paused")]
    return result


def read(tenant, feed):
    """Asked once for everybody who looks in the next minutes. A tool that fails is left out, and that is said."""
    mark, app = (tenant,feed["provider"],feed["connection"]), feed["app"]
    with _lock:
        mine = _locks[mark]
    with mine:
        until, rows = _told.get(mark,(0,None))
        if time.monotonic() >= until:
            try:
                settings = app.config(feed["connection"]) if hasattr(app,"connections") else app.config() if hasattr(app,"config") else None
                rows = app.dots(settings) if hasattr(app,"dots") else app.discover(settings)[0]
                until = time.monotonic()+KEEP
            except Exception as exc:
                # Only the type. A message can repeat an address or an answer.
                log.warning("Reading %s to connect the dots failed: %s",feed["provider"],type(exc).__name__)
                rows, until = None, time.monotonic()+AGAIN
            _told[mark] = (until,rows)
        return rows


def signs(words, fields):
    """What a record can be recognized by, in one way of writing. words: the entries of the model that count."""
    found = set()
    for field,kind in words.items():
        value = fields.get(field)
        if not isinstance(value,str) or not value.strip():
            continue
        if kind == "mac":
            found |= {("mac",v) for k,v in signals("",{"mac":value}) if k == "MAC"}
        elif kind == "number":
            found |= {("number",field+":"+v) for k,v in signals("",{"serial":value})}
        else:
            name = host(value)
            try:
                at = ip_address(name)
                if not (at.is_loopback or at.is_unspecified or at.is_multicast or at.is_link_local):
                    found.add(("address",str(at)))
            except ValueError:
                # A name without a domain is only a name.
                if "." in name:
                    found.add(("dns",name))
    return found


def pretty(kind, value):
    return ":".join(value[i:i+2] for i in range(0,12,2)) if kind == "mac" else value


def readable(value):
    try:
        return value.encode("ascii").decode("idna") if "xn--" in value else value
    except UnicodeError:
        return value


def follow(state, told):
    """Everything known about each machine, step by step, with who said it and how it was found.

    told: (feed, rows or None). Returns signs and facts by machine."""
    from live import machine
    from reconcile import STATE
    items = [k for k in state["item"] if machine(state,k)]
    known, facts = {k:{} for k in items}, {k:[] for k in items}

    def learn(key, found, source, how):
        for sign in sorted(found):
            known[key].setdefault(sign,dict(source=source,how=how))
    for key in items:
        learn(key,signs(IDENTIFIES,state["item"][key]["fields"]),"Inventory","recorded")
    for ref,link in state["link"].items():
        if link["target"] in known and ref in state["source"]:
            learn(link["target"],signs(IDENTIFIES,state["source"][ref]["fields"]),state["source"][ref]["feed"],"confirmed record")

    left = []
    for feed,rows in told:
        for row in rows or []:
            how = feed["app"].manifest["dots"].get(row["source"])
            if how:
                left.append((feed,row,how == "leads_to",None if how == "leads_to" else state["link"].get(row["ref"])))

    def take(key, feed, row, points, how):
        if points:
            # Whatever leads here under a name is found by that name as well.
            learn(key,signs({"name":"place"},row),feed["title"],how)
        else:
            learn(key,signs(IDENTIFIES,row["fields"]),feed["title"],how)
        for field,value in row["fields"].items():
            glance = "glance" in LIST[field]
            if field not in IDENTIFIES and field not in LEADS_TO and field not in STATE.get(row["source"],()) and (glance or not points):
                facts[key].append(dict(attribute=field,value=value,source=feed["title"],how=how))

    def owner(sign):
        found = [k for k in items if sign in known[k]]
        return found[0] if len(found) == 1 else None

    def match(row, points):
        own = signs(LEADS_TO if points else IDENTIFIES,row["fields"])
        for kind in FOUND:
            found = {owner(s) for s in own if s[0] == kind}-{None}
            if len(found) > 1:
                return None
            if found:
                key = next(iter(found))
                a, b = {s for s in own if s[0] == "mac"}, {s for s in known[key] if s[0] == "mac"}
                # The same address on another network card is another machine, or an old note.
                if kind in ("address","dns") and a and b and not a & b:
                    return None
                return key, ("leads to the " if points else "same ")+FOUND[kind]
        return None
    # A record that a person confirmed needs no search. One that belongs to something else is not searched for either.
    for feed,row,points,link in left:
        if link and link["target"] in known:
            take(link["target"],feed,row,points,"confirmed record")
    left = [x for x in left if not x[3]]
    # Each round can open the way for the next one: the address that one tool adds is what another is looked up with.
    for _ in range(ROUNDS):
        rest = []
        for feed,row,points,link in left:
            hit = match(row,points)
            if hit:
                take(hit[0],feed,row,points,hit[1])
            else:
                rest.append((feed,row,points,link))
        if len(rest) == len(left):
            break
        left = rest
    return dict(signs=known,facts=facts)


def summary(state, found, key):
    """The facts about one machine, for a person or an agent. Those that the model puts first come first."""
    from inventory import parents
    hosts = [state["item"][e["target"]]["name"] for e in state["relation"].values() if e["active"] and e["name"] == "runs-on" and e["subject"] == key]
    guest = hosts or {"Virtual machine","Container"} & set(parents(state["class"],state["item"][key]["category"]))
    rows = [dict(attribute=value.split(":",1)[0] if kind == "number" else kind,value=value.split(":",1)[1] if kind == "number" else pretty(kind,value),**who)
            for (kind,value),who in found["signs"][key].items() if kind != "dns"]+found["facts"][key]
    recorded = {k:v.get("value") for k,v in state["item"][key].get("resolved",{}).items()}
    result = {}
    for row in rows:
        entry = LIST[row["attribute"]]
        # What the inventory says already stands under Attributes.
        if "glance" not in entry and recorded.get(row["attribute"]) == row["value"]:
            continue
        for value in [readable(v) for v in row["value"].split(", ")] if entry.get("list") else [row["value"]]:
            result.setdefault((row["attribute"],value),dict(row,value=value,glance=entry.get("glance",0),
                note="the cable of "+(hosts[0] if hosts else "its host") if entry.get("through_host") and guest else ""))
    return sorted(result.values(),key=lambda r:(r["glance"] or 99,r["attribute"]))


def known(tenant, state, asked):
    """Everything that is connected now, and the tools that could not be read. Never raises."""
    if not asked:
        return follow(state,[]), []
    with ThreadPoolExecutor(max_workers=min(8,len(asked))) as pool:
        told = list(zip(asked,pool.map(lambda f:read(tenant,f),asked)))
    return follow(state,told), [f["title"] for f,rows in told if rows is None]


def more(found):
    """The same signs in the form that live answers are matched by."""
    names = {"mac":"MAC","address":"IP address"}
    return {k:{(names[kind],v) for kind,v in rows if kind in names} for k,rows in found["signs"].items()}


def register_dots(app, identity, connect):
    @app.get("/inventory/dots/{ref}")
    def dots(ref: str, user=Depends(identity)):
        from inventory import resolve, snapshot
        from live import machine
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            asked = feeds(db,user.tenant) if machine(state,ref) else []
        if not asked:
            return dict(facts=[],unread=[])
        resolve(state)
        found, unread = known(user.tenant,state,asked)
        return dict(facts=summary(state,found,ref),unread=unread)
