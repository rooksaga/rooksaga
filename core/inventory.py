"""Append-only records, source associations and per-field decisions."""
import json
import re
from copy import deepcopy
from uuid import uuid4
import httpx
from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from core.appstate import current
from core.rights import full, manager
from core import HERE, named, websites, wiring, written
from apps.kit import digest
from apps.saved import Told
from core.providers import APPS, FIRST, LABELS, ONLY, SINGLE, connections, feed_of, feeders, leader, settings_of
from core.attributes import LIST, agreed, gate, readable_as, renamed
from core import care, editing
from core.reconcile import LEARNED, LINK_ONLY, WRITTEN, candidates, index_inventory, plan_discovery, reviewed_part, state_fields, reported, steady
from core import textmodel
from core.usage import Meter
from core import autopilot, runs, schedule, findings
from model.validate import CATALOG

CLASS_IDS = {row["label"]: key for key, row in CATALOG["classes"].items()}
TREES = {row["label"] for row in CATALOG["classes"].values() if not row["parent"]}
# What a class reads as another attribute, by the name of the class.
READS = {row["label"]:row["reads"] for row in CATALOG["classes"].values() if row.get("reads")}
SEEDS = {row["label"]: {"name":row["label"],
          "parent":CATALOG["classes"][row["parent"]]["label"] if row["parent"] else ""}
         for row in CATALOG["classes"].values()}
GUIDE = json.loads((HERE/"inventory_guide.json").read_text(encoding="utf-8"))
if set(GUIDE["classes"]) != set(SEEDS):
    raise RuntimeError("Every built-in class needs guidance")
for key, value in SEEDS.items():
    value["guide"] = GUIDE["classes"][key]

if set(GUIDE["relationships"]) != {r["label"] for r in CATALOG["relationships"].values()}:
    raise RuntimeError("Relationship guide and catalog disagree")

RELATION_LABELS = {k: r["label"] for k,r in CATALOG["relationships"].items()}
RELATION_KEYS = {label: k for k,label in RELATION_LABELS.items()}
# The relationships through which one CI needs another one to do its work.
USES = ("depends-on","runs-on")
# Classes a relationship cannot start or end at. Anything not listed is allowed.
EXCLUDED = GUIDE["excluded_endpoints"]
if not set(EXCLUDED) <= set(RELATION_LABELS) or not all(
        set(names) <= set(SEEDS) for ends in EXCLUDED.values() for names in ends.values()):
    raise RuntimeError("Endpoint rules name an unknown relationship or class")
# The class of the model under which every application stands.
FAMILY = "Software"
# What api.py brings. ALSO: (db, tenant, state, facts, where) gives more for the list of CIs: a function from a CI to its fields, and fields of the whole answer.
# ARCHIVE: (db, tenant, state, ref) gives the reason why a CI cannot be archived yet, or nothing.
ALSO, ARCHIVE = [], []


def relation_key(name):
    """Name sent by a client: catalog key or label, or an x- extension. None if unknown."""
    folded = name.casefold()
    for key,label in RELATION_LABELS.items():
        if folded in (key, label):
            return key
    return folded if re.fullmatch(r"x-[a-z0-9][a-z0-9-]*", folded) else None


def read_relation(body):
    """Stored name to catalog key and display label. Older rows hold the exact label.
    Any other stored name is kept as it is, so it stays visible and can be undone."""
    key = RELATION_KEYS.get(body["name"], body["name"])
    return dict(body, name=key, label=RELATION_LABELS.get(key, key))

KINDS_OF = [(p,source,rule) for p,app in APPS.items() for source,rule in app.manifest["discovery"].items()]
OF_SOURCE = {source:p for p,source,_ in KINDS_OF}
# An app counts as one source, or with each of its kinds. Those with feeds of their own stand at the end.
PROVIDERS = ["Manual", *(LABELS[p] for p,app in APPS.items() if not app.manifest.get("feed_per_kind")),
             *(feed_of(p,source) for p,source,_ in KINDS_OF if APPS[p].manifest.get("feed_per_kind"))]
ALL_DEFAULTS = {source:CATALOG["classes"][rule["class"]]["label"] for _,source,rule in KINDS_OF}
ALL_FEEDS = {source:LABELS[p]+" / "+rule["feed"] for p,source,rule in KINDS_OF}
# What the answer of the inventory lists as primary_rules.
PRIMARY_RULES = {source:rule["attributes"] if rule["primary"] is True else rule["primary"] for _,source,rule in KINDS_OF if "primary" in rule}
# What stays the same when only the state or the care of an item changes.
KEPT = ("name", "category", "place", "fields", "reason", "service", "care", "corrected", "earlier", "own")
KINDS = ["class", "place", "item", "relation", "source", "link", "policy", "mapping"]
# Worked out for each preview and never saved with a source.
PREVIEW_ONLY = ("matches","match_reasons","priorities","match_priorities","renamed","linked","unchanged",
                "state","saved","successor_of","same")


class Difference(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    value: str
    reason: str = Field(max_length=300)


class Care(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    use: str = ""
    unique: bool = False
    exceptions: dict[str, Difference] = Field(default_factory=dict, max_length=8)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    kind: str
    ref: str = Field(default="", max_length=128)
    name: str = Field(default="", max_length=255)
    reason: str = Field(default="", max_length=1000)
    parent: str = ""
    category: str = ""
    place: str = ""
    target: str = ""
    subject: str = ""
    fields: dict[str, str | int | bool] = Field(default_factory=dict, max_length=80)
    action: str = ""
    proof: str = ""
    provider: str = FIRST
    connection: str = Field(default="", max_length=63)
    life: str = ""
    until: str = Field(default="", max_length=10)
    party: str = Field(default="", max_length=36)
    # Retire it although points are open. They are kept with the state, so nobody forgets them.
    anyway: bool = False
    # Attributes where the person is right and the source is not.
    corrected: list[str] = Field(default_factory=list, max_length=80)
    care: Care | None = None
    guide: list[str] | None = Field(default=None, min_length=3, max_length=3)


def require(ok, message="Check the selected values"):
    if not ok:
        raise HTTPException(422, message)


# The built-in location for what somebody else runs, such as an e-mail provider. Only a person says that something is there:
# from the records alone it looks the same as a forgotten location.
OUTSIDE = "outside"


def snapshot(db, tenant):
    state = {k: {} for k in KINDS}
    state["class"].update(SEEDS)
    state["class"]["service-offering"]=dict(name="Service offering",parent="Service",
        guide=["A defined variant of an existing service.","Create it under People → Responsibilities, then write down what it promises on the page of the service.","Weekend telescope sessions."])
    state["place"][OUTSIDE] = dict(name="Outside",parent="",category="Run by somebody else",revision=0)
    state["revision"] = 0
    for row in db.execute("""
        SELECT DISTINCT ON(kind,ref) * FROM inventory_revision
        WHERE tenant=%s ORDER BY kind,ref,revision DESC
    """, (tenant,)):
        state[row["kind"]][row["ref"]] = dict(row["body"], actor=row["actor"],
            observed=row["recorded_at"], revision=row["revision"])
        state["revision"] = max(state["revision"], row["revision"])
    # A rule is found by its class and attribute. After a class got another name it is found by the new one.
    state["policy"] = {digest([r["category"],r["name"]]):r for r in sorted(state["policy"].values(),key=lambda r:r["revision"])}
    for row in (*state["item"].values(),*state["source"].values()):
        if row.get("fields"):
            row["fields"] = renamed(row["fields"])
    for item in state["item"].values():
        if item.get("fields") and (reads := {k:v for c in parents(state["class"],item["category"]) for k,v in READS.get(c,{}).items()}):
            item["fields"] = readable_as(item["fields"],reads)
    state["relation"] = {k: read_relation(v) for k,v in state["relation"].items()}
    for edge in state["relation"].values():
        # A link to a retired item stays recorded but counts nowhere. Restoring the item brings it back.
        edge["suspended"] = edge["active"] and any(retired(state,edge[k]) for k in ("subject","target"))
        edge["active"] = edge["active"] and not edge["suspended"]
    stands(state)
    from core import planned, redundancy
    state["redundancy"] = redundancy.read(db,tenant)
    return planned.attach(named.attach(state),planned.read(db,tenant))


def programs(state):
    """The applications that are in use."""
    return [k for k,i in state["item"].items() if i["category"] in state["class"] and FAMILY in parents(state["class"],i["category"]) and not retired(state,k)]


def edges(state, name):
    """Both ends of every relationship of one kind that counts."""
    return [(e["subject"],e["target"]) for e in state["relation"].values() if e["active"] and e["name"] == name]


def carriers(state, key, by=("runs-on","stored-on","part-of")):
    return sorted({e["target"] for e in state["relation"].values() if e["active"] and e["subject"] == key and e["name"] in by})


def stands(state):
    """Where each CI stands. What runs on something stands where that stands, through any number of steps, and so does a part.
    A part can have a location of its own, such as a sensor of the dome in the garden. place is where it stands, through the CI
    from which that is known, and placed what is recorded on the CI itself."""
    items, below = state["item"], {}
    for e in state["relation"].values():
        if e["active"] and e["name"] in ("runs-on","stored-on","part-of"):
            below.setdefault((e["subject"],e["name"]),set()).add(e["target"])
    known = {}

    def find(key, seen):
        if key in known:
            return known[key]
        own, seen = (items[key].get("place") or "",""), seen|{key}

        def carried(name):
            on = sorted(below.get((key,name),()))
            where = {find(k,seen)[0] for k in on if k not in seen}
            # Two hosts in two places, or one of them unknown: then nothing is said.
            return (where.pop(),on[0]) if len(where) == 1 and "" not in where else ("","")
        found = next((f for f in (carried("runs-on"),carried("stored-on"),own,carried("part-of")) if f[0]),("",""))
        if len(seen) == 1:
            known[key] = found
        return found
    where = {k:find(k,frozenset()) for k in items}
    for k,(place,through) in where.items():
        items[k].update(placed=items[k].get("place") or "",place=place,through=through)


def kept_of(item, *more):
    """What stays as it is when something else about a CI is saved. An inherited location is no part of it."""
    return {k:item["placed"] if k == "place" else item[k] for k in (*KEPT,*more) if k in item}


def lifecycle(item):
    return care.state_of(item)


def retired(state, key):
    return lifecycle(state["item"].get(key, {})) == "retired"


def unused(state, key):
    """Planned and not in use yet. Its connections are recorded already and say nothing about today."""
    return lifecycle(state["item"].get(key, {})) == "planned"


def write(db, user, kind, ref, body):
    db.execute("""INSERT INTO inventory_revision(tenant,kind,ref,body,actor)
                  VALUES (%s,%s,%s,%s,%s)""", (user.tenant, kind, ref, Jsonb(body), user.subject))


def parents(tree, key):
    while key:
        yield key
        key = tree[key]["parent"]


def ranking(state, category, field):
    """The order of the sources for one attribute of a class: (order, left out, the class whose rule it is or "")."""
    lineage=list(parents(state["class"],category))
    for cls in lineage:
        rule=state["policy"].get(digest([cls,field]))
        if rule and rule["target"]:
            return rule.get("order") or [rule["target"]], set(rule.get("out",())), cls
    return [leader(lineage,field)], set(), ""


def primary(state,category,field):
    return ranking(state,category,field)[0][0]


def judged(state, item, rows):
    """What each attribute of one CI is, from everything that was said about it. rows: (feed, what was said, its ref).
    The first source in the order that says something is shown. An exception on the CI comes before the order of its class."""
    grouped, result = {}, {}
    for feed,row,ref in rows:
        for field,value in row["fields"].items():
            name = agreed(field,value) or value
            grouped.setdefault(field, []).append(dict(feed=feed, value=name,
                ref=ref, observed=row["observed"], actor=row["actor"], **({"said":value} if name != value else {})))
    for field, said in grouped.items():
        order, out, ruled = ranking(state,item["category"],field)
        own = item.get("own",{}).get(field)
        if not own and field in item.get("corrected",()) and any(f["feed"] == "Manual" for f in said):
            own = dict(way="corrected",source="Manual")
        if own and own.get("source"):
            order, out = [own["source"],*(s for s in order if s != own["source"])], out-{own["source"]}
        facts = [f for f in said if f["feed"] not in out]
        chosen = next((c for s in order if (c := [f for f in facts if f["feed"] == s])),[])
        # If none of them says anything, what a person wrote counts, or what all others say alike.
        best = chosen or [f for f in facts if f["feed"] == "Manual"] or facts
        unique = len({digest(f["value"]) for f in best}) == 1
        value, differ = best[0]["value"] if unique else None, len({digest(f["value"]) for f in facts}) > 1
        if own and own["way"] == "locked":
            value, differ = own["value"], any(digest(f["value"]) != digest(own["value"]) for f in facts)
        locked = bool(own and own["way"] == "locked")
        result[field] = dict(priority="Manual" if locked else chosen[0]["feed"] if chosen else order[0], leads=order[0], facts=facts,
            value=value, provisional=not chosen and not locked, conflict=differ,
            # A person decided what counts here, so different values are no open question.
            decided=bool(value is not None and (own or ruled and chosen)), rule=ruled,
            **({"own":own} if own else {}), **({"unused":[f for f in said if f["feed"] in out]} if out else {}))
    return result


def resolve(state):
    said = {key: [("Manual",item,key)] for key,item in state["item"].items()}
    for ref, link in state["link"].items():
        if link["target"]:
            source = state["source"][ref]
            said[link["target"]].append((source["feed"],source,ref))
    for key, rows in said.items():
        state["item"][key]["resolved"] = judged(state,state["item"][key],rows)


def settled(field, value, saved):
    """After an update a machine keeps a little more memory for itself and says a slightly smaller size. Less than a thousandth is no change: what was accepted stays."""
    sizes = LIST.get(field,{}).get("unit") == "byte" and isinstance(value,int) and isinstance(saved,int)
    return saved if sizes and abs(value-saved)*1000 < saved else value


def propose(state, appstate, provider, rows, index):
    """What each record would mean here: its class and attributes in our words, and which CIs it could be."""
    proposals = []
    for row in rows:
        key = row["source"]
        rule = state["mapping"].get(key, {})
        category = rule.get("category", appstate["settings"].get(key, ALL_DEFAULTS[key]))
        if category == "Skip":
            continue
        names = rule.get("fields", {})
        old = state["source"].get(row["ref"], {})
        if old and named.nameless(row):
            row = dict(row,name=old["name"])
        raw = {k:settled(names.get(k,k),v,(old.get("raw") or {}).get(k)) for k,v in row["fields"].items()}
        fields = {names.get(k,k):v for k,v in raw.items() if names.get(k) != "Skip"}
        require(len(fields) == sum(names.get(k) != "Skip" for k in raw),
                "Two fields map to the same attribute. Review mappings.")
        mapped = dict(row,raw=raw,fields=fields,feed=feed_of(provider,key),category=category,
                      place=rule.get("place",""))
        reasons=candidates(index,row["name"],{**raw,**fields})
        if key in LINK_ONLY:
            # An address says which machine it is, a name does not. Anything else on the network is nobody's business here.
            reasons={k:why for k,why in reasons.items() if {"MAC","IP address"} & set(why) and "Compute" in parents(state["class"],state["item"][k]["category"])}
            if not reasons and not state["link"].get(row["ref"]):
                continue
        if key in WRITTEN and not reasons and not state["link"].get(row["ref"]):
            reasons = {k:[written.LONGER] for k in written.meant(state,row)}
        if key in WRITTEN and not mapped["place"]:
            mapped["place"] = old.get("place","") if old else written.stands(state,row)
        part = reviewed_part(mapped,names)
        proof = digest(part)
        linked = state["link"].get(row["ref"], {}).get("target")
        effective=state["item"][linked]["category"] if linked else category
        shown=state_fields(key,names)
        # Compare the saved record itself. An older saved proof still included state.
        same=bool(linked and old) and digest(reviewed_part({k:old.get(k) for k in mapped},names))==proof
        proposals.append(dict(mapped,proof=proof,matches=list(reasons),match_reasons=reasons,linked=linked,
                              priorities={f:primary(state,effective,f) for f in fields},
                              match_priorities={target:{f:primary(state,state["item"][target]["category"],f)
                                                for f in fields} for target in reasons},
                              renamed=bool(linked and old.get("name")!=row["name"]),
                              unchanged=same,
                              state={f:v for f,v in fields.items() if f in shown},
                              saved={f:v for f,v in old.get("fields",{}).items() if linked and f in shown}))
    return proposals


def hosted(state, rules, proposals):
    """What runs where, for kinds of records that say under runs_on which other kind of this tool is their host."""
    placements, hosts = [], {}
    for row in proposals:
        rule = rules[row["source"]].get("runs_on")
        if not rule or not steady(state,row):
            continue
        if rule["kind"] not in hosts:
            hosts[rule["kind"]] = {r["external"]:r["linked"] for r in proposals if r["source"]==rule["kind"] and steady(state,r)}
        guest = row["linked"]
        host = hosts[rule["kind"]].get(row["fields"].get(rule["attribute"]))
        if not host or host==guest or retired(state,host) or retired(state,guest):
            continue
        active = [r["target"] for r in state["relation"].values() if r["active"] and
                  r["subject"]==guest and r["name"]=="runs-on"]
        if host not in active:
            placements.append(dict(guest=guest,host=host,previous=active,name="runs on",ports=[],was=[],why=rule["why"],sure=True))
    return placements


def preview(state, appstate,provider=FIRST,connection="",got=None):
    """got: a list that keeps one reading, so that a step which looks twice asks the source once."""
    require(provider in APPS,"Unknown provider.")
    require(appstate["enabled"], "Connect and enable the provider first")
    if hasattr(APPS[provider],"connections"):
        saved=connections(provider)
        require(connection in saved or not connection and len(saved)==1,f"Choose one of the {LABELS[provider]} connections.")
        require(not APPS[provider].config(connection).get("paused"),"This connection is paused. Resume it in the App Store.")
    else:
        require(not connection,"This provider has a single connection.")
    wired=[]
    app=APPS[provider]
    try:
        if app.manifest.get("wired"):
            reading = got[0] if got else app.read(settings_of(provider,connection))
            if got == []:
                got.append(reading)
            rows, status, wired = deepcopy(reading) if got else reading
        else:
            rows, status = app.discover(settings_of(provider,connection))
    except Told as exc:
        # These texts are written in the app and hold no address and no answer.
        raise HTTPException(502, str(exc)) from None
    except (ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, RecursionError, httpx.HTTPError):
        raise HTTPException(502, "Cannot read the provider. Check connection, certificate and access.") from None
    index=index_inventory(state)
    # First of all: what may be personal and is written down nowhere ends here.
    rows, others = written.pick(state,index,rows)
    status = {**status,**others}
    # An app cannot bring values that the model does not know. What does not fit is left out and counted.
    odd = []
    for row in rows:
        row["fields"], refused = gate(row["fields"])
        odd += [k for k,_ in refused]
    if odd:
        status = dict(status,**{"Values that do not fit, left out":f"{len(odd)} ({', '.join(sorted({LIST[k]['label'] if k in LIST else k for k in odd}))})"})
    # What a device is plugged into suggests a connection. It is no attribute of the record.
    uplinks={row["ref"]:row.pop("uplink") for row in rows if "uplink" in row}
    ports={row["ref"]:[port] for row in rows if (port:=row.pop("port",None))}
    for row in rows:
        # The settings of a machine could not be read this time. That is no sign that its address is gone.
        if row.pop("unread",False):
            before = state["source"].get(row["ref"],{}).get("raw",{})
            row["fields"].update({k:before[k] for k in LEARNED.get(row["source"],()) if k in before})
    verdict=runs.judge(state,provider,connection,rows,status)
    proposals=named.successors(state,propose(state,appstate,provider,rows,index),verdict[2])
    placements=hosted(state,app.manifest["discovery"],proposals)
    more,plugged=wiring.suggest(state,index,proposals,uplinks,ports,wired)
    if app.manifest.get("joins_websites"):
        more+=websites.connect(state,index,proposals)
    placements,refused=wiring.wanted(state,wiring.mark(placements+more))
    return {"rows":proposals, "status":status, "revision":state["revision"],"placements":placements,"refused":refused,"judged":verdict,
            **({"wired":plugged} if wired else {})}


def change(db, user, state, c, proposal, ports=None):
    kind, ref, name = c.kind, c.ref or uuid4().hex, c.name.strip()
    classes, places, items = state["class"], state["place"], state["item"]
    if kind=="class":
        require(ref!="service-offering" and c.parent!="service-offering","Use People → Responsibilities for offerings.")
    if kind in ("class", "place"):
        tree = state[kind]
        require(kind != "place" or OUTSIDE not in (ref,c.parent), "“Outside” is built in. It has no locations inside of it and keeps its name.")
        require(name and (not c.ref or ref in tree) and (not c.parent or c.parent in tree))
        require(ref not in SEEDS and ref not in parents(tree, c.parent), "Invalid parent or cycle")
        require(not any(k != ref and v["parent"] == c.parent and v["name"].casefold() == name.casefold()
                        for k, v in tree.items()), "Already exists under that parent")
        body = dict(name=name, parent=c.parent, category=c.category[:80])
        if kind == "class":
            guide = c.guide if c.guide is not None else tree.get(ref, {}).get("guide")
            if guide is not None:
                require(all(s.strip() and len(s)<=600 for s in guide),
                        "Complete the description, usage and example or leave all three blank.")
                body["guide"] = [s.strip() for s in guide]
    elif kind == "item" and c.action == "life":
        old = items.get(ref)
        require(old and c.life in care.OPEN and (c.life != lifecycle(old) or c.life in care.DATED) and c.reason.strip(),
                "Choose another state and give a reason.")
        from core.articles import directory
        today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
        try:
            more = care.check_life(c.life, c.until, c.party, today, directory(db,user.tenant))
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        if c.life == "archived":
            missing = next((why for check in ARCHIVE if (why := check(db,user.tenant,state,ref))),"")
            require(not missing, missing)
        if c.life == "retired":
            from core import still
            left = [p["text"] for p in still.points(db,user.tenant,state,ref)]
            require(not left or c.anyway, "Not finished yet: "+" ".join(left[:3])+(f" And {len(left)-3} more." if len(left) > 3 else "")+
                    " Finish it, or say that it stays on purpose.")
            if left:
                more["left"] = left[:20]
            require(not any(item.get("service")==ref and not retired(state,key) for key,item in items.items()),
                    "Retire its offerings first.")
        elif old.get("service"):
            require(not retired(state,old["service"]), "Restore its service first.")
        # The purpose of the item stays as it was. The reason belongs to this change of state.
        body = kept_of(old)
        write(db, user, "item", ref, dict(body,life=dict(state=c.life,reason=c.reason.strip(),**more)))
        return {"ref": ref}
    elif kind == "item" and c.action == "care":
        old = items.get(ref)
        require(old and c.care is not None and not retired(state,ref), "Choose a CI that is not retired.")
        try:
            wanted = care.check_care(c.care)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        body = kept_of(old)
        if old.get("life"):
            body["life"] = old["life"]
        write(db, user, "item", ref, dict(body,care=wanted))
        return {"ref": ref}
    elif kind == "item":
        require(c.life in ("", "planned") and (not c.life or not c.ref), "Change the state on its own, with a reason.")
        require(name and (not c.ref or ref in items) and c.category in classes and
                (not c.place or c.place in places) and c.reason.strip(), "Add a name, class and purpose")
        require(all(k.strip()==k and 0<len(k)<=64 and len(str(v))<=512 for k,v in c.fields.items()))
        before = items.get(ref,{}).get("fields",{})
        # Values saved earlier may stay. Everything new passes the gate of the model.
        kept = {k:v for k,v in c.fields.items() if k in before and before[k] == v}
        good, refused = gate({k:v for k,v in c.fields.items() if k not in kept},own=True)
        require(not refused, " ".join(why for _,why in refused))
        existing=items.get(ref,{})
        # What it inherits is not written down a second time. Then it is right by itself after a move.
        through, inherits = existing.get("through"), bool(existing.get("through")) and c.place in ("",existing["place"])
        require(inherits or not through or through not in carriers(state,ref,("runs-on",)),
                f"It runs on {items[through]['name'] if through else ''}, so it stands where that stands. Change the location there.")
        body = dict(name=name, category=c.category, place="" if inherits else c.place, fields=renamed(kept|good))
        if existing and (had := named.before(existing,name)):
            body["earlier"]=had
        if stands := sorted({k for k in (*existing.get("corrected",()),*c.corrected) if k in body["fields"]}):
            body["corrected"]=stands
        # An exception stays, except where a person wrote a new value now.
        if own := {k:v for k,v in existing.get("own",{}).items() if k not in c.corrected and c.fields.get(k) == before.get(k)}:
            body["own"]=own
        if c.category=="service-offering" or existing.get("service"):
            require(existing.get("service") and c.category=="service-offering" and name==existing["name"],
                    "Manage offering names and parent services under People → Responsibilities.")
            body["service"]=existing["service"]
        if c.life:
            body["life"]=dict(state=c.life,reason=c.reason.strip())
        elif existing.get("life"):
            body["life"]=existing["life"]
        if existing.get("care"):
            body["care"]=existing["care"]
        if "Service" not in parents(classes,c.category):
            require(not db.execute("SELECT 1 FROM knowledge_scope WHERE tenant=%s AND service=%s LIMIT 1",
                                  (user.tenant,ref)).fetchone(),"This service has stewardship assignments.")
    elif kind == "relation":
        require(name and c.subject in items and c.target in items and c.subject != c.target and c.reason.strip(),
                "Select two different CIs and explain the relationship")
        require(c.action=="undo" or not retired(state,c.subject) and not retired(state,c.target),
                "Restore the retired CI before linking it.")
        key = relation_key(name)
        # The ref uses the label, as before keys were stored, so existing links keep theirs.
        ref = digest([c.subject, RELATION_LABELS.get(key, name).casefold(), c.target])
        if c.action == "undo":
            if ref not in state["relation"]:
                ref = digest([c.subject, name.casefold(), c.target])
            # A stored link can be undone even if its name is no longer accepted.
            if ref in state["relation"]:
                key = state["relation"][ref]["name"]
        require(key, "Choose a relationship from the list, or start a new name with x-.")
        if c.action not in ("undo","refuse"):
            for end,item in (("from",c.subject),("to",c.target)):
                excluded = EXCLUDED.get(key,{}).get(end,[])
                wrong = next((cls for cls in parents(classes,items[item]["category"]) if cls in excluded), None)
                require(not wrong, f"'{RELATION_LABELS.get(key,key)}' does not allow this class at the '{end}' end: {wrong}.")
        require(c.action != "refuse" or not state["relation"].get(ref,{}).get("active"),"This connection is in use. End it instead.")
        body = dict(subject=c.subject, name=key, target=c.target, active=c.action not in ("undo","refuse"))
        if c.action == "refuse":
            body["refused"] = True
        # Where it is plugged in, as a source reported it. A person who saves the link again does not lose it.
        known = state["relation"].get(ref, {})
        ports = ports or (known.get("ports") if known.get("active") else None)
        if ports and body["active"]:
            body["ports"] = ports
    elif kind == "policy":
        require(c.category in classes and name and c.target in PROVIDERS)
        ref = digest([c.category, name])
        body = dict(category=c.category, name=name, target=c.target, order=[c.target], out=[])
    elif kind == "mapping":
        tool = LABELS.get(OF_SOURCE.get(ref))
        if only := ONLY.get(tool):
            require(c.category=="Skip" or (c.category in classes and only in parents(classes,c.category)
                    and c.category!="service-offering"),f"Choose a {only.lower()} class for {tool}.")
        require(ref in ALL_DEFAULTS and (c.category in classes or c.category == "Skip"))
        require(not c.place or c.place in places)
        require(all(k and isinstance(v,str) and v.strip()==v and 0<len(v)<=64 for k,v in c.fields.items()))
        body = dict(category=c.category, place=c.place, fields=c.fields)
    elif kind == "link":
        old = state["link"].get(ref, {}).get("target")
        if c.action == "undo":
            require(old or state["link"].get(ref, {}).get("action") == "skip")
            target = ""
        elif c.action == "skip":
            # Nothing is created or linked. The record comes back when the source reports something else.
            require(proposal and c.reason.strip(), "Say why this is not needed here.")
            require(not old, "This record is linked. Retire the CI or undo the link instead.")
            target = ""
        else:
            require(proposal and c.reason.strip(), "Explain why this record matters")
            require(old or not proposal["raw"].get("template"),
                    "This is a template, not a machine. Choose Not needed here.")
            if c.action in ("create","distinct"):
                require(proposal["source"] not in LINK_ONLY,"This says more about a machine that is there. It cannot become a CI.")
                require(not proposal.get("matches") or c.action=="distinct",
                        "Review matches before confirming a separate identity.")
                require(not old and proposal["category"] in classes and proposal["category"]!="service-offering")
                target = uuid4().hex
                write(db, user, "item", target, dict(name=name or proposal["name"],
                      category=proposal["category"], place=proposal["place"], fields={}, reason=c.reason))
            else:
                require(c.action == "link" and c.target in items and (not old or old==c.target))
                target = c.target
                # The record under its old name is gone, and this one takes its place. One of them is enough.
                gone = proposal.get("successor_of")
                if gone and state["link"].get(gone,{}).get("target") == target:
                    write(db,user,"link",gone,dict(target="",action="moved",reason=c.reason))
                    state["link"][gone] = dict(state["link"][gone],target="",action="moved")
                if only := ONLY.get(proposal["provider"]):
                    require(only in parents(classes,items[target]["category"]),f"Link a {only.lower()} CI.")
                if proposal["provider"] in SINGLE:
                    require(not any(k!=ref and link["target"]==target and
                        state["source"][k].get("provider")==proposal["provider"] for k,link in state["link"].items()),
                        f"This CI already has a {proposal['provider']} identity. Review the existing link first.")
            write(db,user,"source",ref,{k:v for k,v in proposal.items() if k not in PREVIEW_ONLY})
        body = dict(target=target, action=c.action)
        if c.action == "skip":
            body["seen"] = reported(proposal)
    else:
        raise HTTPException(422, "Unknown change")
    write(db, user, kind, ref, dict(body,reason=c.reason))
    return {"ref": ref}


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider: str
    connection: str = Field(default="", max_length=63)
    proof: str
    reason: str = Field(max_length=1000)


def chosen(provider, connection):
    """With a single connection its name may be left out."""
    saved = list(connections(provider)) if provider in APPS and not connection else []
    return saved[0] if len(saved)==1 else connection


def simulate(state, config, provider, connection=""):
    connection = chosen(provider, connection)
    result = preview(state, config, provider, connection)
    resolve(state)
    rows = result["rows"]
    complete = bool(result["status"]) and all(str(v).isdigit() for v in result["status"].values())
    plan = plan_discovery(rows, state, complete)
    for row in rows:
        if plan[row["ref"]][0] == "create" and (
                row["category"] != ALL_DEFAULTS[row["source"]] or row["fields"] != row["raw"]):
            plan[row["ref"]] = ("review", "Custom mapping")
    if APPS[provider].manifest.get("joins_websites"):
        included = [r for r in rows if plan[r["ref"]][0] != "skipped"]
        result["websites"] = websites.preview(included, result["judged"][0] == "complete", state)
    result["plan"] = plan
    from core.offers import offers
    result["offers"] = offers(state,result)
    result["moved"] = wiring.moved(state, LABELS[provider], result["placements"])
    result["batch"] = digest([provider, connection, config["revision"], state["revision"], plan,
                              sorted((r["ref"], r["proof"]) for r in rows)])
    return result


def register_inventory(app, identity, connect):
    @app.get("/inventory")
    def inventory(user=Depends(identity)):
        with connect() as db:
            state = snapshot(db, user.tenant)
            settings = {k:v for p in APPS for k,v in current(db,user.tenant,p)["settings"].items()}
            offered = feeders(db,user.tenant) if full(user) else []
            ai = textmodel.name() if manager(user) and textmodel.ready(db,user.tenant) else ""
            resolve(state)
            from core import dots, impact
            facts = dots.open_to(dots.stored(db,user.tenant),full(user))
            stops, where = impact.hanging(state), impact.whereabouts(state)
            given = [give(db,user.tenant,state,facts,where) for give in ALSO]
        for key,item in state["item"].items():
            more = {k:v for each,_ in given for k,v in each(key,item).items()}
            item["plan"] = care.plan(item,more.pop("loss",False),care.holds(parents(state["class"],item["category"])))
            item.update(more,stops=stops.get(key,0),where=where[key])
        for ref,link in state["link"].items():
            if link["target"]:
                state["source"][ref]["known_by"] = named.recognised(state["source"][ref],APPS[k].manifest["discovery"] if (k := OF_SOURCE.get(state["source"][ref]["source"])) else {})
        defaults = {k:settings.get(k, v) for k,v in ALL_DEFAULTS.items()}
        choices = dict(states={k:care.STATES[k] for k in care.OPEN},dated=care.DATED,uses=care.USES,words=care.WORDS)
        # What the tools report stands beside the recorded attributes and is searched with them. It is no part of the inventory.
        said_by_tools = {key:[[f["attribute"],dots.readable(f["value"]) if isinstance(f["value"],str) else f["value"]] for f in rows] for key,rows in facts.items()}
        from core import planned
        return dict(state, **{k:v for _,whole in given for k,v in whole.items()}, called=named.elsewhere(state) if manager(user) else {}, should=planned.should(state), reported=said_by_tools, care=choices, relations=GUIDE["relationships"], manager=manager(user), providers=PROVIDERS, defaults=defaults, feeders=offered,
                    feeds=ALL_FEEDS, primary_rules=PRIMARY_RULES, ai=ai, full=full(user))

    @app.get("/inventory/history/{kind}/{ref}")
    def history(kind: str, ref: str, user=Depends(identity)):
        with connect() as db:
            return db.execute("""SELECT r.revision,r.actor,r.recorded_at,r.body,COALESCE('agent:'||p.agent,'assistant:'||p.person) AS proposed_by FROM inventory_revision r
                LEFT JOIN proposal_end e ON e.change=r.revision LEFT JOIN proposal p ON p.id=e.proposal
                WHERE r.tenant=%s AND r.kind=%s AND r.ref=%s ORDER BY r.revision DESC""",
                (user.tenant,kind,ref)).fetchall()

    @app.post("/inventory")
    def save(c: Change, user=Depends(identity)):
        if not manager(user) or c.kind not in editing.RECORDS and not full(user):
            raise HTTPException(403, "Administrator required")
        proposal = None
        if c.kind == "link" and c.action != "undo":
            require(c.provider in APPS)
            with connect() as db:
                state = snapshot(db,user.tenant)
                config = current(db,user.tenant,c.provider)
            proposals = preview(state,config,c.provider,c.connection)["rows"]
            proposal = next((p for p in proposals if p["ref"]==c.ref and p["proof"]==c.proof),None)
            if not proposal or proposal["unchanged"]:
                raise HTTPException(409, "Source changed or already saved. Run discovery again.")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)", (user.tenant,))
            state = snapshot(db, user.tenant)
            if state["revision"] != c.revision or (proposal and
                    current(db,user.tenant,c.provider)["revision"] != config["revision"]):
                raise HTTPException(409, "Inventory changed. Reload before reviewing.")
            return change(db, user, state, c, proposal)

    @app.post("/inventory/discover")
    def scan(user=Depends(identity),provider:str=FIRST,connection:str=""):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        with connect() as db:
            state = snapshot(db, user.tenant)
            config = current(db, user.tenant, provider)
            started = db.execute("SELECT now() AS now").fetchone()["now"]
        mark = schedule.basis(state, config)
        connection = chosen(provider, connection)
        try:
            result = simulate(state,config,provider,connection)
        except HTTPException as exc:
            if exc.status_code == 502:
                with connect() as db:
                    runs.record(db,user,provider,connection,started,"failed",exc.detail,{},[],basis=mark)
            raise
        outcome, problem, missing = result["judged"]
        with connect() as db:
            run_id = runs.record(db,user,provider,connection,started,outcome,problem,result["status"],missing,
                                 basis=mark,plan=runs.summary(result["plan"]))
            findings.keep(db,user.tenant,provider,connection,run_id,outcome,result["rows"],result["plan"],result.pop("moved"))
            result.update(outcome=outcome,problem=problem,missing=runs.absent(db,user.tenant,state,provider,connection))
        # Somebody looked. Nothing is changed, it is only noted what autopilot would have done.
        autopilot.after_run(connect,user.tenant,provider,connection,run_id,result)
        result.pop("judged")
        runs.follow(connect,user.tenant,user.subject,provider)
        from core import dots
        dots.later(connect,user.tenant)
        return result

    @app.get("/inventory/runs")
    def run_history(provider:str=FIRST,connection:str="",user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            rows = runs.history(db,user.tenant,provider,connection)
            if any(r["trigger"] == "agent" for r in rows):
                from core.shared_graph import latest
                known = latest(db,user.tenant)
                rows = [dict(r,by=known.get(r["actor"][6:],{}).get("name","An agent")) if r["trigger"] == "agent" else r for r in rows]
            return {"runs":rows}

    @app.post("/inventory/apply-discovery")
    def apply_discovery(batch: Batch, user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        provider = batch.provider
        require(provider in APPS and batch.reason.strip())
        with connect() as db:
            state = snapshot(db, user.tenant)
            config = current(db, user.tenant, provider)
        result = simulate(state, config, provider, batch.connection)
        if result["batch"] != batch.proof:
            raise HTTPException(409, "Discovery changed. Preview again.")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)", (user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))", (user.tenant, provider))
            if (snapshot(db, user.tenant)["revision"] != state["revision"] or
                    current(db, user.tenant, provider)["revision"] != config["revision"]):
                raise HTTPException(409, "Inventory or connection changed. Preview again.")
            count = 0
            for row in result["rows"]:
                action = result["plan"][row["ref"]][0]
                if action not in ("create", "refresh"):
                    continue
                request = Change(revision=state["revision"], kind="link", provider=provider,
                                 ref=row["ref"], action="create" if action=="create" else "link",
                                 target=row["linked"] or "", reason=batch.reason)
                change(db, user, state, request, row)
                count += 1
            require(count, "No eligible changes")
            # Also save new readings of state for records that need no review.
            for row in result["rows"]:
                if result["plan"][row["ref"]][0] != "unchanged" or row["state"] == row["saved"]:
                    continue
                old = state["source"][row["ref"]]
                body = {k:v for k,v in row.items() if k not in PREVIEW_ONLY}
                # Keep the reviewed revision, so earlier identity decisions stay valid.
                write(db, user, "source", row["ref"],
                      dict(body, reviewed_revision=old.get("reviewed_revision", old["revision"])))
            return {"applied": count}

    @app.post("/inventory/service/{ref}")
    def assist(ref: str, user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        with connect() as db:
            state = snapshot(db,user.tenant)
            provider = textmodel.ready(db,user.tenant)
        require(provider is not None, f"Enable {textmodel.name()} first")
        require(ref in state["item"] and "Service" in parents(state["class"],state["item"][ref]["category"]))
        # Only send predefined broad class labels. No names, values, evidence or custom labels.
        types = set()
        for edge in state["relation"].values():
            if edge["active"] and edge["subject"] == ref:
                category = state["item"][edge["target"]]["category"]
                types.add(next((k for k in parents(state["class"],category) if k in TREES),"Other"))
        prompt = ("Suggest two short questions to check missing service dependencies. "
                  "Do not infer ownership. Related categories: " + ", ".join(sorted(types) or ["none"]))
        # Name the integration only when exactly one linked source belongs to the service.
        linked = {state["source"][k].get("provider","").lower()
                  for k,link in state["link"].items() if link["target"]==ref}-{""}
        meter = Meter(connect,user,"service_questions",linked.pop() if len(linked)==1 else None)
        try:
            suggestion = textmodel.generate(provider["settings"],prompt,meter=meter)
        except (ValueError, KeyError, TypeError, IndexError, httpx.HTTPError):
            raise HTTPException(502,meter.explain("Service questions unavailable. Review manually.")) from None
        return {"suggestion":suggestion,"cost":meter.note}
