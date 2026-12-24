"""Which source counts for a field. An administrator puts the sources of a class in an order, leaves one out, or makes an exception on one CI.

Nothing that a source said is changed. The order is applied whenever a value is shown, so it can be taken back at any time."""
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from attributes import LIST
from discovery import digest
from integrations import manager
from inventory import KEPT, PROVIDERS, parents, ranking, resolve, retired, snapshot, write

BY_HAND = "Manual"


def fields(state):
    """Every field of a class where two or more sources speak, or where somebody set an order. The ones with different values come first. state is resolved."""
    rows = {}
    def row(category, field):
        return rows.setdefault((category,field),dict(category=category,field=field,cis=0,differ=0,sources={},exceptions=[]))
    for key,item in state["item"].items():
        if retired(state,key):
            continue
        for field,v in item["resolved"].items():
            said = {f["feed"] for f in (*v["facts"],*v.get("unused",()))}
            if len(said) < 2 and not v.get("own") and not v["rule"]:
                continue
            r = row(item["category"],field)
            r["cis"] += 1
            r["differ"] += len({digest(f["value"]) for f in v["facts"]}) > 1
            for s in said:
                r["sources"][s] = r["sources"].get(s,0)+1
            if own := v.get("own"):
                r["exceptions"].append(dict(item=key,name=item["name"],way=own["way"],source=own.get("source","")))
    for rule in state["policy"].values():
        if rule["target"]:
            row(rule["category"],rule["name"])
    for (category,field),r in rows.items():
        order, out, ruled = ranking(state,category,field)
        # Those that nobody placed yet stand below, in the way they count without an order: by hand first, then by name.
        rest = sorted((s for s in r["sources"] if s not in order and s not in out),key=lambda s:(s != BY_HAND,s))
        r.update(label=LIST.get(field,{}).get("label",field),order=[*order,*rest],out=sorted(out),rule=ruled,placed=len(order) if ruled else 0,
                 classes=[dict(id=c,name=state["class"][c]["name"]) for c in parents(state["class"],category)])
        r["exceptions"].sort(key=lambda x:x["name"].casefold())
    return sorted(rows.values(),key=lambda r:(not r["differ"],-len(r["sources"]),r["label"].casefold(),state["class"][r["category"]]["name"]))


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
    def show(user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
        resolve(state)
        return dict(manager=manager(user),revision=state["revision"],providers=PROVIDERS,fields=fields(state))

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
            body = {k:item[k] for k in (*KEPT,"life") if k in item}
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
