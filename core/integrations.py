"""Trusted bundled adapters only. Credentials and tenant context stay server-side."""
import json
import os
import re
from typing import Literal

import httpx
from fastapi import Depends, HTTPException, Request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from apps.kit import ConnectError
from apps.saved import Told
from core.appstate import REGISTRY, current, having, stopped
from core.auth import auth_apps
from core.rights import manager
from core.usage import Meter
from core.reach import places, register_reach
from core.several import register_several
from core import HERE, extensions, vault

# The app that reads the files of a repository.
REPOSITORY, SOURCE = next(iter(having("repository.read").items()))
# The form of an app that is special, as a part of the App Store page. One without has the common form (connect in its manifest), or none.
FORMS = {f"/apps/{key}/page.js":file for key in REGISTRY if (file := HERE/"apps"/key/"page.js").is_file()}
SAMPLE = "Suggest one neutral question about looking after a fictional astronomy club telescope."


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    settings: dict[str, str] = Field(default_factory=dict)


def transition(app, state, action, settings):
    if action != "configure" and settings:
        raise HTTPException(422, "Unexpected settings")
    if action == "install" and not state["installed"]:
        return True, False, {}
    if not state["installed"]:
        raise HTTPException(409, "Install this app first")
    if action == "backup":
        return True, state["enabled"], state["settings"]
    if action == "remove":
        return False, False, {}
    if action == "configure":
        mappings = app.manifest.get("mappings")
        if mappings:
            if (set(settings) != {rule["source"] for rule in mappings} or
                    any(settings[r["source"]] not in r["targets"] for r in mappings)):
                raise HTTPException(422, "Choose a listed class for each source")
            return True, state["enabled"], settings
        fields = app.manifest["fields"]
        if (set(settings) != {f["name"] for f in fields} or
                any(len(settings[f["name"]]) > 160 or
                    not re.fullmatch(f["pattern"], settings[f["name"]]) for f in fields)):
            raise HTTPException(422, "Check the configuration format")
        return True, False, settings
    if action == "disable" and state["enabled"]:
        return True, False, state["settings"]
    if action == "enable" and not state["enabled"]:
        if not app.ready() or (app.manifest["fields"] and not state["settings"]):
            raise HTTPException(409, "Configure the app and its credentials first")
        return True, True, state["settings"]
    raise HTTPException(409, "Action unavailable for this installation")


def backups(db, tenant, key):
    return db.execute("""
        SELECT id, recorded_at, enabled FROM integration_event
        WHERE tenant=%s AND app_id=%s AND action='backup' ORDER BY id DESC
    """, (tenant, key)).fetchall()


class Restore(Command):
    backup_id: int = Field(gt=0)


# The ways to sign in are part of the server and have no manifest.
SIGN_IN = {"local":"M13.200 6.500a3.200 3.200 0 1 1-6.400 0 3.200 3.200 0 0 1 6.400 0zM3.500 17c.6-3.300 3.200-5 6.500-5s5.900 1.700 6.500 5",
           "basic":"M9.500 7.500a3.200 3.200 0 1 1-6.400 0 3.200 3.200 0 0 1 6.400 0zM8.700 9.700l8 7.800M13.200 14.200l2.100-2.100",
           "oidc":"M10 2.500L16.500 5v5c0 4-3 6.500-6.500 7.500C6.500 16.500 3.500 14 3.500 10V5zM7.300 10l2 2.100 3.600-4.200"}


def keys(registry):
    """Whether the keys are encrypted, and which apps have to be connected again. Names only."""
    from core.oidc_plugin import store_path
    broken = [app.manifest["name"] for app in registry.values()
              if hasattr(app,"key_path") and os.getenv("APP_STORE_ADMIN") and vault.closed(app.key_path())]
    return {"state": vault.status(), "again": broken+(["Sign-in"] if vault.closed(store_path()) else [])}


def connect_with_key(store, identity, connect, key, app):
    """The one way to connect an app that asks its own server first: the app checks what was sent, the core saves."""
    def check(db, user, revision):
        state = current(db,user.tenant,key)
        if not state["installed"] or state["revision"] != revision:
            raise HTTPException(409,f"Refresh the App Store and install {app.manifest['name']} first")
        return state

    def save(user, values):
        revision = values.get("revision") if values is not None else None
        try:
            # Without a form there is nothing to compare, and the app says what is wrong with it.
            if values is not None:
                with connect() as db:
                    check(db,user,revision)
            # Never hold a transaction open during outbound calls.
            message, enabled, keep = app.connect(values)
            with connect() as db:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,key))
                state = check(db,user,revision)
                db.execute("""INSERT INTO integration_event
                    (tenant,app_id,actor,action,installed,enabled,settings)
                    VALUES (%s,%s,%s,'connect',true,%s,%s)""",
                    (user.tenant,key,user.subject,enabled,Jsonb(state["settings"])))
                keep()
        except ConnectError as exc:
            raise HTTPException(exc.status,str(exc)) from None
        return {"message":message}

    @store.post(f"/apps/{key}/connect",name=f"connect_{key}")
    async def add(request:Request,user=Depends(identity)):
        # Read by hand, so that no validation message ever repeats a submitted key.
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        raw=bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw)>32000:
                raise HTTPException(413,"Connection form too large.")
        try:
            values=json.loads(raw)
        except (ValueError,RecursionError):
            values=None
        return await run_in_threadpool(save,user,values if isinstance(values,dict) else None)


def register(store, identity, connect):
    register_several(store,identity,connect)
    # Before the general actions of an app, because the first route that fits answers.
    register_reach(store,identity)
    for address,file in FORMS.items():
        extensions.send(store,identity,address,file)
    for key,app in REGISTRY.items():
        if hasattr(app,"connect"):
            connect_with_key(store,identity,connect,key,app)

    @store.get("/apps")
    def catalog(user=Depends(identity)):
        admin = manager(user)
        with connect() as db:
            apps = []
            for key, app in REGISTRY.items():
                state = current(db, user.tenant, key)
                if admin:
                    # What an app says of itself stands instead of the list of its connections.
                    if hasattr(app,"card"):
                        if app.ready():
                            state.update(app.card())
                    elif hasattr(app,"connections") and app.ready():
                        state["connections"]=[dict(cluster=c["cluster"],endpoint=c["endpoint"],paused=c.get("paused",False)) for c in app.connections().values()]
                    state["reach"] = [dict(connection=name,endpoint=at) for name,at,_ in places(app)]
                    state["backups"] = backups(db, user.tenant, key)
                    from core.providers import APPS as SOURCES
                    if key in SOURCES:
                        from core.shared_graph import latest
                        found = stopped(db, user.tenant, key)
                        names = latest(db, user.tenant) if found else {}
                        state["stopped"] = [dict(connection=k, by=names.get(e["actor"][6:], {}).get("name", "An agent"), reason=e["reason"], at=e["recorded_at"])
                                            for k, e in found.items()]
                if not admin:
                    state.pop("settings")
                apps.append({**app.manifest, **state, "ready": admin and app.ready()})
        from core import first_provider
        here = first_provider.allowed() and os.getenv("AUTH_PLUGIN") == "local"
        for key, (name, description, _) in auth_apps().items():
            apps.append({
                "id": key, "name": name, "category": "Authentication",
                "description": description, "capabilities": ["auth.login"],
                "access": "It changes no account and no group there. It only learns who signed in." if key == "oidc" else "Verifies sign-in for the entire server.",
                "icon": SIGN_IN.get(key), "managed": True, "version": "bundled", "installed": True,
                "enabled": key == os.getenv("AUTH_PLUGIN", "basic"),
                "setup": "Enter the values of your provider and test the sign-in. Then you can switch to it. Until then nothing changes." if here and key == "oidc" else
                         "Server managed · Change AUTH_PLUGIN at startup. See SSO.md.",
            })
        return {"apps": apps, "manager": admin, "sample": SAMPLE} | ({"keys": keys(REGISTRY)} if admin else {})

    @store.post("/apps/keys/{action}")
    def main_key(action: Literal["change","start"], user=Depends(identity)):
        """A new main key for everything in the private folder. Nobody ever sees one."""
        if not manager(user):
            raise HTTPException(403, "App Store administrator required")
        with connect() as db:
            db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,'keys',%s,%s,true,true,'{}')""",(user.tenant,user.subject,action))
            try:
                vault.change() if action == "change" else vault.start_over()
            except vault.Locked as why:
                raise HTTPException(409,str(why)) from None
        return {"message": "Everything is encrypted with a new main key." if action == "change" else
                "There is a new main key. Connect the apps again."}

    @store.get("/apps/icons")
    def icons(user=Depends(identity)):
        """By app, for every place that names one."""
        return {key:app.manifest["icon"] for key,app in REGISTRY.items() if app.manifest.get("icon")} | SIGN_IN

    @store.get("/apps/{key}/use")
    def use(key: str, user=Depends(identity)):
        """What the app has brought here so far. Only from what is stored, the app itself is not asked."""
        from core import findings, runs
        from core.inventory import snapshot
        from core.providers import APPS, connections
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        if key not in REGISTRY:
            raise HTTPException(404, "Unknown app")
        if key not in APPS or not REGISTRY[key].ready():
            return {"connections": [], "linked": 0}
        with connect() as db:
            state = snapshot(db, user.tenant)
            linked = {link["target"] for ref, link in state["link"].items()
                      if link["target"] and state["source"][ref].get("provider", "").casefold() == key}
            rows = []
            for name in connections(key):
                past = runs.history(db, user.tenant, key, name, 1)
                rows.append(dict(connection=name, last=past[0]["finished_at"] if past else None,
                                 outcome=past[0]["outcome"] if past else "",
                                 waiting=len(findings.waiting(db, user.tenant, state, key, name))))
        return {"connections": rows, "linked": len(linked)}

    @store.get(f"/apps/{REPOSITORY}/files")
    def repo_files(revision:int,path:str|None=None,commit:str|None=None,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        def check(db):
            state=current(db,user.tenant,REPOSITORY)
            if not state["installed"] or state["revision"]!=revision or not state["enabled"]:
                raise HTTPException(409,"Refresh the installation and enable repository access.")
        try:
            with connect() as db:
                check(db)
                cfg=SOURCE.config()
            result=SOURCE.inspect_repository(cfg,path,commit)
            with connect() as db:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,REPOSITORY))
                check(db)
            return result
        except Told as exc:
            raise HTTPException(502,str(exc)) from None
        except SOURCE.Changed:
            raise HTTPException(409,"Branch changed. List files again before reading.") from None
        except SOURCE.TooLarge:
            raise HTTPException(422,"Repository tree was truncated. Partial results omitted.") from None
        except httpx.HTTPStatusError as exc:
            raise HTTPException(502,f"Git host returned HTTP {exc.response.status_code}. Check repository, branch and read permissions.") from None
        except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError,AttributeError):
            raise HTTPException(422,"Check access, TLS and file selection. Encrypted, oversized and unsupported YAML files are skipped.") from None

    @store.post("/apps/{key}/restore")
    def restore(key: str, body: Restore, user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "App Store administrator required")
        if key not in REGISTRY or body.settings:
            raise HTTPException(422, "Invalid restore request")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",
                       (user.tenant, key))
            previous = current(db, user.tenant, key)
            if previous["revision"] != body.revision:
                raise HTTPException(409, "Installation changed. Refresh the store.")
            snapshot = db.execute("""
                SELECT settings FROM integration_event
                WHERE id=%s AND tenant=%s AND app_id=%s AND action='backup'
            """, (body.backup_id, user.tenant, key)).fetchone()
            if not snapshot:
                raise HTTPException(404, "Backup unavailable")
            settings = snapshot["settings"]
            # Checked against the form of the app. A checkmark alone has no form.
            if settings and (REGISTRY[key].manifest["fields"] or REGISTRY[key].manifest.get("mappings")):
                transition(REGISTRY[key], {"installed": True}, "configure", settings)
            db.execute("""
                INSERT INTO integration_event
                (tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,%s,%s,'restore',true,false,%s)
            """, (user.tenant, key, user.subject, Jsonb(settings)))
        return {"message": "Settings restored. Review and enable the app."}

    @store.post("/apps/{key}/{action}")
    def command(key: str, action: str, body: Command, user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "App Store administrator required")
        app = REGISTRY.get(key)
        if app is None:
            raise HTTPException(404, "Unknown app")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",
                       (user.tenant, key))
            state = current(db, user.tenant, key)
            if state["revision"] != body.revision:
                raise HTTPException(409, "Installation changed. Refresh the store.")
            if action not in ("test", "sample"):
                installed, enabled, config = transition(app, state, action, body.settings)
                db.execute("""
                    INSERT INTO integration_event
                    (tenant,app_id,actor,action,installed,enabled,settings)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                """, (user.tenant, key, user.subject, action, installed, enabled, Jsonb(config)))
                if hasattr(app,"key_path") and action == "remove":
                    vault.remove(app.key_path())
                return {"message": "App Store updated"}
            if body.settings or not state["installed"] or not app.ready():
                raise HTTPException(409, "Install and supply credentials first")
            if action == "sample" and (not state["enabled"] or
                                       "text.generate" not in app.manifest["capabilities"]):
                raise HTTPException(409, "Enable a text provider first")
        # Never hold a transaction open during outbound calls.
        meter = Meter(connect, user, "sample", key) if action == "sample" else None
        try:
            if action == "test":
                return {"message": app.test_connection(state["settings"])}
            answer = app.generate(state["settings"], SAMPLE, meter=meter)
            return {"message": answer, "cost": meter.note}
        except Told as exc:
            raise HTTPException(502,str(exc)) from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, RecursionError, AttributeError):
            message = "Provider request failed. Check credentials, model and limits."
            raise HTTPException(502, meter.explain(message) if meter else message) from None
