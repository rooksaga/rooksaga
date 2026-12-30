"""Trusted bundled adapters only. Credentials and tenant context stay server-side."""
import os
import re
from typing import Literal

import httpx
from fastapi import Depends, HTTPException, Request
from apps import node64, openrouter, ansible
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from apps import official_registry
from auth import auth_apps, role
from usage import Meter
from reach import places, register_reach
from several import register_several
import vault

REGISTRY = official_registry()
SAMPLE = "Suggest one neutral question about looking after a fictional astronomy club telescope."


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    settings: dict[str, str] = Field(default_factory=dict)


def full(user):
    """An administrator, and nobody else."""
    # App credentials belong to one organization, so the role alone is not enough.
    return user.tenant == os.getenv("APP_STORE_TENANT") and role(user) == "administrator"


def manager(user):
    """Who keeps the records: an administrator, or an editor at one of the addresses in editing.py."""
    return full(user) or user.edits and user.tenant == os.getenv("APP_STORE_TENANT")


def current(db, tenant, key):
    return db.execute("""
        SELECT id AS revision, installed, enabled, settings
        FROM integration_event WHERE tenant=%s AND app_id=%s ORDER BY id DESC LIMIT 1
    """, (tenant, key)).fetchone() or {
        "revision": 0, "installed": False, "enabled": False, "settings": {}}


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
    from oidc_plugin import store_path
    broken = [app.manifest["name"] for app in registry.values()
              if hasattr(app,"key_path") and os.getenv("APP_STORE_ADMIN") and vault.closed(app.key_path())]
    return {"state": vault.status(), "again": broken+(["Sign-in"] if vault.closed(store_path()) else [])}


def register(store, identity, connect):
    register_several(store,identity,connect)
    # Before the general actions of an app, because the first route that fits answers.
    register_reach(store,identity)

    @store.get("/apps")
    def catalog(user=Depends(identity)):
        admin = manager(user)
        with connect() as db:
            apps = []
            for key, app in REGISTRY.items():
                state = current(db, user.tenant, key)
                if admin:
                    if key == "node64" and app.ready():
                        state["endpoint"] = app.origin() + "/mcp"
                        state["has_key"] = vault.text(app.key_path()) is not None
                    if hasattr(app,"connections") and key != "loki" and app.ready():
                        state["connections"]=[dict(cluster=c["cluster"],endpoint=c["endpoint"],paused=c.get("paused",False)) for c in app.connections().values()]
                    if key == "loki" and app.ready():
                        state["endpoint"] = app.config()["endpoint"]
                    if key=="ansible" and app.ready():
                        cfg=app.config()
                        state.update({k:cfg[k] for k in ("provider","repository","branch","folder")})
                    state["reach"] = [dict(connection=name,endpoint=at) for name,at,_ in places(app)]
                    state["backups"] = backups(db, user.tenant, key)
                    from providers import APPS as SOURCES
                    if key in SOURCES:
                        import operate
                        from shared_graph import latest
                        found = operate.stops(db, user.tenant, key)
                        names = latest(db, user.tenant) if found else {}
                        state["stopped"] = [dict(connection=k, by=names.get(e["actor"][6:], {}).get("name", "An agent"), reason=e["reason"], at=e["recorded_at"])
                                            for k, e in found.items()]
                if not admin:
                    state.pop("settings")
                apps.append({**app.manifest, **state, "ready": admin and app.ready()})
        import first_provider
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
        import findings
        import runs
        from inventory import snapshot
        from providers import APPS, connections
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

    @store.post("/apps/openrouter/connect")
    async def connect_router(request: Request, user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(422, "Invalid request") from None
        token = body.get("token") if isinstance(body,dict) else None
        if not isinstance(token,str) or not re.fullmatch(r"[!-~]{8,1024}", token):
            raise HTTPException(422, "Enter an OpenRouter API key")
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(save_router,user,body.get("revision"),token)

    def save_router(user, revision, token):
        def check(db):
            state = current(db,user.tenant,"openrouter")
            if not state["installed"] or state["revision"] != revision:
                raise HTTPException(409, "Refresh and install OpenRouter first")
            return state
        with connect() as db:
            check(db)
        try:
            if not isinstance(openrouter.request("GET","key",token=token)["data"],dict):
                raise ValueError()
        except (ValueError, KeyError, TypeError, httpx.HTTPError):
            raise HTTPException(502,"OpenRouter key could not be verified. No changes saved.") from None
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('openrouter'))",(user.tenant,))
            state = check(db)
            db.execute("""INSERT INTO integration_event
                (tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,'openrouter',%s,'connect',true,false,%s)""",
                (user.tenant,user.subject,Jsonb(state["settings"])))
            openrouter.save_key(token)
        return {"message":"Key verified and saved. Review the model and enable when ready."}

    @store.post("/apps/ansible/connect")
    async def connect_repo(request:Request,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        import json
        from starlette.concurrency import run_in_threadpool
        raw=bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw)>32000:
                raise HTTPException(413,"Connection form too large.")
        try:
            values=json.loads(raw)
            settings=ansible.validate(values)
            revision=int(values["revision"])
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            raise HTTPException(422,"Check HTTPS repository URL, provider, branch, folder and token.") from None
        return await run_in_threadpool(repository,user,revision,settings)

    def repository(user,revision,settings=None,path=None,commit=None):
        def check(db):
            state=current(db,user.tenant,"ansible")
            if not state["installed"] or state["revision"]!=revision or (settings is None and not state["enabled"]):
                raise HTTPException(409,"Refresh the installation and enable repository access.")
            return state
        try:
            with connect() as db:
                check(db)
                cfg=settings or ansible.config()
            result=ansible.inspect_repository(cfg,path,commit)
            with connect() as db:
                db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('ansible'))",(user.tenant,))
                state=check(db)
                if settings:
                    db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                            VALUES (%s,'ansible',%s,'connect',true,true,%s)""",(user.tenant,user.subject,Jsonb(state["settings"])))
                    ansible.save_key(settings)
                    return {"message":"Connected read-only. Its hosts are now under Inventory, Discovery."}
            return result
        except ansible.GitLookupError as exc:
            raise HTTPException(502,str(exc)) from None
        except ansible.Changed:
            raise HTTPException(409,"Branch changed. List files again before reading.") from None
        except ansible.TooLarge:
            raise HTTPException(422,"Repository tree was truncated. Partial results omitted.") from None
        except httpx.HTTPStatusError as exc:
            raise HTTPException(502,f"Git host returned HTTP {exc.response.status_code}. Check repository, branch and read permissions.") from None
        except (httpx.HTTPError,OSError,ValueError,TypeError,KeyError,OverflowError,RecursionError,AttributeError):
            raise HTTPException(422,"Check access, TLS and file selection. Encrypted, oversized and unsupported YAML files are skipped.") from None

    @store.get("/apps/ansible/files")
    def repo_files(revision:int,path:str|None=None,commit:str|None=None,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return repository(user,revision,path=path,commit=commit)

    @store.post("/apps/node64/connect")
    async def connect_node(request: Request, user=Depends(identity)):
        # Parse separately so validation errors never echo a submitted key.
        if not manager(user):
            raise HTTPException(403, "App Store administrator required")
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(422, "Invalid connection request") from None
        if not isinstance(body, dict) or not node64.ready():
            raise HTTPException(422, "Configure the approved Node64 address first")
        endpoint = body.get("endpoint")
        token = body.get("token")
        if (not isinstance(endpoint, str) or
                endpoint.rstrip("/") not in (node64.origin() + "/mcp",
                                              node64.origin().replace("https:", "http:") + "/mcp")):
            raise HTTPException(422, "Use the approved Node64 address ending in /mcp")
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,1024}", token):
            raise HTTPException(422, "Enter a valid MCP key")
        from starlette.concurrency import run_in_threadpool
        return await run_in_threadpool(save_node, user, body.get("revision"), token)

    def save_node(user, revision, token):
        def check(db):
            state = current(db, user.tenant, "node64")
            if not state["installed"] or state["revision"] != revision:
                raise HTTPException(409, "Refresh the App Store and install Node64 first")
            return state
        with connect() as db:
            check(db)
        try:
            message = node64.verify_key(token)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise HTTPException(502, f"Node64 returned HTTP {code}. Check network access, MCP and Node permission. Key not saved.") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, RecursionError):
            raise HTTPException(502, "Cannot verify Node64 MCP. Check HTTPS and Node permission. Key not saved.") from None
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('node64'))", (user.tenant,))
            previous = check(db)
            db.execute("""
                INSERT INTO integration_event
                (tenant,app_id,actor,action,installed,enabled,settings)
                VALUES (%s,'node64',%s,'connect',true,true,%s)
            """, (user.tenant, user.subject, Jsonb(previous["settings"])))
            node64.save_key(token)
        return {"message": message}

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
        except ansible.GitLookupError as exc:
            raise HTTPException(502,str(exc)) from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError, OSError, OverflowError, RecursionError, AttributeError):
            message = "Provider request failed. Check credentials, model and limits."
            raise HTTPException(502, meter.explain(message) if meter else message) from None
