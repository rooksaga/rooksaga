"""Tenant graph projections and human-approved, time bounded assertions."""
from datetime import date
import json
import os
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import editing
from core.rights import recovery, role
from core.rights import manager
from core.reconcile import pairs
from core.inventory import parents, snapshot, require, resolve, lifecycle, retired

KINDS=("Organization","Organizational unit","Person","User account","Service account","Role","Agent")
LINKS={
    "belongs to":(["Person","user","group","Organizational unit","Agent","Service account"],["Organization","Organizational unit"]),
    "signs in as":(["Person","user"],["User account"]),
    "represents":(["user"],["Person"]),
    "uses account":(["Agent"],["Service account"]),
    "supervises":(["Person","group","user"],["Agent"]),
    "accountable for":(["Person","user","group"],["item"]),
    # For a group it is written down on the page of the service, see entitled.py.
    "may use":(["Organization","Organizational unit","Person"],["item"]),
    "supports":(["user","group","Organizational unit"],["item"]),
}
LATEST="""SELECT DISTINCT ON (id) id,revision,body,actor,recorded_at
    FROM graph_revision WHERE tenant=%s ORDER BY id,revision DESC"""


class Record(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True,str_max_length=500)
    id: UUID | None=None
    revision: int=Field(default=0,ge=0)
    type: Literal["entity","relationship","assignment","portfolio","verification","delegation","identity"]
    name: str=Field(default="",max_length=120)
    kind: str=""
    source: str=""
    target: str=""
    role: str=""
    binding: str=""
    evidence: str=Field(min_length=1,max_length=1000)
    authority: str=Field(min_length=1,max_length=150)
    origin: Literal["declared","discovered","inferred","confirmed"]="declared"
    confidence: int=Field(default=100,ge=0,le=100)
    start: date | None=None
    until: date | None=None
    active: bool=True
    basis: list[int | None]=Field(default_factory=list,max_length=3)
    criticality: Literal["Unassessed","Low","Moderate","High","Critical"]="Unassessed"
    commitment: str=""
    support: str=""
    outcome: str=""
    policy: Literal["Read only","Propose draft","Handle feedback","Ask people"]="Read only"


def agents():
    values=json.loads(os.getenv("GRAPH_AGENTS") or "{}")
    if os.getenv("KNOWLEDGE_AGENT"):
        values["default"]=os.environ["KNOWLEDGE_AGENT"]
    return values


def alias(user):
    if user.tenant==os.getenv("APP_STORE_TENANT") and not recovery(user):
        principal=os.getenv("AUTH_PLUGIN","basic")+":"+user.subject
        return next((k for k,v in agents().items() if v==principal),None)


# Everything under /me/ belongs to the person who is signed in: how they see things, their sessions and their assistants.
# Everyone may also give feedback and say what does not work. None of it touches a CI or an article, and an incident checks each step itself.
MINE="/me/"
OWN=("/feedback","/feedback/{feedback}/answer","/knowledge/lessons/{key}",
     "/incidents","/incidents/look","/incidents/{key}/step","/incidents/{key}/lesson")

# Who only reads can be in the group that keeps the list of people. These two check that themselves, before anything else.
KEEPERS=("/directory","/people/accounts")


def protected(auth):
    """Every route depends on this check. Anything not granted here is refused."""
    def identity(request:Request,user=Depends(auth)):
        granted=role(user)
        if user.visitor and request.method not in ("GET","HEAD"):
            # Without an exception, not even for what a reader may write.
            raise HTTPException(403,"This is a demo. Nothing can be changed here.")
        registered=alias(user) is not None
        if granted is None:
            raise HTTPException(403,"This account has no role yet. Ask the administrator for access.")
        if registered and granted!="agent":
            # Otherwise removing the registration would turn an agent into a person.
            raise HTTPException(403,"A registered agent needs the agent role")
        if granted=="guest":
            from core.reading import ROUTES
            if request.scope["route"].path not in ROUTES.get("GET" if request.method=="HEAD" else request.method,()):
                raise HTTPException(403,"Your access is for reading the articles that are open to you.")
        if granted=="reader" and request.method not in ("GET","HEAD") and not request.scope["route"].path.startswith(MINE) and request.scope["route"].path not in (*OWN,*KEEPERS):
            raise HTTPException(403,"Your role can read. Ask the administrator for the reviewer role.")
        if granted=="agent":
            if not registered:
                raise HTTPException(403,"This agent is not registered")
            route=request.scope["route"].path
            if route not in ("/graph","/knowledge/graph","/knowledge/articles/{article}",
                             "/knowledge/articles/{article}/suggest"):
                raise HTTPException(403,"Outside agent permissions")
        return editing.on(user,request.method,request.scope["route"].path)
    return identity


# Connections that have a better name now. What was saved under the old one is read as the new one.
RENAMED={"consumes":"may use"}


def latest(db,tenant):
    return {str(r["id"]):dict(r["body"],name=RENAMED.get(r["body"]["name"],r["body"]["name"]) if r["body"]["type"]=="relationship" else r["body"]["name"],
            id=str(r["id"]),revision=r["revision"],actor=r["actor"],verified=r["recorded_at"]) for r in db.execute(LATEST,(tenant,))}


def live(row,today):
    return bool(row and row["active"] and (not row["start"] or row["start"]<=today)
                and (not row["until"] or today<row["until"]))


def today(db):
    return db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"].isoformat()


def reviewed(source):
    """A later reading of state alone does not change the evidence a person saw."""
    return source.get("reviewed_revision",source["revision"])


def lock(db,tenant):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),7007)",(tenant,))


def agent_access(db,user,article=None,write=False):
    key=alias(user)
    if key is None:
        if write:
            raise HTTPException(403,"Designated agent required")
        return
    if write:
        lock(db,user.tenant)
    records=latest(db,user.tenant)
    day=today(db)
    agent=next((r for r in records.values() if r["type"]=="entity" and r["kind"]=="Agent"
                and r["binding"]==key and live(r,day)),None)
    if not agent:
        raise HTTPException(403,"Agent is inactive or unregistered")
    if not write:
        return
    source="entity:"+agent["id"]
    for row in records.values():
        if (row["type"]=="delegation" and row["source"]==source and row["target"]=="article:"+str(article)
                and live(row,day) and row["policy"]=="Propose draft"):
            return row["id"],row["revision"]
    raise HTTPException(403,"No current delegation for this article")


def append(db,user,body,key,revision):
    db.execute("""INSERT INTO graph_revision(tenant,id,revision,body,actor)
        VALUES(%s,%s,%s,%s,%s)""",(user.tenant,key,revision,Jsonb(body),user.subject))


def save(db,user,request):
    lock(db,user.tenant)
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),0)",(user.tenant,))
    graph=project(db,user.tenant,review=True)
    nodes=graph["nodes"]
    records=latest(db,user.tenant)
    row=request.model_dump(mode="json",exclude={"id","revision"})
    previous=records.get(str(request.id))
    if bool(request.id)!=bool(previous) or request.revision!=(previous or {}).get("revision",0):
        raise HTTPException(409,"Reload the current record before saving.")
    require(not any(isinstance(v,str) and "\x00" in v for v in row.values()))
    kind=request.type
    if previous:
        require(kind==previous["type"] and previous["active"],"Retired records cannot be reused.")
        if kind in ("relationship","verification"):
            require(request.name==previous["name"])
        for field in ("kind","source","target","role","binding"):
            require(row[field]==previous[field],"Retire the old connection before changing endpoints.")
    others=[r for r in records.values() if r!=previous]
    day=today(db)
    require(not request.until or not request.start or request.start<request.until,"End must follow start.")
    require(request.active or previous,"Create an active record first.")
    if not request.active:
        require(previous["active"],"Already retired.")
        row={k:previous[k] for k in row}
        row.update(active=False,evidence=request.evidence)
    elif kind=="entity":
        require(request.kind in KINDS and request.name,"Enter the entity name and type.")
        require(not request.start and not request.until)
        require(not any(r["type"]=="entity" and r["kind"]==request.kind and
                    r["name"].casefold()==request.name.casefold() for r in others),"That name is already in use.")
        if request.binding:
            require(request.kind=="Agent" and request.binding in agents() and
                    not any(r.get("binding")==request.binding for r in others),"Select an unused agent identity.")
    else:
        require(not request.binding)
        target=nodes.get(request.target,{})
        source=nodes.get(request.source,{})
        require(target and target.get("active",True),"Choose a current target.")
        if kind=="portfolio":
            require(target.get("service"),"Choose a service or offering.")
            require(not request.start and not request.until and not request.source)
            require(not any(r["type"]==kind and r["target"]==request.target and r["active"] for r in others),
                    "Edit the existing portfolio entry.")
        else:
            require(source and source.get("active",True) and request.source!=request.target,"Choose an active source.")
            if kind=="identity":
                require(request.origin=="confirmed" and request.name in ("same identity","distinct identities")
                        and not request.start and not request.until and not request.role)
                require(not any(r["type"]=="identity" and r["active"] and
                        {r["source"],r["target"]}=={request.source,request.target} for r in others),
                        "Retire the prior decision first.")
                if not any(c["source"]==request.source and c["target"]==request.target
                           and c["basis"]==request.basis for c in graph["candidates"]):
                    raise HTTPException(409,"Reload the candidate evidence.")
            elif kind=="relationship":
                allowed=LINKS.get(request.name)
                require(allowed and source["kind"] in allowed[0] and target["kind"] in allowed[1],
                        "Choose compatible endpoints.")
                if request.name=="belongs to":
                    seen={request.source}
                    current=request.target
                    while current:
                        require(current not in seen,"Organization hierarchy cycle.")
                        seen.add(current)
                        current=next((r["target"] for r in others if r["type"]==kind and r["active"]
                                      and r["name"]==request.name and r["source"]==current),None)
                    require(not any(r["type"]==kind and r["active"] and r["name"]==request.name and
                            r["source"]==request.source for r in others),"Retire the previous parent first.")
            elif kind=="assignment":
                require(source["kind"] in ("Person","user","group","Agent","Service account")
                        and nodes.get(request.role,{}).get("kind")=="Role"
                        and nodes[request.role]["active"] and request.until,"Choose a role and an end date.")
            elif kind=="delegation":
                require(source["kind"]=="Agent" and target["kind"] in ("article","item","class","place") and request.until
                        and row["until"]>day,"Select an agent, a published article or a part of the inventory, and a future end date.")
            elif kind=="verification":
                edge=next((e for e in graph["edges"] if e["source"]==request.source
                    and e["target"]==request.target and e["relation"]==request.name and not e.get("record")),None)
                require(edge,"Review a current source relationship.")
                if request.basis!=edge["basis"]:
                    raise HTTPException(409,"The underlying records changed. Reload and verify again.")
            require(not any(r["type"]==kind and r["active"] and (not r["until"] or r["until"]>day)
                and r["source"]==request.source and r["target"]==request.target and
                (kind=="delegation" or (r["name"]==request.name and r["role"]==request.role))
                for r in others),"Review the existing assignment or relationship first.")
    key=request.id or uuid4()
    append(db,user,row,key,request.revision+1)
    return dict(id=key,revision=request.revision+1)


def project(db,tenant,review=False):
    from core.articles import knowledge_graph
    state=snapshot(db,tenant)
    resolve(state)
    graph=knowledge_graph(db,tenant,state)
    nodes,edges=graph["nodes"],graph["edges"]
    records=latest(db,tenant)
    day=today(db)
    graph.update(as_of=day,version=1)
    from core import planned
    meant=planned.should(state)
    for key,item in state["item"].items():
        node=nodes["item:"+key]
        node.update(category=item["category"],line=list(parents(state["class"],item["category"])),service="Service" in parents(state["class"],item["category"]),
                    purpose=item["reason"],observed=item["observed"],life=lifecycle(item),use=item.get("care",{}).get("use",""),active=not retired(state,key))
        if key in meant:
            node["now"]=meant[key]
        node["fields"]={field:{k:v[k] for k in ("priority","conflict","provisional")}
                        for field,v in item["resolved"].items()}
        if item.get("service"):
            node["parent_service"]="item:"+item["service"]
            edges.append(dict(source="item:"+key,target=node["parent_service"],relation="offering of"))
    for key,link in state["link"].items():
        if link["target"]:
            source=state["source"][key]
            nodes["source:"+key]=dict(kind="Observation",name=source["feed"]+" · "+source["name"],
                                      revision=reviewed(source),observed=source["observed"])
            edges.append(dict(source="source:"+key,target="item:"+link["target"],relation="evidence for",
                              origin="discovered",evidence=link["reason"],actor=link["actor"],
                              observed=link["observed"],authority=source["feed"]))
    for key,r in records.items():
        if r["type"]=="entity":
            nodes["entity:"+key]=dict(kind=r["kind"],name=r["name"],revision=r["revision"],
                                      active=live(r,day),evidence=r["evidence"])
    for key,link in state["link"].items():
        if link["target"]:
            item=nodes["item:"+link["target"]]
            item["evidence_revision"]=max(item.get("evidence_revision",0),link["revision"],reviewed(state["source"][key]))
    # A knowledge assignment and its inventory offering have one canonical graph ID.
    aliases={k:"item:"+UUID(k[6:]).hex for k,n in nodes.items() if n["kind"]=="offering"}
    for key,item in aliases.items():
        nodes[item]["scope"]=key
        del nodes[key]
    edges[:]=[e for e in edges if not (e["source"] in aliases and e["relation"]=="offering of")]
    for edge in edges:
        for field in ("source","target"):
            edge[field]=aliases.get(edge[field],edge[field])
        source=nodes[edge["source"]]
        if edge.get("ref"):
            original=state["relation"][edge["ref"]]
            edge.update(actor=original["actor"],origin="declared",evidence=original["reason"],
                        observed=original["observed"])
        edge.setdefault("origin","derived" if edge.get("inherited") else "recorded")
        edge["basis"]=[source.get("revision"),nodes[edge["target"]].get("revision"),edge.get("revision")]
    may=written(db,tenant)
    for ref,row in may.items():
        for party in row["parties"] if row["id"] else ():
            source=nodes.get("directory:"+party)
            if source and source["active"] and nodes.get("item:"+ref,{}).get("active"):
                edges.append(dict(source="directory:"+party,target="item:"+ref,relation="may use",origin="declared",actor=row["actor"],observed=row["recorded_at"],
                                  evidence="Written down on the page of the service.",basis=[source["revision"],nodes["item:"+ref]["revision"],None]))
    for key,r in records.items():
        if not live(r,day) or r["type"]=="entity":
            continue
        # What somebody wrote down on the page of the service took the place of this one.
        if r["name"]=="may use" and r["source"].startswith("directory:") and may.get(r["target"].removeprefix("item:"),{}).get("id"):
            continue
        target=nodes.get(r["target"])
        if not target or not target.get("active",True):
            continue
        if r["type"]=="portfolio":
            target["portfolio"]={k:r[k] for k in ("outcome","support","commitment","criticality","revision","authority","evidence")}
            continue
        source=nodes.get(r["source"])
        if not source or not source.get("active",True):
            continue
        meta={k:r[k] for k in ("authority","evidence","confidence","origin","verified","actor","start","until","revision")}
        meta["record"]=key
        if r["type"]=="identity":
            unchanged=r["basis"]==[source["revision"],target["revision"],max(source.get("evidence_revision",0),target.get("evidence_revision",0))]
            if r["name"]=="same identity":
                edges.append(dict(source=r["source"],target=r["target"],relation=r["name"],stale=not unchanged,**meta))
        elif r["type"]=="verification":
            for edge in edges:
                if not edge.get("record") and all(edge[k]==r[k] for k in ("source","target")) and edge["relation"]==r["name"]:
                    edge["review"]=dict(meta,stale=edge["basis"]!=r["basis"])
        elif r["type"]=="assignment":
            role=nodes.get(r["role"])
            if role and role["active"]:
                edges.append(dict(source=r["source"],relation="holds role",target=r["role"],context=r["target"],**meta))
                edges.append(dict(source=r["source"],relation=role["name"],role=r["role"],target=r["target"],**meta))
        else:
            relation=r["policy"] if r["type"]=="delegation" else r["name"]
            edges.append(dict(source=r["source"],relation=relation,target=r["target"],**meta))
    if review:
        decisions={(r["source"],r["target"]):r for r in records.values() if r["type"]=="identity" and live(r,day)}
        def identity_basis(a,b):
            return [nodes[a]["revision"],nodes[b]["revision"],
                    max(nodes[a].get("evidence_revision",0),nodes[b].get("evidence_revision",0))]
        reviewed_pairs={pair for pair,r in decisions.items() if all(k in nodes for k in pair)
                        and r["basis"]==identity_basis(*pair)}
        candidates,more=pairs(nodes,reviewed_pairs)
        graph.update(candidates=[],more=more)
        for (a,b),hints in candidates:
            basis=identity_basis(a,b)
            prior=decisions.get((a,b))
            if not prior or prior["basis"]!=basis:
                graph["candidates"].append(dict(source=a,target=b,basis=basis,hints=sorted(hints),prior=prior))
    return graph


def register_graph(app,identity,connect):
    @app.get("/graph.js")
    def script(user=Depends(identity)):
        return FileResponse("graph.js",media_type="text/javascript")

    @app.get("/detail.js")
    def details(user=Depends(identity)):
        return FileResponse("detail.js",media_type="text/javascript")

    @app.get("/map.js")
    def service_map(user=Depends(identity)):
        return FileResponse("map.js",media_type="text/javascript")

    @app.get("/layers.js")
    def layers_page(user=Depends(identity)):
        return FileResponse("layers.js",media_type="text/javascript")

    @app.get("/takeaway.js")
    def takeaway_page(user=Depends(identity)):
        return FileResponse("takeaway.js",media_type="text/javascript")

    @app.get("/bar.js")
    def list_bar(user=Depends(identity)):
        return FileResponse("bar.js",media_type="text/javascript")

    @app.get("/walk.js")
    def line(user=Depends(identity)):
        return FileResponse("walk.js",media_type="text/javascript")

    @app.get("/knowledge/graph")
    @app.get("/graph")
    def graph(user=Depends(identity)):
        with connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            agent_access(db,user)
            return project(db,user.tenant)

    @app.get("/graph/manage")
    def manage(user=Depends(identity)):
        with connect() as db:
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            result=project(db,user.tenant,review=manager(user))
            result.update(manager=manager(user),kinds=KINDS,links=LINKS)
            if manager(user):
                result["records"]=latest(db,user.tenant)
                result["bindings"]=list(agents())
                result["history"]=db.execute("""SELECT id,revision,body,actor,recorded_at
                    FROM graph_revision WHERE tenant=%s ORDER BY recorded_at DESC LIMIT 200""",(user.tenant,)).fetchall()
                result["drafts"]=db.execute("""SELECT article,title,revision,author,note,recorded_at,delegation,delegation_revision
                    FROM knowledge_revision WHERE tenant=%s AND delegation IS NOT NULL
                    ORDER BY recorded_at DESC LIMIT 100""",(user.tenant,)).fetchall()
            return result

    @app.post("/graph/records")
    def submit(request:Record,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            return save(db,user,request)


def written(db, tenant):
    """What people wrote down, by service. The connections of a group from before there was a place for it count until somebody does."""
    found, day = {}, today(db)
    for r in latest(db,tenant).values():
        if r["type"] == "relationship" and r["name"] == "may use" and r["source"].startswith("directory:") and live(r,day):
            row = found.setdefault(r["target"].removeprefix("item:"),dict(id=0,everyone=False,parties=[],actor=r["actor"],recorded_at=r["verified"]))
            row["parties"].append(r["source"].removeprefix("directory:"))
    for r in db.execute("SELECT DISTINCT ON (item) id,item,everyone,parties,actor,recorded_at FROM may_use WHERE tenant=%s ORDER BY item,id DESC",(tenant,)):
        found[r["item"]] = dict(r,parties=[str(p) for p in r["parties"]])
    return found
