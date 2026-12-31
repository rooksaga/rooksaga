"""Operator-reviewed portability. Vendor vocabulary lives only in file profiles."""
import csv
import io
import json
from pathlib import Path
import re
import zipfile

from fastapi import Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from model.validate import CATALOG, SCHEMA, validate, unique
from attributes import gate
from discovery import digest
from appstate import REGISTRY
from rights import manager
from reconcile import signals, index_inventory, candidates
import lessons
from inventory import CLASS_IDS, OUTSIDE, snapshot, write, resolve, require, change, Change, retired

BASE = Path(__file__).parent
VERSION = CATALOG["version"]
PROFILES = {k:json.loads((BASE/"adapters"/(k+".json")).read_text()) for k in ("generic","table")}
EXAMPLE = json.loads((BASE/"model/examples/astronomy.json").read_text())


def export(state, namespace):
    resolve(state)
    def cid(key):
        return CLASS_IDS.get(key, "x-"+key)
    data = dict(version=VERSION, namespace=namespace, classes=[], locations=[], items=[], relationships=[])
    for key, row in state["class"].items():
        if key not in CLASS_IDS:
            data["classes"].append({"id":cid(key),"name":row["name"],
                                    **({"parent":cid(row["parent"])} if row["parent"] else {})})
    for key, row in state["place"].items():
        if key == OUTSIDE and not any(i["place"] == key for i in state["item"].values()):
            continue
        out = {"id":key,"name":row["name"]}
        if row["parent"]:
            out["parent"] = row["parent"]
        if row["category"]:
            out["kind"] = row["category"]
        data["locations"].append(out)
    for key, row in state["item"].items():
        if retired(state,key):
            continue  # The file format has no lifecycle, so a retired item would come back as active.
        out = {"id":key,"name":row["name"],"class":cid(row["category"]),"purpose":row["reason"],
               "attributes":{},"evidence":[]}
        if row["place"] and not row["through"]:
            out["location"] = row["place"]
        for field, decision in row["resolved"].items():
            if decision["value"] is not None:
                out["attributes"][field] = decision["value"]
            for fact in decision["facts"]:
                source = state["source"].get(fact["ref"], {})
                label = fact["feed"]
                if source.get("provider") in (*PROFILES, "exchange"):
                    label += "/" + source["instance"]
                out["evidence"].append(dict(field=field,value=fact["value"],source=label,
                       sourceId=source.get("external",fact["ref"]),observed=fact["observed"].isoformat()))
        for ref,link in state["link"].items():
            if link["target"] == key:
                source = state["source"][ref]
                if source["provider"] == "exchange":
                    out["evidence"].extend(source["raw"].get("evidence",[]))
        data["items"].append(out)
    for edge in state["relation"].values():
        if edge["active"]:
            require(edge["name"] in CATALOG["relationships"], "Map custom relationships before export.")
            data["relationships"].append({"from":edge["subject"],"type":edge["name"],
                                          "to":edge["target"],"reason":edge["reason"]})
    validate(data)
    return data


def read_file(payload):
    mode = payload.get("profile")
    raw = payload.get("file")
    require(isinstance(raw,str) and 0<len(raw)<=2_000_000, "Select a file up to 2 MB.")
    raw = raw.lstrip("\ufeff").strip()
    if mode == "exchange":
        data = json.loads(raw,object_pairs_hook=unique)
        validate(data)
        return data
    require(mode in PROFILES)
    profile = PROFILES[mode]
    namespace = payload.get("namespace")
    require(isinstance(namespace,str) and 0<len(namespace.strip())<=100, "Enter a stable source namespace.")
    if raw.startswith(("[","{")):
        rows = json.loads(raw,object_pairs_hook=unique)
        if isinstance(rows,dict):
            rows = rows.get("result")
        require(isinstance(rows,list), "Use a JSON array or a result array.")
    else:
        reader = csv.DictReader(io.StringIO(raw),strict=True)
        headers = reader.fieldnames or []
        require(len(headers)==len(set(headers)) and profile["identity"] in headers,
                "Check the header and identifier column.")
        rows = list(reader)
    require(0<len(rows)<=2000, "Provide 1 to 2,000 records.")
    data = dict(namespace=namespace.strip(),items=[],relationships=[],locations=[],classes=[])
    seen = set()
    for i, row in enumerate(rows,1):
        require(isinstance(row,dict) and None not in row, f"Malformed record {i}")
        def cell(key, limit):
            val = row.get(key, "")
            if val is None:
                val = ""
            require(isinstance(val,(str,int)) and len(str(val))<=limit, f"Invalid field on record {i}")
            return str(val).strip()
        key, name = cell(profile["identity"],128), cell(profile["label"],255)
        require(key and name and key not in seen, f"Missing name or missing or duplicate identifier on record {i}")
        seen.add(key)
        cls = cell(profile["category"],128)
        target = profile["classes"].get(cls) if mode != "generic" else CLASS_IDS.get(cls,cls)
        fields = {v:cell(k,512) for k,v in profile["fields"].items() if cell(k,512)}
        data["items"].append({"id":key,"name":name,"class":target,"externalClass":cls,
                              "attributes":fields,"purpose":""})
    return data


def assess(state, payload):
    data = read_file(payload)
    require(len(data["items"])<=2000 and len(data["relationships"])<=5000, "Split this file into smaller batches.")
    profile, ns = payload["profile"], data["namespace"]
    feed = "Exchange" if profile=="exchange" else PROFILES[profile]["name"]
    resolve(state)
    def identity(key):
        return digest(["exchange",profile,ns,key])
    index, batch, left_out = index_inventory(state), {}, {}
    for obj in data["items"]:
        obj["attributes"], refused = gate(obj["attributes"],own=True)
        left_out[obj["id"]] = [why for _,why in refused]
        for value in signals(obj["name"],obj["attributes"]):
            batch[value]=batch.get(value,0)+1
    proposals = []
    for obj in data["items"]:
        ref = identity(obj["id"])
        target = state["link"].get(ref,{}).get("target")
        selected = CATALOG["classes"].get(obj["class"],{}).get("label")
        values = signals(obj["name"],obj["attributes"])
        matches = sorted(candidates(index,obj["name"],obj["attributes"]))
        proof = digest(obj)
        proposals.append(dict(ref=ref,provider=profile,instance=ns,source=profile,feed=feed,
            external=obj["id"],name=obj["name"],fields=obj["attributes"],raw=obj,category=selected,
            linked=target,left_out=left_out[obj["id"]],proof=proof,matches=matches,similar=any(batch[v]>1 for v in values),
            unchanged=bool(target and state["source"].get(ref,{}).get("proof")==proof)))
    edges = []
    for e in data["relationships"]:
        subject,target = [state["link"].get(identity(e[k]),{}).get("target") for k in ("from","to")]
        name = CATALOG["relationships"][e["type"]]["label"]
        ref = digest([subject,name.casefold(),target])
        exists = bool(state["relation"].get(ref,{}).get("active"))
        edges.append(dict(ref=digest(e),subject=subject,target=target,name=name,raw=e,exists=exists))
    return dict(rows=proposals,edges=edges,revision=state["revision"],locations=data["locations"],
                classes=data["classes"],namespace=ns)


def apply_review(db,user,state,plan,decision):
    require(decision.get("revision")==state["revision"], "Inventory changed. Preview again.")
    reason = decision.get("reason")
    require(isinstance(reason,str) and 0<len(reason.strip())<=1000, "Explain the decision.")
    ref = decision.get("ref")
    if decision.get("action")=="edge":
        edge = next((e for e in plan["edges"] if e["ref"]==ref),None)
        require(edge and not edge["exists"] and edge["subject"] and edge["target"],"Review both endpoints first.")
        return change(db,user,state,Change(kind="relation",revision=state["revision"],
                      subject=edge["subject"],target=edge["target"],name=edge["name"],reason=reason),None)
    row = next((p for p in plan["rows"] if p["ref"]==ref),None)
    require(row and row["proof"]==decision.get("proof") and not row["unchanged"], "Recheck this record.")
    action = decision.get("action")
    require(action in ("create","distinct","link"))
    category,place = decision.get("category"),decision.get("place","")
    require(isinstance(category,str) and category in state["class"],"Choose a reviewed class.")
    require(isinstance(place,str) and (not place or place in state["place"]))
    row.update(category=category,place=place)
    return change(db,user,state,Change(kind="link",ref=ref,action=action,target=decision.get("target",""),
                  revision=state["revision"],reason=reason),row)


KIT = ("README.md","SPECIFICATION.md","REFERENCES.md","GOVERNANCE.md","catalog.json",
       "exchange.schema.json","examples/astronomy.json","validate.py","test_conformance.py",
       "LICENSE-CC-BY-4.0.txt","LICENSE-APACHE-2.0.txt")


def register_exchange(app,identity,connect):
    @app.get("/knowledge/kit")
    def kit(user=Depends(identity)):
        output = io.BytesIO()
        with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
            for name in KIT:
                archive.write(BASE/"model"/name,name)
        return Response(output.getvalue(),media_type="application/zip",headers={
            "Content-Disposition":f'attachment; filename="service-knowledge-{VERSION}.zip"'})

    @app.get("/knowledge")
    def knowledge(user=Depends(identity)):
        with connect() as db:
            library, editor, state = lessons.shown(db,user), lessons.may_write(db,user), snapshot(db,user.tenant)
        return dict(lessons=[dict(l,editor=editor) for l in library],apps={k:REGISTRY[k].manifest["name"] for l in library for k in l.get("apps",())},about=[k for k,i in state["item"].items() if lessons.about(i) and not retired(state,k)],catalog=CATALOG,schema=SCHEMA,example=EXAMPLE,
                    manager=manager(user),profiles=PROFILES,
                    references=re.findall(r"^\| \[([^\]]+)\]\((https://[^)]+)\) \| (.+?) \|",
                                          (BASE/"model/REFERENCES.md").read_text(),re.M))

    def process(user, payload):
        try:
            require(isinstance(payload,dict))
            with connect() as db:
                if "decision" in payload:
                    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
                state = snapshot(db,user.tenant)
                if payload.get("profile")=="export":
                    ns=payload.get("namespace")
                    require(isinstance(ns,str) and ns.strip() and len(ns)<=128, "Enter an export namespace.")
                    return export(state,ns.strip())
                plan = assess(state,payload)
                if "decision" in payload:
                    require(isinstance(payload["decision"],dict))
                    return apply_review(db,user,state,plan,payload["decision"])
                return plan
        except (ValueError,TypeError,KeyError,csv.Error,RecursionError,OverflowError):
            raise HTTPException(422,"Check file structure, field types, references and draft version.") from None

    @app.post("/knowledge/exchange")
    async def exchange(request:Request,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        raw=bytearray()
        async for part in request.stream():
            raw.extend(part)
            require(len(raw)<=4_500_000,"File request too large.")
        try:
            payload=json.loads(raw,object_pairs_hook=unique)
        except (ValueError,RecursionError):
            raise HTTPException(422,"Invalid file request.") from None
        return await run_in_threadpool(process,user,payload)
