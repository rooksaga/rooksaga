"""Generate review candidates only. A shared attribute never proves identity."""
from collections import defaultdict
from ipaddress import ip_address
from itertools import combinations
import re
import unicodedata

from attributes import LIST
from providers import APPS
from discovery import digest

# Attributes an app manifest marks as state are timestamped readings. They need no review.
# Every other attribute describes identity or configuration.
STATE={source:set(rule.get("state",[])) for app in APPS.values()
       for source,rule in app.manifest["discovery"].items()}


def state_fields(source,names):
    """Names of the state attributes after the saved attribute mapping."""
    return {names.get(k,k) for k in STATE.get(source,())}-{"Skip"}


def steady(state,row):
    """The record still describes the thing that a person linked. New details, such as a version that is reported now, do not
    change that. Another identity does: a number can be given to a new machine."""
    old=(state["source"].get(row["ref"]) or {}).get("raw") or {}
    return bool(row["linked"]) and (row["unchanged"] or all(k not in row["raw"] or row["raw"][k]==v for k,v in old.items() if LIST.get(k,{}).get("kind")=="identity"))


def reviewed_part(row,names):
    """The record without its state: what a person confirms."""
    skip,hidden=STATE.get(row["source"],set()),state_fields(row["source"],names)
    return dict(row,raw={k:v for k,v in row["raw"].items() if k not in skip},
                fields={k:v for k,v in row["fields"].items() if k not in hidden})


def reported(row):
    """Fingerprint of what the source says, without readings and without our own mapping."""
    skip=STATE.get(row["source"],set())
    return digest([row["source"],row["name"],row["external"],{k:v for k,v in row["raw"].items() if k not in skip}])


def clean(value):
    return " ".join(unicodedata.normalize("NFKC",str(value)).casefold().split()).rstrip(".")


# The same signs in words for a person.
SAYS = {"MAC":"MAC address","name or hostname":"name","short hostname":"name","uuid":"system ID","serial":"serial number"}


def signals(name,fields):
    keys=set()
    for field,value in [("name",name),*fields.items()]:
        if not value:
            continue
        token=clean(value)
        if token in {"","unknown","none","n/a","localhost","default","-","unset"}:
            continue
        if field in {"address","ip","hostname","name","guest_name","node_name"}:
            try:
                addr=ip_address(token)
                if not (addr.is_loopback or addr.is_unspecified or addr.is_multicast):
                    keys.add(("IP address",str(addr)))
            except ValueError:
                keys.add(("name or hostname",token))
                if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*",token):
                    keys.add(("short hostname",token.split(".")[0]))
        elif field=="mac":
            # A machine with several network cards reports several.
            for mac in re.sub("[-:.]","",token).replace(","," ").split():
                if re.fullmatch("[0-9a-f]{12}",mac) and mac not in ("0"*12,"f"*12):
                    keys.add(("MAC",mac))
        elif field in {"uuid","serial"}:
            keys.add((field,token))
    return keys


def index_inventory(state):
    index=defaultdict(set)
    def include(key,row):
        for signal in signals(row["name"],row["fields"]):
            index[signal].add(key)
    for key,item in state["item"].items():
        # Added and taken back at once: as if it had never been there.
        if not item.get("withdrawn"):
            include(key,item)
            for token in item.get("known_as",()):
                index[("earlier name",token)].add(key)
    for ref,link in state["link"].items():
        if link["target"]:
            include(link["target"],state["source"][ref])
    return index


def candidates(index,name,fields):
    result=defaultdict(set)
    for signal in signals(name,fields):
        for key in index.get(signal,()):
            result[key].add(signal[0])
        if signal[0] in ("name or hostname","short hostname"):
            for key in index.get(("earlier name",signal[1]),()):
                result[key].add("earlier name")
    return {key:sorted(hints-({"short hostname"} if "name or hostname" in hints else set()))
            for key,hints in sorted(result.items())}


def pairs(nodes,skip,limit=250):
    """People, teams, accounts and agents with the same name. Two CIs that look alike are asked about in doubles.py, and only there."""
    index=defaultdict(set)
    for key,node in nodes.items():
        domain={"Person":"person","user":"person","User account":"account",
                "Service account":"account","group":"group","Agent":"agent"}.get(node["kind"])
        if domain and node.get("active",True):
            index[(domain+" display name",clean(node["name"]))].add(key)
    found={}
    for (field,_),keys in index.items():
        for a,b in combinations(sorted(keys),2):
            if (a,b) in skip:
                continue
            found.setdefault((a,b),set()).add(field)
            if len(found)>limit:
                return list(found.items())[:limit],True
    return list(found.items()),False


# What tells machines apart and was not always reported.
# These records say more about an item that is there. They never become one.
LINK_ONLY = {s for app in APPS.values() for s,r in app.manifest["discovery"].items() if r.get("link_only")}
# These may be personal. Only what is written down somewhere is a find, see written.py. The words say how the others are counted.
# They come and go, so one that is off is not missing.
WRITTEN = {s:r["written_only"] for app in APPS.values() for s,r in app.manifest["discovery"].items() if r.get("written_only")}
# What an app reports, but nobody has to decide: names that only lead to something, and parts of the tool itself.
KNOWN = {source:how for app in APPS.values() for source,how in app.manifest.get("dots",{}).items() if how in ("leads_to","part")}
# What may change on a record without being another thing, as its app says.
CHANGES = {s:set(r["may_change"]) for app in APPS.values() for s,r in app.manifest["discovery"].items() if "may_change" in r}
LEARNED = {"pve_nodes": {"address", "software", "version"}, "pve_qemu": {"mac", "uuid"}, "pve_lxc": {"mac", "address"}, "routes": {"cdn"}} | {s:set(r["may_add"]) for app in APPS.values() for s,r in app.manifest["discovery"].items() if "may_add" in r}


def plan_discovery(rows, state, complete):
    """Classify a single provider preview without changing inventory."""
    import named
    seen, kind, name = defaultdict(set), {row["ref"]:row["source"] for row in rows}, {row["ref"]:row["name"] for row in rows}
    for row in rows:
        for key in signals(row["name"], row["raw"]):
            seen[key].add(row["ref"])

    def decide(row):
        if row["unchanged"]:
            return "unchanged", "Already reviewed"
        said = state["link"].get(row["ref"], {})
        if said.get("action") == "skip" and not row["linked"]:
            if said["seen"] == reported(row):
                return "skipped", "Not needed here"
            return "review", "You said this is not needed here. It has changed since."
        life = state["item"].get(row["linked"], {}).get("life", {}).get("state")
        if life == "retired":
            return "review", "The CI is retired here, but the source still reports it"
        if not row["linked"] and row["source"] in KNOWN:
            return "known", ("A name that leads to something. Rooksaga uses it to find connections." if KNOWN[row["source"]] == "leads_to" else
                             "A part of the tool that reports it.")+" It needs no decision."
        if not complete:
            return "review", "Incomplete scan"
        if row["linked"] and row["raw"].get("template") and not state["source"][row["ref"]]["raw"].get("template"):
            return "review", "This machine was turned into a template. Retire the CI if it no longer runs."
        if row.get("successor_of"):
            return "review", f"It has the same {row['same']} as “{state['source'][row['successor_of']]['name']}”, which is no longer reported"
        if row["linked"] and (differs := named.another(state["source"][row["ref"]],row)):
            return "review", f"It has another {differs} than before. Is it a new machine"
        # Somebody gave the CI this name before the source did. Then there is nothing to ask.
        followed = row["renamed"] and named.clean(state["item"][row["linked"]]["name"]) == named.clean(row["name"])
        if row["renamed"] and not followed or row["matches"] and set(row["matches"]) != {row["linked"]}:
            return "review", "Check the identity against existing CIs"
        keys = signals(row["name"], row["raw"])
        # A website and the name record that leads to it share a name. For a record that is linked already, only its own kind can be a twin.
        if not keys:
            return "review", "It reports nothing that tells it apart for sure, such as a MAC address or a serial number"
        shared = {k:[ref for ref in seen[k] if ref != row["ref"] and (not row["linked"] or kind[ref] == row["source"])] for k in keys}
        if twins := {ref for refs in shared.values() for ref in refs}:
            what = sorted({SAYS.get(k[0],k[0]) for k,refs in shared.items() if refs})
            if row["linked"] and all(state["link"].get(ref,{}).get("target") not in (None,"",row["linked"]) for ref in twins):
                # A person made two CIs of them already. Then this is no question any more, only something to know.
                return "review", f"It has the same {' and '.join(what)} as {', '.join(sorted(name[ref] for ref in twins))}. Both are CIs of their own and stay so. One was probably copied from the other"
            return "review", f"It has the same {' and '.join(what)} as {', '.join(sorted(name[ref] for ref in twins))}. Is it the same machine, or was one copied from the other"
        old = state["source"].get(row["ref"])
        if not row["linked"]:
            if old:
                return "review", "Previously unlinked"
            if row["source"] in ("pve_qemu", "pve_lxc") and not row["raw"].get("template"):
                return "create", "New Proxmox guest without a matching CI"
            if row["raw"].get("template"):
                return "review", "A template for new machines, not a machine itself. It is not needed here."
            return "review", "Needs an explicit link or creation decision"
        if not old or any(row[k] != old.get(k) for k in ("category", "place", "feed")):
            return "review", "Classification or location changed"
        allowed = {"pve_qemu": {"cpu_count", "memory_bytes", "disk_bytes"},
                   "pve_lxc": {"cpu_count", "memory_bytes", "disk_bytes"},
                   "pve_nodes": {"cpu_count", "memory_bytes", "version"},
                   "unifi_devices": {"version"},
                   "unifi_clients": {"address"},
                   "snmp_storage": {"version"}, "snmp_network": {"version"}, "snmp_devices": {"version"},
                   "ansible_hosts": {"automation_groups", "automation_roles"},
                   "routes": {"cdn", "redirects_to"},
                   "hosts": {"group"}}.get(row["source"], CHANGES.get(row["source"], set()))
        before, skip = old["raw"], STATE.get(row["source"], set())
        # A source can learn to report an address. The first one is no change of identity.
        learned = LEARNED.get(row["source"], set()) & row["raw"].keys() - before.keys()
        if before.keys() - skip != row["raw"].keys() - skip - learned:
            return "review", "Attributes added or missing"
        changed = {k for k in before.keys() - skip if before[k] != row["raw"][k]}
        changed -= (names := named.only_named(before,row,old["name"]) if followed else set())
        if not (changed | learned or followed) or not changed <= allowed or row["fields"] != row["raw"] or old["fields"] != before:
            return "review", "Check identity, placement or mapping changes"
        for key in changed | learned:
            leads = {f["feed"] for f in state["item"][row["linked"]]["resolved"].get(key,{"facts":[]})["facts"]} & {row["priorities"][key]}
            if key in changed and row["priorities"][key] != row["feed"] and (leads or row["source"] not in LINK_ONLY):
                return "review", "Another source owns this field"
            item = state["item"][row["linked"]]
            if any(f["ref"] != row["ref"] and f["value"] != row["fields"][key]
                   for f in item["resolved"].get(key,{"facts":[]})["facts"]):
                return "review", "Conflicting evidence"
        return "refresh", "New details of a CI that you know"

    return {row["ref"]: decide(row) for row in rows}


def collisions(db, tenant):
    """Records of different sources with the same local ID, and what was decided about them."""
    return db.execute("""
        WITH current_records AS (
          SELECT DISTINCT ON (tenant, external_id, source)
                 tenant, external_id, source, id
          FROM sighting WHERE tenant=%s AND source NOT LIKE 'agent:%%'
          ORDER BY tenant, external_id, source, id DESC
        )
        SELECT a.id AS first, b.id AS second,
          COALESCE((
            SELECT jsonb_agg(to_jsonb(d) - 'tenant' ORDER BY d.id)
            FROM identity_review d
            WHERE d.tenant=a.tenant AND d.external_id=a.external_id
              AND d.source_a=a.source AND d.source_b=b.source
          ), '[]'::jsonb) AS history
        FROM current_records a JOIN current_records b USING (tenant, external_id)
        WHERE a.source COLLATE "C" < b.source COLLATE "C"
        ORDER BY a.external_id, a.source, b.source
    """, (tenant,)).fetchall()
