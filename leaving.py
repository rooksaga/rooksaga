"""What is left to do before something is gone, what to check before it comes back, and what does not fit together.

All of it is worked out from what is known. Nobody ticks a list: a point closes itself when the thing behind it is gone."""
from datetime import date

import backups
import care
from impact import SPREAD
from inventory import lifecycle, parents, resolve, retired
from providers import WATCHED, NAMES, WEBSITES

RUNNING = ("active","phasing-out")
RESTS = {"dormant":"is switched off on purpose","archived":"exists only as a copy"}
# What a source says about an item that is still there. The rest of the sentence is its name there.
STILL = {**dict.fromkeys(WATCHED,"Monitoring still has it in its list as"),**dict.fromkeys(WEBSITES,"The proxy still has the address"),**dict.fromkeys(NAMES,"The name server still has the name"),
         "pve_qemu":"The machine still exists in Proxmox as","pve_lxc":"The container still exists in Proxmox as","pve_nodes":"The cluster still has the node",
         "pve_storage":"Proxmox still has the storage","unifi_devices":"The network still has the device","snmp_storage":"The device still answers as","snmp_network":"The device still answers as","snmp_devices":"The device still answers as","ansible_hosts":"The automation still has the host"}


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
        if SPREAD.get(e["name"],"unclear") != "no" or e["name"] == "monitors":
            found.append(dict(text=f"{name(state,e['subject'])} still {e['label']} it.",item=e["subject"]))
    away = gone(db,tenant,state)
    for ref,link in state["link"].items():
        source = state["source"].get(ref)
        if link.get("target") == key and source and ref not in away:
            found.append(dict(text=f"{STILL.get(source['source'],source['provider']+' still reports')} “{source['name']}”.",item=""))
    plans = backups.plans(db,tenant)
    copies = backups.Copies(state,plans)
    for p in plans.values():
        if p["target"] == key or p["store"] == key:
            found.append(dict(text="A backup plan still uses it: "+backups.title(copies,p)+".",item="",page="Backups",record=p["record"]))
    return found


def after(db, tenant, state, key):
    """Good to do afterwards. It stops nobody."""
    from owned import for_item
    own = for_item(db,tenant,state,key,False)
    said = [f"The device {a['name']} becomes free." for a in own["devices"]]+[f"Is the contract {c['name']} still needed?" for c in own["contracts"]]
    hosted = [e for e in edges(state,key,"subject") if e["name"] == "runs-on"]
    said += [f"{name(state,e['target'])} gets room for something else." for e in hosted]
    return [*said,"Accounts, keys and firewall openings that were only for it are not known here. Remove them too."]


def back(db, tenant, state, key):
    """What can be wrong when it starts again."""
    item, said = state["item"][key], []
    since = db.execute("""SELECT recorded_at::date AS day FROM inventory_revision WHERE tenant=%s AND kind='item' AND ref=%s AND recorded_at >
            coalesce((SELECT max(recorded_at) FROM inventory_revision WHERE tenant=%s AND kind='item' AND ref=%s AND coalesce(body->'life'->>'state','active')<>%s),'-infinity')
        ORDER BY revision LIMIT 1""",(tenant,key,tenant,key,lifecycle(item))).fetchone()
    if since:
        said.append(f"It has rested since {since['day']}. Install the missed updates before others can reach it. A certificate or password may have expired.")
    value = lambda k,field:(state["item"][k].get("resolved",{}).get(field) or {}).get("value")
    for field,word in (("address","address"),("mac","MAC address")):
        mine = value(key,field)
        for k in state["item"] if mine else ():
            if k != key and lifecycle(state["item"][k]) in ("active","phasing-out") and value(k,field) == mine:
                said.append(f"{name(state,k)} uses its {word} now.")
    for e in edges(state,key,"subject"):
        host = e["target"]
        if SPREAD.get(e["name"]) == "yes" and lifecycle(state["item"][host]) in RESTS:
            said.append(f"It {e['label']} {name(state,host)}, which {RESTS[lifecycle(state['item'][host])]}.")
        if e["name"] == "runs-on" and type(value(host,"memory_bytes")) is int and type(value(key,"memory_bytes")) is int:
            others = [value(g["subject"],"memory_bytes") for g in edges(state,host,"target") if g["name"] == "runs-on" and g["subject"] != key
                      and lifecycle(state["item"][g["subject"]]) in RUNNING]
            free = value(host,"memory_bytes")-sum(v for v in others if type(v) is int)
            if free < value(key,"memory_bytes"):
                said.append(f"{name(state,host)} may not have enough memory for it. The others that run there were given most of it.")
    return said


def proof(db, tenant, state, key, until):
    """Archived means that only a copy is left. Then the copy has to be known, tried and kept long enough."""
    copies = backups.Copies(state,backups.plans(db,tenant))
    base, tried = copies.falls_with(key), backups.proofs(db,tenant)
    apart = [c for c in copies.of(key)[0] if not copies.falls_with(c["store"]) & base]
    if not apart:
        return "Archived means that only a copy is left. Say under Backups first where the copy is. It has to be somewhere else."
    worked = [c for c in apart if any(t["worked"] and t["item"] == key for t in tried.get(c["record"],[])[-1:])]
    if not worked:
        return "Try to bring the copy back once and note it under Backups. After that nothing else is left to compare it with."
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    if all(c["keep_days"] and (date.fromisoformat(until)-today).days > c["keep_days"] for c in worked):
        return "The copy is deleted before you want to look again. Choose an earlier day, or keep the copy without an end."
    return ""


def watched(state, told=()):
    """Items that monitoring knows: by a relationship, as a linked record of a monitoring tool, or because one of its checks asks them (told)."""
    found = {e["target"] for e in state["relation"].values() if e["active"] and e["name"] == "monitors"}
    return found | {l["target"] for ref,l in state["link"].items() if l.get("target") and state["source"].get(ref,{}).get("source") in WATCHED} | set(told)


def warnings(state, more=None, told=()):
    """What does not fit together, by item: level gap for a real problem, note for good to know."""
    found = {}
    def say(key, level, text):
        row = dict(level=level,text=text)
        if row not in found.setdefault(key,[]):
            found[key].append(row)
    items = state["item"]
    use = lambda k:items[k].get("care",{}).get("use","")
    for e in state["relation"].values():
        a, b = e["subject"], e["target"]
        if not e["active"] or SPREAD.get(e["name"]) != "yes" or lifecycle(items[a]) not in RUNNING:
            continue
        rests = lifecycle(items[b])
        if rests in RESTS:
            say(a,"gap",f"It {e['label']} {items[b]['name']}, which {RESTS[rests]}.")
        elif items[b].get("window"):
            say(a,"note",f"Somebody works on {items[b]['name']}, which it needs.")
        elif rests == "phasing-out":
            say(a,"note",f"It {e['label']} {items[b]['name']}, which will end. It needs a successor.")
        if use(a) == "production" and use(b) in ("test","development"):
            word = care.USES[use(b)]["label"].lower()
            say(a,"gap",f"It is used in production, but {e['label']} {items[b]['name']}, which is marked as {word}. One of the two is wrong.")
            say(b,"gap",f"It is marked as {word}, but {items[a]['name']} is used in production and needs it. One of the two is wrong.")
    seen = watched(state,told)
    # Without any monitoring everything would be a gap. That is one decision, not one per item.
    for key,item in items.items() if seen else ():
        if use(key) == "production" and lifecycle(item) == "active" and key not in seen and "Compute" in parents(state["class"],item["category"]) \
                and next(p["value"] for p in care.plan(item) if p["part"] == "monitored") == "yes":
            say(key,"gap","It is used in production, but no monitoring watches it.")
    # What other parts know, such as the end of its software.
    for key,rows in (more or {}).items():
        for w in rows if lifecycle(items[key]) in RUNNING else ():
            say(key,w["level"],w["text"])
    return found


def register_leaving(app, identity, connect):
    from fastapi import Depends, HTTPException
    from pydantic import BaseModel, ConfigDict, Field
    import cards
    from integrations import manager
    from inventory import snapshot

    class Gone(BaseModel):
        model_config = ConfigDict(extra="forbid",strict=True)
        version: str = Field(min_length=1,max_length=64)

    @app.post("/inventory/leaving/{ref}")
    def leave(ref:str,b:Gone,user=Depends(identity)):
        """A person says on the page of a CI that it is gone. The same card and the same way back as for a task."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            cards.lock(db,user.tenant)
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            resolve(state)
            card, start = cards.of_gone(db,user.tenant,state,ref), cards.newest(db,user.tenant)
            if retired(state,ref) or card["version"] != b.version:
                raise HTTPException(409,cards.STAYS)
            text = cards.settle_gone(db,user,state,card,True)
            return dict(said=text,answers=[cards.keep(db,user,card["id"],card["mark"],"accept",text,start)])

    @app.get("/inventory/leaving/{ref}")
    def look(ref:str,user=Depends(identity)):
        """For the page of an item, before its state changes."""
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                raise HTTPException(404,"Unknown CI")
            resolve(state)
            now = lifecycle(state["item"][ref])
            return dict(card=None if retired(state,ref) or not manager(user) else cards.of_gone(db,user.tenant,state,ref),
                        points=[] if retired(state,ref) else points(db,user.tenant,state,ref),after=[] if retired(state,ref) else after(db,user.tenant,state,ref),
                        back=back(db,user.tenant,state,ref) if now in (*RESTS,"retired") else [])
