"""What still uses a CI, asked before it is retired. A part can add what it knows to it."""
from core.impact import spreads
from core.providers import WATCHED, NAMES, WEBSITES

# What a source says about an item that is still there. The rest of the sentence is its name there.
STILL = {**dict.fromkeys(WATCHED,"Monitoring still has it in its list as"),**dict.fromkeys(WEBSITES,"The proxy still has the address"),**dict.fromkeys(NAMES,"The name server still has the name"),
         "pve_qemu":"The machine still exists in Proxmox as","pve_lxc":"The container still exists in Proxmox as","pve_nodes":"The cluster still has the node",
         "pve_storage":"Proxmox still has the storage","unifi_devices":"The network still has the device","snmp_storage":"The device still answers as","snmp_network":"The device still answers as","snmp_devices":"The device still answers as","ansible_hosts":"The automation still has the host"}


# Other parts add rows of the same form as points gives. Each is called with (db,tenant,state,key), in this order.
MORE = []


def name(state, key):
    return state["item"][key]["name"]


def edges(state, key, side):
    return [e for e in state["relation"].values() if e["active"] and e[side] == key]


def gone(db, tenant, state):
    """Source records that the last complete run did not return any more."""
    return {ref for r in db.execute("""SELECT DISTINCT ON (provider,connection) missing FROM discovery_run
        WHERE tenant=%s AND outcome='complete' AND trigger<>'agent' ORDER BY provider,connection,id DESC""",(tenant,)) for ref in r["missing"]}


def points(db, tenant, state, key):
    """Open points before the item can be retired: text, and the item to look at."""
    found = []
    for e in sorted(edges(state,key,"target"),key=lambda e:name(state,e["subject"]).casefold()):
        if spreads(state,e) != "no" or e["name"] == "monitors":
            found.append(dict(text=f"{name(state,e['subject'])} still {e['label']} it.",item=e["subject"]))
    away = gone(db,tenant,state)
    for ref,link in state["link"].items():
        source = state["source"].get(ref)
        if link.get("target") == key and source and ref not in away:
            found.append(dict(text=f"{STILL.get(source['source'],source['provider']+' still reports')} “{source['name']}”.",item=""))
    for more in MORE:
        found += more(db,tenant,state,key)
    return found
