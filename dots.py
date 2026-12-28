"""Connects the dots. No tool knows everything about a machine, but each one knows the next step: one gives its MAC address,
another turns that into an IP address, a third knows the names that lead there.

The model decides, not the tools. model/catalog.json says what a fact is called, what it means, whether it can recognize a
machine (identifies), whether it points at one (leads_to) and what a person wants to see first (glance). An app only maps to it.
Its manifest says under "dots" what each kind of record is: it "is" a machine, it is something of its "own" such as a network,
it only "leads_to" one, or it is a mere "part" of the tool. Only the first two are ever a question. This file names no tool.
An app that knows more than its discovery list offers `dots(settings)`, with the same kind of records.

Only a MAC address, a serial number or an address leads on, never a plain name. An address that two machines claim leads nowhere.
What stays the same for a while is kept in the database with its source, the reason and the time: a machine that is switched off
keeps its address and its port. How a machine is right now is asked live and never kept (live.py). The model knows which is which.
Nothing here changes the inventory. The tools are read after each check of a source, and when somebody opens a machine and the
last reading is older than an hour."""
from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address, ip_network
from itertools import product
import logging
import threading
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

import hours
import planned
from providers import NAMES, WATCHED
from attributes import LIST, agreed, gate
from reconcile import signals
from websites import host

log = logging.getLogger("rooksaga.dots")
HOUR, AGAIN = timedelta(hours=1), timedelta(minutes=5)     # After a complete reading, and after a tool that did not answer.
ROUNDS = 6                # Steps from one tool to the next.
FOUND = {"mac":"MAC address", "number":"serial number", "address":"IP address", "dns":"domain name"}
IDENTIFIES = {k:v["identifies"] for k,v in LIST.items() if "identifies" in v}
LEADS_TO = {k:v["leads_to"] for k,v in LIST.items() if "leads_to" in v}


def wrong(manifest):
    """What is not right in the mapping of an app. A build fails on it."""
    said, rules = manifest.get("dots"), manifest.get("discovery",{})
    if said is None:
        return ["dots: say for each kind of record whether it is a machine, leads to one, or leave it empty"] if rules else []
    found = [f"dots: say what {source} is. Without it, a person would be asked about every single one" for source in rules if source not in said]
    for source,how in said.items():
        names = set(rules.get(source,{}).get("attributes",[]))
        if source not in rules:
            found.append(f"dots: {source} is not a kind of record of this app")
        elif how not in ("is","own","leads_to","part"):
            found.append(f"dots: {source} can be a machine (is), a thing of its own (own), lead to one (leads_to) or be a part of the tool (part)")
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
    from own_report import feed
    from inside import feed as looked_into
    from applications import feed as running
    from signins import feed as signed_in
    from subscribed import feed as subscribed_to
    from versions import feed as planned_versions
    return result+[f for f in (feed(db,tenant),running(db,tenant),signed_in(db,tenant),subscribed_to(db,tenant),looked_into(db,tenant),planned_versions(db,tenant)) if f]


def read(feed):
    """All records of one tool. None if it did not answer, which says nothing about the machines."""
    app = feed["app"]
    try:
        settings = app.config(feed["connection"]) if hasattr(app,"connections") else app.config() if hasattr(app,"config") else None
        rows = app.dots(settings) if hasattr(app,"dots") else app.discover(settings)[0]
        odd = 0
        for i,row in enumerate(rows):
            good, refused = gate(row["fields"])
            odd += len(refused)
            # A name service says under which name something is found inside. Its app does not have to repeat that.
            rows[i] = dict(row,fields=good | ({"local_names":row["name"]} if row["source"] in NAMES else {}))
        if odd:
            log.info("%s reported %s values that do not fit the model",feed["provider"],odd)
        return rows
    except Exception as exc:
        # Only the type. A message can repeat an address or an answer.
        log.warning("Reading %s to connect the dots failed: %s",feed["provider"],type(exc).__name__)
        return None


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


def follow(state, told, before=None):
    """Everything known about each machine, step by step, with who said it and how it was found.

    told: (feed, rows or None). before: what was known earlier, by machine. It helps where a tool is silent or a machine is
    switched off, but only after everything that is seen now. Returns signs and facts by machine."""
    from live import machine
    from reconcile import STATE
    from inventory import retired
    from named import another
    # Machines are recognized by what is reported. Anything else only if the record names its CI, such as the version of an application.
    named = {row["item"] for _,rows in told for row in rows or [] if row.get("item")}
    items = [k for k in state["item"] if machine(state,k) or k in named and not retired(state,k)]
    known, facts = {k:{} for k in items}, {k:[] for k in items}

    def learn(key, found, source, how, **more):
        for sign in sorted(found):
            known[key].setdefault(sign,dict(source=source,how=how,**more))
    for key in items:
        learn(key,signs(IDENTIFIES,state["item"][key]["fields"]),"Inventory","recorded",own=True)
    for ref,link in state["link"].items():
        if link["target"] in known and ref in state["source"]:
            learn(link["target"],signs(IDENTIFIES,state["source"][ref]["fields"]),state["source"][ref]["feed"],"confirmed record",own=True)

    def ours(row):
        """What a person linked. A number that was given to another machine says nothing about the old one."""
        link = state["link"].get(row["ref"])
        return dict(link,target="") if link and link["target"] and another(state["source"][row["ref"]],row) else link

    left = []
    for feed,rows in told:
        for row in rows or []:
            how = feed["app"].manifest["dots"].get(row["source"])
            if how in ("is","leads_to"):
                left.append((feed,row,how == "leads_to",None if how == "leads_to" else {"target":row["item"]} if row.get("item") else ours(row)))

    def take(key, feed, row, points, how):
        if points and row["source"] not in WATCHED:
            # Whatever leads here under a name is found by that name as well. A check can be called anything.
            learn(key,signs({"name":"place"},row),feed["title"],how)
        elif not points:
            learn(key,signs(IDENTIFIES,row["fields"]),feed["title"],how)
        for field,value in row["fields"].items():
            glance = "glance" in LIST[field]
            # A number is compared without case, but kept as the device writes it.
            if IDENTIFIES.get(field,"number") == "number" and field not in LEADS_TO and field not in STATE.get(row["source"],()) and LIST[field]["kind"] != "state" and (glance or not points):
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
            take(link["target"],feed,row,points,row.get("how") or "confirmed record")
    left = [x for x in left if not x[3]]

    def rounds():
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
            left[:] = rest
    rounds()
    seen = {sign for own in known.values() for sign in own}
    for key,rows in (before or {}).items():
        if key in known:
            # The same tool names another one now, so the old one no longer counts.
            fresh = {(attribute(sign)[0],who["source"]) for sign,who in known[key].items()}
            for f in rows:
                if f["attribute"] in IDENTIFIES and (f["attribute"],f["source"]) not in fresh:
                    learn(key,signs(IDENTIFIES,{f["attribute"]:f["value"]})-seen,f["source"],f["how"],old=True)
    rounds()
    return dict(signs=known,facts=facts)


def attribute(sign):
    """How the model calls a sign, and its value in the usual way of writing."""
    kind, value = sign
    return tuple(value.split(":",1)) if kind == "number" else (kind,pretty(kind,value))


def reported(found):
    """What the tools say now: (machine, attribute, value, source) to the reason. Without what the inventory says itself."""
    result = {}
    for key,rows in found["signs"].items():
        for sign,who in rows.items():
            if sign[0] not in ("dns","number") and not who.get("own") and not who.get("old"):
                name, value = attribute(sign)
                result[key,name,value,who["source"]] = who["how"]
    for key,rows in found["facts"].items():
        for f in rows:
            for value in f["value"].split(", ") if LIST[f["attribute"]].get("list") else [f["value"]]:
                result.setdefault((key,f["attribute"],value,f["source"]),f["how"])
    return result


PRIVATE = {"serial"}      # Shown to administrators only.


def having(facts, name):
    """The machines that a tool says this about."""
    return {key for key,rows in facts.items() if any(f["attribute"] == name for f in rows)}


def open_to(facts, boss):
    return facts if boss else {k:[f for f in rows if f["attribute"] not in PRIVATE] for k,rows in facts.items()}


def stored(db, tenant):
    """What is known about each machine from the database, newest state of each fact, without those that are gone."""
    result, last = {}, {}
    for r in db.execute("""SELECT source,max(recorded_at) AS at FROM fact_reading,jsonb_each(sources) AS s(source,n)
            WHERE tenant=%s AND n<>'null'::jsonb GROUP BY source""",(tenant,)).fetchall():
        last[r["source"]] = r["at"]
    for r in db.execute("""SELECT DISTINCT ON (item,attribute,source,value) item,attribute,value,source,how,state,recorded_at
            FROM ci_fact WHERE tenant=%s ORDER BY item,attribute,source,value,id DESC""",(tenant,)).fetchall():
        if r["state"] != "gone":
            result.setdefault(r["item"],[]).append(dict(r,last_seen=last.get(r["source"],r["recorded_at"]) if r["state"] == "seen" else r["recorded_at"]))
    return result


def opened(state, facts):
    """Where people open each CI: what is written down, and what a tool sees now. The model says which attributes open something."""
    opens = [k for k,entry in LIST.items() if entry.get("opens")]
    result = {}
    for key,item in state["item"].items():
        said = [item["fields"].get(k) for k in opens]+[f["value"] for f in facts.get(key,[]) if f["attribute"] in opens and f["state"] == "seen"]
        if names := {readable(n.strip()) for v in said if isinstance(v,str) for n in v.split(",") if n.strip()}:
            result[key] = sorted(names,key=str.casefold)
    return result


def changes(state, found, before, titles, unread):
    """Only what is new or different since the last reading."""
    now, result = reported(found), []
    owner = {}
    for key,rows in found["signs"].items():
        for sign,who in rows.items():
            if not who.get("old"):
                owner.setdefault(attribute(sign),key)
    one = {(key,name,source) for key,name,_,source in now if not LIST[name].get("list")}
    known = {(key,f["attribute"],f["value"],f["source"]):f for key,rows in before.items() for f in rows}
    for fact,how in now.items():
        if fact not in known or (known[fact]["state"],known[fact]["how"]) != ("seen",how):
            result.append((*fact,how,"seen"))
    for fact,f in known.items():
        key, name, value, source = fact
        if fact in now or source in unread or (source,name) in unread:
            continue
        # Gone: the tool is disconnected, something else took its place, or the setting that led here was removed.
        gone = (source not in titles or key not in found["signs"] or (key,name,source) in one or f["how"].startswith("leads ")
                or owner.get((name,value),key) != key)
        if gone or f["state"] == "seen":
            result.append((*fact,f["how"],"gone" if gone else "unseen"))
    return result


def due(db, tenant, asked):
    """True if the tools should be read again. None if they never were."""
    last = db.execute("SELECT sources,recorded_at FROM fact_reading WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    if not last:
        return None
    age = datetime.now(timezone.utc)-last["recorded_at"]
    return set(last["sources"]) != {f["title"] for f in asked} or age > (AGAIN if None in last["sources"].values() else HOUR)


def refresh(connect, tenant, wait=False, started=None):
    """Reads every connected tool once and keeps what changed. Two readings never run at the same time: this one begins when the other
    has ended, so it knows everything that was saved before it was asked for. wait: one that somebody else just finished is enough."""
    from inventory import snapshot
    with connect() as lease:
        # The lock belongs to this database session. If the worker dies, it is free again.
        lease.autocommit = True
        lease.execute("SELECT pg_advisory_lock(hashtext(%s),hashtext('dots'))",(tenant,))
        if started:
            started()
        with connect() as db:
            state, asked, before = snapshot(db,tenant), feeds(db,tenant), stored(db,tenant)
            if wait and due(db,tenant,asked) is False:
                return True          # Somebody else has just done it.
        # No transaction is open while the tools are read.
        told = []
        if asked:
            with ThreadPoolExecutor(max_workers=min(8,len(asked))) as pool:
                told = list(zip(asked,pool.map(read,asked)))
        # A whole tool that did not answer, or one that could not say this one thing. What is known stays.
        unread = {f["title"] for f,rows in told if rows is None} | {(f["title"],name) for f,rows in told for row in rows or [] for name in row.get("silent",())}
        found = follow(state,told,before)
        news = changes(state,found,before,{f["title"] for f in asked},unread)
        with connect() as db:
            reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",
                (tenant,Jsonb({f["title"]:None if rows is None else len(rows) for f,rows in told}))).fetchone()["id"]
            for key,name,value,source,how,seen in news:
                db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                           (tenant,key,name,Jsonb(value),source,how,seen,reading))
    return True


def loose(connect, tenant, name):
    """Records that carry this attribute and lead to an address that no CI has, with what other tools call the machine there.
    Asked when a person wants to know. Nothing is kept, because it belongs to nothing yet."""
    from inventory import snapshot
    with connect() as db:
        state, asked, before = snapshot(db,tenant), feeds(db,tenant), stored(db,tenant)
    told = []
    if asked:
        with ThreadPoolExecutor(max_workers=min(8,len(asked))) as pool:
            told = list(zip(asked,pool.map(read,asked)))
    known = {(f["value"],f["source"]) for rows in follow(state,told,before)["facts"].values() for f in rows if f["attribute"] == name}
    calls = {}
    for feed,rows in told:
        for r in rows or []:
            if feed["app"].manifest["dots"].get(r["source"]) == "is":
                for sign in signs(IDENTIFIES,r["fields"]):
                    calls.setdefault(sign,[]).append(dict(name=r["name"],source=feed["title"],provider=feed["provider"],connection=feed["connection"],ref=r["ref"],
                                                          decided=bool(state["link"].get(r["ref"],{}).get("target") or state["link"].get(r["ref"],{}).get("action") == "skip")))
    found = []
    for feed,rows in told:
        for r in rows or []:
            value = r["fields"].get(name)
            if value and (value,feed["title"]) not in known:
                to = sorted(signs(LEADS_TO,r["fields"]))
                found.append(dict(name=readable(value),source=feed["title"],to=[pretty(*s) for s in to],machines=[m for s in to for m in calls.get(s,[])]))
    return dict(names=sorted(found,key=lambda r:r["name"]),silent=sorted(f["title"] for f,rows in told if rows is None))


_queued, _gate = set(), threading.Lock()


def later(connect, tenant):
    """The same without anybody waiting for it. One that has not begun yet will see this change too, so it is enough."""
    with _gate:
        if tenant in _queued:
            return
        _queued.add(tenant)

    def begun():
        with _gate:
            _queued.discard(tenant)

    def work():
        try:
            refresh(connect,tenant,started=begun)
        except Exception as exc:
            begun()
            log.error("Connecting the dots failed: %s",type(exc).__name__)
    threading.Thread(target=work,daemon=True,name="dots").start()


def summary(state, facts, key):
    """The facts about one machine, for a person or an agent: what the inventory says and what the tools report. state is resolved.
    Those that the model puts first come first."""
    from inventory import parents
    hosts = [state["item"][e["target"]]["name"] for e in state["relation"].values() if e["active"] and e["name"] == "runs-on" and e["subject"] == key]
    guest = hosts or {"Virtual machine","Container"} & set(parents(state["class"],state["item"][key]["category"]))
    rows = [dict(attribute=k,value=v["value"],source=v["priority"] if not v["provisional"] else v["facts"][0]["feed"],how="recorded",state="seen",last_seen=None,recorded=True)
            for k,v in state["item"][key]["resolved"].items() if v["value"] is not None and k in LIST]
    rows += [dict({k:f[k] for k in ("attribute","value","source","how","state","last_seen")},recorded=False) for f in facts.get(key,[])]
    result = {}
    for row in rows:
        entry = LIST[row["attribute"]]
        if entry.get("helper"):
            continue
        value = agreed(row["attribute"],readable(row["value"])) if isinstance(row["value"],str) else row["value"]
        if value == "":
            continue
        said = row["value"] if entry.get("known") and value != row["value"] else ""
        same = attribute(next(iter(signs(IDENTIFIES,{row["attribute"]:value})),("",str(value))))[1]
        result.setdefault((row["attribute"],same),dict(row,value=value,said=said,glance=entry.get("glance",0),
            note="the cable of "+(hosts[0] if hosts else "its host") if entry.get("through_host") and guest else ""))
    # One recorded value, and no tool that is read now says the same. A list can have more than one, so it says nothing.
    # A machine can have several network cards as well.
    for name in {k for k,_ in result if not LIST[k].get("list") and LIST[k].get("identifies") != "mac"}:
        mine = [r for (k,_),r in result.items() if k == name]
        noted = [r for r in mine if r["recorded"]]
        if len(noted) == 1 and not any(f["state"] == "seen" and attribute_same(name,f["value"],noted[0]["value"]) for f in facts.get(key,[]) if f["attribute"] == name):
            for r in mine:
                if not r["recorded"] and r["state"] == "seen":
                    r["against"] = noted[0]["value"]
    return sorted(result.values(),key=lambda r:(r["glance"] or 99,r["attribute"],r["state"] != "seen"))


def attribute_same(name, a, b):
    """Whether two values of one attribute mean the same, however they are written."""
    one = lambda v:signs(IDENTIFIES,{name:v}) or {str(agreed(name,readable(v)) if isinstance(v,str) else v).casefold()}
    return bool(one(a) & one(b))


def held(state, facts):
    """What each item has: attribute, value and who says it. The values of a list count one by one. state is resolved."""
    from inventory import retired
    has = {}
    for key,item in state["item"].items():
        if retired(state,key):
            continue
        rows = [(k,f["value"],f["feed"]) for k,v in item["resolved"].items() for f in v["facts"]]+[(f["attribute"],f["value"],f["source"]) for f in facts.get(key,[]) if f["state"] == "seen"]
        for name,value,source in rows:
            for one in value.split(", ") if isinstance(value,str) and LIST.get(name,{}).get("list") else [value]:
                has.setdefault(key,{}).setdefault(name,{}).setdefault(one,source)
    return has


def guests(state):
    """The machines inside of others: host to what runs on it. And everything that has no cable of its own."""
    from inventory import parents, retired
    below = {}
    for e in state["relation"].values():
        if e["active"] and e["name"] == "runs-on" and not retired(state,e["target"]):
            below.setdefault(e["target"],set()).add(e["subject"])
    return below, set().union(*below.values()) | {k for k,i in state["item"].items() if {"Virtual machine","Container"} & set(parents(state["class"],i["category"]))}


def through_hosts(state, has):
    """A virtual machine is seen on the cable of its host. If all of them are seen at one place, that is the place of the host."""
    below, inside = guests(state)
    for name in [k for k,v in LIST.items() if v.get("through_host")]:
        for host,on in below.items():
            seen = [has[k][name] for k in on if name in has.get(k,{})]
            if host not in inside and name not in has.get(host,{}) and len(seen) > 1 and len({tuple(sorted(s)) for s in seen}) == 1:
                has.setdefault(host,{})[name] = seen[0]
        for k in inside:
            has.get(k,{}).pop(name,None)
    return has


def nets(has):
    """Every address range that somebody has, the narrowest first."""
    found = []
    for key,own in has.items():
        for text in own.get("address_range",{}):
            try:
                found.append((ip_network(str(text).strip(),strict=False),key))
            except ValueError:
                pass
    return sorted(found,key=lambda n:-n[0].prefixlen)


def around(ranges, text):
    """The things whose range holds this address. Two of the same width are no answer, such as the same range in two houses."""
    try:
        address = ip_address(str(text).strip())
    except ValueError:
        return []
    fits = [(net.prefixlen,key) for net,key in ranges if net.version == address.version and address in net]
    return sorted({k for width,k in fits if width == fits[0][0]})


THROUGH = "“{0}” is the service, “{1}” is the application behind it. What needs the service is connected to the service, so that the application can be replaced later."


def stands_on(state):
    """The technical service of an application instance, if exactly one that is in use depends on it."""
    from inventory import parents, retired
    found = {}
    for e in state["relation"].values():
        if e["active"] and e["name"] == "depends-on" and not retired(state,e["subject"]) and "Technical service" in parents(state["class"],state["item"][e["subject"]]["category"]):
            found.setdefault(e["target"],set()).add(e["subject"])
    return {k:next(iter(v)) for k,v in found.items() if len(v) == 1 and "Application instance" in parents(state["class"],state["item"][k]["category"])}


def connections(state, facts):
    """Relationships that the tools report and nobody confirmed or refused yet, from what is stored. state is resolved."""
    from inventory import CATALOG, RELATION_LABELS, parents
    has, said = through_hosts(state,held(state,facts)), {}         # per machine what it has, and attribute and value to the machines that have it
    for key,own in has.items():
        for name,values in own.items():
            for value in values:
                said.setdefault((name,value),set()).add(key)
    # A part names its host by several attributes together, such as cluster and node.
    hosts = {}                                 # everything that parts can sit in, by relationship
    for to,sign in {(tuple(v["connects"]["to"]),v["connects"]["joined"]) for v in LIST.values() if "joined" in v.get("connects",{})}:
        for key,own in has.items():
            for values in product(*(own.get(a,{}) for a in to)):
                said.setdefault((to,sign.join(map(str,values))),set()).add(key); hosts.setdefault(to,set()).add(key)
    known = {}
    for e in state["relation"].values():
        if e["active"] or e.get("refused"):
            known.setdefault((e["subject"],e["name"]),{})[e["target"]] = e["active"]
    result, ends, ranges, serves = [], set(), nets(has), stands_on(state)
    lives, sits = {}, {}                       # the networks that a machine has an address in, and the hosts that a part sits in
    for name,entry in LIST.items():
        link = entry.get("connects")
        for key,own in has.items() if link else ():
            for full,source in own.get(name,{}).items():
                value, _, port = full.partition(link["port_after"]) if "port_after" in link else (full,"","")
                if "joined" in link:
                    value = str(full).partition(link["before"])[0]
                # The first attribute that somebody has decides, so a weaker sign never overrules a stronger one.
                if link.get("inside"):
                    if CATALOG["classes"][link["of"]]["label"] not in parents(state["class"],state["item"][key]["category"]):
                        continue
                    there = around(ranges,value)
                    lives.setdefault(key,set()).update(there)
                else:
                    there = [k for k in next((said[a,value] for a in ([tuple(link["to"])] if "joined" in link else [link["to"]] if isinstance(link["to"],str) else link["to"]) if (a,value) in said),()) if k != key]
                if len(there) > 1 and link.get("within"):
                    there = [k for k in there if set(has[k].get(link["within"],{})) & set(own.get(link["within"],{}))]
                if len(there) != 1:
                    continue
                if "joined" in link:
                    sits.setdefault(key,set()).add(there[0])
                start, end = (there[0],key) if link.get("starts_there") else (key,there[0])
                before = known.get((start,link["as"]),{})
                if "port_after" in link:
                    ends.add(end)
                # People rely on a service, not on the application behind it. What leads to the application moves there, and a no stays a no.
                service, lifted = serves.get(end) if link.get("service") else None, []
                if service and service != start and before.get(end) is not False:
                    lifted, end = [end] if before.get(end) else [], service
                if end not in before and not any((r["subject"],r["target"],r["name"]) == (start,end,link["as"]) for r in result):
                    shown = sorted(readable(v) for v,who in own.get(link.get("shows"),{}).items() if who == source)
                    names = ", ".join(shown[:3])+(f" and {len(shown)-3} more" if len(shown) > 3 else "")
                    result.append(dict(subject=start,subject_name=state["item"][start]["name"],target=end,target_name=state["item"][end]["name"],name=link["as"],
                                       label=RELATION_LABELS.get(link["as"],link["as"]),source=source,
                                       why=names or f"{entry['label']} · {value}",names=names,ask=THROUGH.format(state["item"][end]["name"],*(state["item"][t]["name"] for t in lifted)) if lifted else link.get("ask",""),lifted=lifted,ports=[int(port)] if port else [],cable="port_after" in link,inside=bool(link.get("inside")),within=tuple(link["to"]) if "joined" in link else None,moves=[],
                                       instead_of=sorted(state["item"][t]["name"] for t,on in before.items() if on and not entry.get("list") and not {"port_after","inside","joined"} & set(link))))
    # Something else can be needed besides the switch. An older cable is known by its port, or because cables lead there. That it moved is asked where it was confirmed.
    plugged = {e["subject"] for e in state["relation"].values() if e["active"] and e["name"] == "depends-on" and (e.get("ports") or e["target"] in ends)}
    result = [c for c in result if not (c.pop("cable") and c["subject"] in plugged)]
    # Another address in another network: the earlier network ends when the new one is accepted.
    networks = {k for _,k in ranges}
    for c in result:
        if c.pop("inside"):
            c["moves"] = sorted(t for t,on in known.get((c["subject"],c["name"]),{}).items() if on and t in networks-lives[c["subject"]])
            c["instead_of"] = sorted(state["item"][t]["name"] for t in c["moves"])
        # A part sits in one host. In two at once is a mistake that nobody can guess right.
        host = c.pop("within")
        if host:
            c["moves"] = sorted(t for t,on in known.get((c["subject"],c["name"]),{}).items() if on and t in hosts[host]-sits[c["subject"]])
            c["instead_of"] = sorted(state["item"][t]["name"] for t in c["moves"])
        if c["lifted"]:
            c["moves"], c["instead_of"] = c["lifted"], sorted(state["item"][t]["name"] for t in c["lifted"])
    result = [c for c in result if not (c["subject"] in sits and c["target"] in sits[c["subject"]] and c["name"] == "part-of" and len(sits[c["subject"]]) > 1)]
    return sorted(result,key=lambda c:(c["target_name"].casefold(),c["subject_name"].casefold()))


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(max_length=128)
    target: str = Field(max_length=128)
    name: str = Field(max_length=64)


class Answered(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pairs: list[Pair] = Field(min_length=1,max_length=500)
    accept: bool


def more(facts):
    """What the tools see now, in the form that live answers are matched by."""
    result = {}
    for key,rows in facts.items():
        for f in rows:
            if f["state"] == "seen" and f["attribute"] in IDENTIFIES:
                result.setdefault(key,set()).update({"mac":("MAC",v),"address":("IP address",v)}[k] for k,v in signs(IDENTIFIES,{f["attribute"]:f["value"]}) if k in ("mac","address"))
    return result


def settle(db, user, state, c, accept, target=""):
    """One reported connection, confirmed or refused. With target a person says that it leads somewhere else."""
    from inventory import Change, change
    say = lambda to,action="",reason="",ports=None:change(db,user,state,Change(revision=state["revision"],kind="relation",action=action,subject=c["subject"],target=to,name=c["name"],reason=reason),None,ports)
    if accept and c["name"] == "runs-on":
        # A machine runs on one host at a time. The earlier one ends, its history stays.
        for old in [e for e in state["relation"].values() if e["active"] and e["subject"] == c["subject"] and e["name"] == c["name"] and e["target"] != target]:
            say(old["target"],"undo",f"Moved, reported by {c['source']}")
    for old in c["moves"] if accept else ():
        say(old,"undo",f"It goes through {c['target_name']} now" if c["lifted"] else ("Its address is in another network" if c["name"] == "depends-on" else "It sits somewhere else now")+f", reported by {c['source']}")
    if target:
        say(target,reason=f"Said by a person. {c['source']} reports {c['target_name']}")
    if target or not accept:
        say(c["target"],"refuse",f"Not right, although {c['source']} reports it")
    else:
        say(c["target"],reason=f"Reported by {c['source']}: {c['why']}",ports=c["ports"])


def register_dots(app, identity, connect):
    @app.get("/inventory/dots/{ref}")
    def dots(ref: str, user=Depends(identity)):
        from inventory import resolve, snapshot
        from live import machine
        from integrations import manager
        import versions
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            asked = feeds(db,user.tenant) if machine(state,ref) else []
            old = due(db,user.tenant,asked) if asked else False
        if old is None:
            refresh(connect,user.tenant,wait=True)
        elif old:
            later(connect,user.tenant)
        with connect() as db:
            facts = stored(db,user.tenant)
            last = db.execute("SELECT sources,recorded_at FROM fact_reading WHERE tenant=%s ORDER BY id DESC LIMIT 1",(user.tenant,)).fetchone()
        resolve(state)
        links = [c for c in connections(state,facts) if ref in (c["subject"],c["target"])]
        facts = open_to(facts,manager(user))
        import doubles
        # Something that looks like the same thing, so that nobody misses here what is written there.
        with connect() as db:
            twin = next((dict(item=o,name=state["item"][o]["name"]) for p in doubles.open_pairs(db,user.tenant,state) if "hint" not in p and ref in (p["goes"],p["stays"]) for o in (p["goes"],p["stays"]) if o != ref),None)
        return dict(twin=twin,versions=versions.lines(facts.get(ref,[])),meant=hours.meant(state,ref),demand=[dict(item=k,name=state["item"][k]["name"]) for k in hours.on_demand(state,ref)],window=planned.nearest(state,ref),connections=links,facts=summary(state,facts,ref) if machine(state,ref) or ref in facts else [],reading=bool(old),read_at=last and last["recorded_at"],
                    unread=[k for k,n in last["sources"].items() if n is None] if last and asked else [])

    @app.get("/inventory/connections")
    def reported_connections(user=Depends(identity)):
        """What waits for a decision, from the database. No tool is asked."""
        from inventory import resolve, snapshot
        from integrations import manager
        with connect() as db:
            state = snapshot(db,user.tenant)
            resolve(state)
            return dict(connections=connections(state,stored(db,user.tenant)),manager=manager(user))

    @app.post("/inventory/connections")
    def decide(a: Answered, user=Depends(identity)):
        """Only what is reported right now can be confirmed or refused here. Each one is saved like any other relationship."""
        from inventory import resolve, snapshot
        from integrations import manager
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            resolve(state)
            open_ = {(c["subject"],c["target"],c["name"]):c for c in connections(state,stored(db,user.tenant))}
            for p in a.pairs:
                c = open_.get((p.subject,p.target,p.name))
                if not c:
                    raise HTTPException(409,"One of these is decided already, or no tool reports it any more. Look at the list again.")
                settle(db,user,state,c,a.accept)
        return dict(done=len(a.pairs))
