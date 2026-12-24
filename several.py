"""Apps with more than one saved connection: add, replace, pause and forget them."""
import json
from typing import Literal

import httpx
from fastapi import Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from apps import homeassistant, proxmox, snmp, unifi
from apps.saved import Told

APPS = {app.manifest["id"]:app for app in (proxmox, unifi, snmp, homeassistant)}


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    cluster: str = Field(max_length=63)
    chosen: list[str] = Field(max_length=1000)


class Connection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    cluster: str = Field(max_length=63)
    action: Literal["pause","resume","disconnect"]


def strange(db, app, tenant, alias, rows):
    """An alias is part of every record's identity, so a different system must not take it over."""
    known = db.execute("""SELECT DISTINCT ON (ref) ref,body->>'name' AS name FROM inventory_revision
        WHERE tenant=%s AND kind='source' AND body->>'provider'=%s AND body->>'instance'=%s
        ORDER BY ref,revision DESC""",(tenant,app.LABEL,alias)).fetchall()
    found = {(row["ref"],row["name"]) for row in rows}
    return bool(known) and not any((row["ref"],row["name"]) in found for row in known)


def register_several(store, identity, connect):
    for app in APPS.values():
        routes(store,identity,connect,app)


def routes(store, identity, connect, app):
    from integrations import current, manager
    key = app.manifest["id"]

    @store.post(f"/apps/{key}/connect",name=f"connect_{key}")
    async def add(request:Request,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 32000:
                raise HTTPException(413,"Connection form too large.")
        try:
            values = json.loads(raw)
            settings, revision = app.validate(values), int(values["revision"])
            replace, same, seen = values.get("replace",False), values.get("same_cluster",False), values.get("fingerprint","")
            if type(replace) is not bool or type(same) is not bool or type(seen) is not str:
                raise ValueError()
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            raise HTTPException(422,app.WRONG) from None
        return await run_in_threadpool(save,user,revision,settings,replace,same,seen)

    def save(user, revision, settings, replace, same, seen):
        def check(db):
            state = current(db,user.tenant,key)
            if not state["installed"] or state["revision"] != revision:
                raise HTTPException(409,f"Refresh the {app.LABEL} installation.")
            problem = app.conflict(settings,replace)
            if problem:
                raise HTTPException(409,problem)
            return state
        try:
            with connect() as db:
                check(db)
            old = app.connections().get(settings["cluster"],{})
            if hasattr(app,"certificate"):
                if seen:
                    settings["ca"] = app.certificate(settings["endpoint"])
                    if app.fingerprint(settings["ca"]) != seen:
                        raise HTTPException(409,"The certificate is not the one you confirmed. Nothing was saved. Connect again and compare it.")
                elif old.get("endpoint") == settings["endpoint"]:
                    settings["ca"] = old["ca"]
            settings.update({k:old[k] for k in getattr(app,"KEEP",()) if k in old})
            rows, status = (app.look if hasattr(app,"look") else app.discover)(settings)
            with connect() as db:
                if not same and old.get("endpoint") != settings["endpoint"] and strange(db,app,user.tenant,settings["cluster"],rows):
                    raise HTTPException(409,"None of the reviewed records under this alias exist at this address. "
                                            f"Use a new alias for a different {app.THING}, or confirm that it is the same one.")
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,key))
                state = check(db)
                db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings,connection)
                            VALUES (%s,%s,%s,'connect',true,true,%s,%s)""",
                            (user.tenant,key,user.subject,Jsonb(state["settings"]),settings["cluster"]))
                app.save_key(settings)
        except Told as exc:
            raise HTTPException(502,str(exc)) from None
        except httpx.HTTPStatusError as exc:
            raise HTTPException(502,f"{app.LABEL} HTTP {exc.response.status_code}. Check token permissions and address.") from None
        except httpx.ConnectError as exc:
            if "CERTIFICATE_VERIFY_FAILED" not in str(exc):
                raise HTTPException(502,f"Cannot reach {app.LABEL}. Check DNS, port and network access.") from None
            if hasattr(app,"certificate") and not seen:
                try:
                    shown = app.fingerprint(app.certificate(settings["endpoint"]))
                except (OSError,ValueError):
                    raise HTTPException(502,f"Cannot read the certificate of this {app.THING}.") from None
                raise HTTPException(409,f"This {app.THING} uses its own certificate. SHA-256 fingerprint: {shown}") from None
            raise HTTPException(502,"TLS certificate verification failed. Check the hostname and add the trusted public CA certificate if privately issued.") from None
        except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError):
            raise HTTPException(502,"Could not verify access. Check network, TLS trust and visible resources.") from None
        return {"message":app.welcome(rows,status) if hasattr(app,"welcome") else f"{settings['cluster']} connected. {len(rows)} resources visible. Review in Inventory → Discovery."}

    @store.post(f"/apps/{key}/connection",name=f"change_{key}")
    def change(body:Connection,user=Depends(identity)):
        """Pause, resume or forget one connection. Items and reviewed evidence stay in the inventory."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,key))
            state = current(db,user.tenant,key)
            if not state["installed"] or state["revision"] != body.revision:
                raise HTTPException(409,f"Refresh the {app.LABEL} installation.")
            saved = app.connections()
            if body.cluster not in saved:
                raise HTTPException(404,"Unknown connection")
            last = body.action == "disconnect" and len(saved) == 1
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings,connection)
                        VALUES (%s,%s,%s,%s,true,%s,%s,%s)""",
                        (user.tenant,key,user.subject,body.action,state["enabled"] and not last,Jsonb(state["settings"]),body.cluster))
            if body.action == "disconnect":
                app.forget(body.cluster)
                return {"message":f"{body.cluster} removed. Its inventory stays. "+getattr(app,"REMOVED",f"Revoke the token in {app.LABEL}.")}
            app.pause(body.cluster,body.action == "pause")
        return {"message":f"{body.cluster} is {'paused' if body.action=='pause' else 'active again'}."}

    if not hasattr(app,"choices"):
        return

    def used(user, alias):
        """What the inventory uses already. It cannot be left out here, only in the inventory."""
        from inventory import snapshot
        with connect() as db:
            state = snapshot(db,user.tenant)
        return {row["external"] for ref,row in state["source"].items() if row.get("provider") == app.LABEL and row.get("instance") == alias and state["link"].get(ref,{}).get("target")}

    def settings_of(user, alias):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            state = current(db,user.tenant,key)
        if not state["enabled"] or alias not in app.connections():
            raise HTTPException(404,"Unknown connection")
        return app.config(alias), state

    @store.get(f"/apps/{key}/choices",name=f"choices_{key}")
    def choices(connection:str,user=Depends(identity)):
        """What can be chosen, read now and stored nowhere."""
        settings, _ = settings_of(user,connection)
        try:
            rows, left = app.choices(settings)
        except Told as exc:
            raise HTTPException(502,str(exc)) from None
        kept = used(user,connection)
        return {"rows":[dict(r,used=r["id"] in kept) for r in rows],"left_out":[dict(why=k,count=n) for k,n in sorted(left.items(),key=lambda x:-x[1])]}

    @store.post(f"/apps/{key}/choose",name=f"choose_{key}")
    def choose(body:Choice,user=Depends(identity)):
        settings, state = settings_of(user,body.cluster)
        if state["revision"] != body.revision:
            raise HTTPException(409,f"Refresh the {app.LABEL} installation.")
        try:
            settings = app.choose(settings,body.chosen,used(user,body.cluster))
        except Told as exc:
            raise HTTPException(502,str(exc)) from None
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,key))
            if current(db,user.tenant,key)["revision"] != body.revision or body.cluster not in app.connections():
                raise HTTPException(409,f"Refresh the {app.LABEL} installation.")
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings,connection)
                        VALUES (%s,%s,%s,'choose',true,%s,%s,%s)""",(user.tenant,key,user.subject,state["enabled"],Jsonb(state["settings"]),body.cluster))
            app.save_key(settings)
        count = len(settings["chosen"])
        return {"message":f"{count} device{'' if count == 1 else 's'} chosen. Next: open Discovery and confirm {'it' if count == 1 else 'them'}." if count else "Nothing is chosen."}
