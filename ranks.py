"""Which source counts for a field. An administrator puts the sources of a class in an order, leaves one out, or makes an exception on one CI.

Nothing that a source said is changed. The order is applied whenever a value is shown, so it can be taken back at any time."""
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from attributes import LIST, written
from discovery import digest
import integrations
from integrations import manager
from inventory import ALL_DEFAULTS, ALL_FEEDS, FEEDS, PROVIDERS, kept_of, parents, ranking, resolve, retired, snapshot, write
import owned
import named
from providers import APPS, LABELS, leader
from reconcile import LINK_ONLY

BY_HAND = "Manual"
ASSETS = "assets"


def fields(state, only=""):
    """Every field of a class where two or more sources speak, or where somebody set an order. The ones with different values come first.
    only: every field of this one class that has a value. state is resolved."""
    rows = {}
    def row(category, field):
        return rows.setdefault((category,field),dict(category=category,field=field,cis=0,differ=0,sources={},against={},exceptions=[]))
    for key,item in state["item"].items():
        if retired(state,key) or only and item["category"] != only:
            continue
        for field,v in item["resolved"].items():
            said = {f["feed"] for f in (*v["facts"],*v.get("unused",()))}
            if not only and len(said) < 2 and not v.get("own") and not v["rule"]:
                continue
            r = row(item["category"],field)
            r["cis"] += 1
            r["differ"] += len({digest(f["value"]) for f in v["facts"]}) > 1
            for s in said:
                r["sources"][s] = r["sources"].get(s,0)+1
                mine = {digest(f["value"]) for f in (*v["facts"],*v.get("unused",())) if f["feed"] == s}
                if any(digest(f["value"]) not in mine for f in (*v["facts"],*v.get("unused",())) if f["feed"] != s):
                    r["against"][s] = r["against"].get(s,0)+1
            if own := v.get("own"):
                r["exceptions"].append(dict(item=key,name=item["name"],way=own["way"],source=own.get("source","")))
    for rule in state["policy"].values():
        if rule["target"] and (not only or rule["category"] == only):
            row(rule["category"],rule["name"])
    for r in rows.values():
        ordered(state,r)
    return sorted(rows.values(),key=lambda r:(not r["differ"],-len(r["sources"]),r["label"].casefold(),state["class"][r["category"]]["name"]))


def ordered(state, r, silent=()):
    """The order as it counts now. silent: connected sources that could say something and do not yet."""
    order, out, ruled = ranking(state,r["category"],r["field"])
    # Those that nobody placed yet stand below, in the way they count without an order: by hand first, then by name.
    rest = sorted((s for s in {*r["sources"],*silent} if s not in order and s not in out),key=lambda s:(s != BY_HAND,s))
    r.update(label=LIST.get(r["field"],{}).get("label",r["field"]),order=[*order,*rest],out=sorted(out),rule=ruled,placed=len(order) if ruled else 0,
             classes=[dict(id=c,name=state["class"][c]["name"]) for c in parents(state["class"],r["category"])])
    # The source that knows this best, as its app says. It counts first by itself, until somebody sets another order.
    best = leader(list(parents(state["class"],r["category"])),r["field"])
    r["best"] = "" if best == BY_HAND else best
    r["exceptions"].sort(key=lambda x:x["name"].casefold())
    return r


def kinds(state, on, lineage=None):
    """Every kind of record that the apps may report about CIs of this class: (app, key of the kind, its rule, what an administrator mapped).
    lineage: the class and the classes above it, or None for every class."""
    for app in APPS.values():
        key, targets = app.manifest["id"], {m["source"]:m["targets"] for m in app.manifest.get("mappings",[])}
        for source,rule in app.manifest["discovery"].items():
            mapped = state["mapping"].get(source,{})
            if mapped.get("category") == "Skip" or on[key]["settings"].get(source) == "Skip" and not mapped.get("category"):
                continue
            if lineage is None or {*targets.get(source,()),ALL_DEFAULTS[source],mapped.get("category")} & set(lineage):
                yield key, source, rule, mapped


def reports(state, on, lineage=None):
    """(attribute, source, whether it is connected) for everything that the apps may report about CIs of this class. From their manifests
    and from what an administrator mapped, so no tool is asked."""
    found = set()
    for key,source,rule,mapped in kinds(state,on,lineage):
        names = mapped.get("fields",{})
        found |= {(names.get(a,a),FEEDS[source] if key == "node64" else LABELS[key],on[key]["enabled"]) for a in rule["attributes"] if names.get(a) != "Skip"}
    return found


# What a record shares with a CI, the surest first. It follows signals() in reconcile, where the CIs are looked up.
SIGNS = (("mac","MAC address"),("uuid","hardware ID"),("serial","serial number"),("address","IP address"))


def matching(state, on, lineage):
    """How each kind of record finds its CI, and whether it may bring a new one or only adds to one that is here."""
    rows = []
    for key,source,rule,_ in kinds(state,on,lineage):
        only = source in LINK_ONLY
        rows.append(dict(name=ALL_FEEDS[source],on=on[key]["enabled"],adds=[LIST[a]["label"] for a in rule["attributes"] if LIST[a]["kind"] != "state"],only=only,
                         by=[text for a,text in SIGNS if a in rule["attributes"] and not (only and a not in ("mac","address"))]+([] if only else ["name"]),known=named.BY.get(rule.get("known_by"),named.BY["name"])))
    return sorted(rows,key=lambda r:(not r["on"],r["name"].casefold()))


def helpers(on):
    """Attribute to the apps that know an agreed name for it. Each says so in its manifest."""
    found = {}
    for key,app in integrations.REGISTRY.items():
        for field,text in app.manifest.get("normalizes",{}).items():
            found.setdefault(field,[]).append(dict(app=key,name=app.manifest["name"],on=on[key]["enabled"],says=text))
    return found


def attributes(state, facts, on, category):
    """Every attribute of one class: what it means, who can fill it, who does, and how a value is written. state is resolved."""
    lineage = list(parents(state["class"],category))
    rows = {r["field"]:r for r in fields(state,category)}
    fresh = lambda field:rows.setdefault(field,dict(category=category,field=field,cis=0,differ=0,sources={},against={},exceptions=[]))
    can, seen = {}, {}
    for field,source,there in reports(state,on,lineage):
        fresh(field)
        can.setdefault(field,{})[source] = there
    # What the connected tools say when they are read together. It stands beside the order and does not follow it.
    for key,said in facts.items():
        if key in state["item"] and state["item"][key]["category"] == category and not retired(state,key):
            for field,source in {(f["attribute"],f["source"].split(" · ")[0]) for f in said}:
                fresh(field)
                seen.setdefault(field,{}).setdefault(source,0)
                seen[field][source] += 1
    reported = set(rows)
    for field,row in LIST.items():
        if not row.get("product") and not row.get("helper") and not row.get("replaced_by") and row["kind"] != "state":
            fresh(field)
    for field,r in rows.items():
        there = can.get(field,{})
        ordered(state,r,[BY_HAND,*(s for s in there if there[s])])
        off = sorted(s for s in there if not there[s] and s not in r["sources"])
        if not r["rule"]:
            r["order"] = [s for s in r["order"] if s not in off]
        about = LIST.get(field,{})
        if r["best"] not in {*there,*r["sources"]}:
            r["best"] = ""
        r.update(meaning=about.get("meaning",""),written=written(field) if about else ["A detail that somebody added here. It is kept as it was entered."],reading=about.get("kind") == "state",
                 off=off,together=dict(sorted(seen.get(field,{}).items())),by_hand=field not in reported)
    return sorted(rows.values(),key=lambda r:(r["by_hand"],r["reading"],not r["differ"],LIST.get(r["field"],{}).get("glance",99),r["label"].casefold()))


def of_assets(state, on):
    """The same for assets. A person saves an asset, so there is no order, only what tools offer for it."""
    told = {}
    for field,source,there in reports(state,on):
        if field in owned.HARDWARE:
            told.setdefault(field,{})[source] = there
    result = []
    for field,(label,text) in owned.WRITTEN.items():
        sources = told.get(field,{})
        result.append(dict(field=field,label=label,written=[text] if text else written(field),offers=sorted(s for s,there in sources.items() if there),off=sorted(s for s,there in sources.items() if not there)))
    return result


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    revision: int = Field(ge=0)
    field: str = Field(min_length=1,max_length=64)


class Order(Strict):
    category: str = Field(max_length=128)
    # Empty: back to the usual order.
    order: list[str] = Field(default_factory=list,max_length=30)
    out: list[str] = Field(default_factory=list,max_length=30)


class Own(Strict):
    item: str = Field(max_length=128)
    way: Literal["source","locked","usual"]
    source: str = Field(default="",max_length=80)
    reason: str = Field(default="",max_length=300)


def register_ranks(app, identity, connect):
    @app.get("/ranks.js")
    def script(user=Depends(identity)):
        return FileResponse("ranks.js",media_type="text/javascript")

    @app.get("/inventory/sources/order")
    def show(category: str = "", user=Depends(identity)):
        """Without a class the fields where several sources meet. With one, all its attributes. Everything comes from the database."""
        import dots
        with connect() as db:
            state = snapshot(db,user.tenant)
            if category and category != ASSETS and category not in state["class"]:
                raise HTTPException(404,"This class is gone. Choose another one.")
            on = {k:integrations.current(db,user.tenant,k) for k in integrations.REGISTRY} if category else {}
            facts = dots.open_to(dots.stored(db,user.tenant),manager(user)) if category else {}
        resolve(state)
        said = dict(manager=manager(user),revision=state["revision"],providers=PROVIDERS)
        if category:
            said["helpers"] = helpers(on)
        if category and category != ASSETS:
            said["matching"] = matching(state,on,list(parents(state["class"],category)))
        return said | dict(fields=of_assets(state,on) if category == ASSETS else attributes(state,facts,on,category) if category else fields(state))

    def begin(db, user, revision):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
        state = snapshot(db,user.tenant)
        if state["revision"] != revision:
            raise HTTPException(409,"Something changed meanwhile. Look at it again.")
        return state

    def need(ok, text):
        if not ok:
            raise HTTPException(422,text)

    @app.post("/inventory/sources/order")
    def order(o: Order, user=Depends(identity)):
        """For every CI of the class and of the classes below it."""
        with connect() as db:
            state = begin(db,user,o.revision)
            ref, both = digest([o.category,o.field]), [*o.order,*o.out]
            need(o.category in state["class"],"Choose a class.")
            need(o.field in LIST or any(o.field in i.get("fields",{}) for k in ("item","source") for i in state[k].values()),"Choose an attribute that is in use.")
            need(len(set(both)) == len(both) and set(both) <= set(PROVIDERS),"Name every source once.")
            need(o.order or not o.out,"At least one source has to count.")
            need(BY_HAND not in o.out,"What people enter by hand cannot be left out. Move it to the end.")
            need(o.order or state["policy"].get(ref,{}).get("target"),"This is the usual order already.")
            write(db,user,"policy",ref,dict(category=o.category,name=o.field,target=o.order[0] if o.order else "",order=o.order,out=o.out,reason=""))
        return dict(saved=bool(o.order))

    @app.post("/inventory/sources/exception")
    def exception(o: Own, user=Depends(identity)):
        """On one CI another source comes first, or the value stays as it is, until somebody ends it."""
        with connect() as db:
            state = begin(db,user,o.revision)
            item = state["item"].get(o.item)
            need(item and not retired(state,o.item),"Choose a CI that is not retired.")
            resolve(state)
            now, own = item["resolved"].get(o.field), dict(item.get("own",{}))
            need(now,"This CI has no such value.")
            body = kept_of(item,"life")
            if o.way == "usual":
                need(now.get("own"),"This follows the usual order already.")
                own.pop(o.field,None)
                body["corrected"] = [k for k in item.get("corrected",()) if k != o.field]
            else:
                need(o.reason.strip(),"Say why this CI is an exception.")
                if o.way == "source":
                    need(o.source in {f["feed"] for f in (*now["facts"],*now.get("unused",()))},"Choose a source that says something about this CI.")
                    own[o.field] = dict(way="source",source=o.source,reason=o.reason.strip(),by=user.subject)
                else:
                    need(now["value"] is not None,"There is no value to keep yet. Choose a source first.")
                    own[o.field] = dict(way="locked",value=now["value"],reason=o.reason.strip(),by=user.subject)
            body["own"] = own
            write(db,user,"item",o.item,{k:v for k,v in body.items() if k not in ("own","corrected") or v})
        return dict(saved=True)
