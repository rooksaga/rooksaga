"""Sessions of people who signed in through a provider. They survive a restart.

The browser holds a random key. The database holds its hash, so a copy of the
database cannot be used to sign in. A session never lasts longer than the plugin
allows, and it ends when the sign-in settings change.
"""
import hashlib
import json
import os
import secrets

from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.rights import Principal
from core.rights import manager

COOKIE = "__Host-rooksaga-session"


def key_of(request):
    """The key in the cookie of this browser. Without encryption a local account uses a cookie of another name."""
    from core.local_accounts import OPEN_COOKIE
    return request.cookies.get(COOKIE) or (request.cookies.get(OPEN_COOKIE) if os.getenv("AUTH_PLUGIN") == "local" else None)


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def fingerprint(cfg):
    """Everything that decides who may sign in and with which role."""
    return digest(json.dumps([cfg.issuer, cfg.client_id, cfg.origin, cfg.tenant, sorted(cfg.names.items())]))


def create(connect, user, settings):
    key = secrets.token_urlsafe(32)
    with connect() as db:
        db.execute("DELETE FROM login_session WHERE expires_at <= now()")
        db.execute("""INSERT INTO login_session(key_hash,tenant,subject,display_name,role,settings,expires_at)
                      VALUES (%s,%s,%s,%s,%s,%s,to_timestamp(%s))""",
                   (digest(key), user.tenant, user.subject, user.display_name, user.role, settings, user.until))
    return key


def find(connect, key, settings, now):
    if not key or len(key) > 200:
        return None
    with connect() as db:
        row = db.execute("""SELECT tenant,subject,display_name,role,extract(epoch FROM expires_at)::float8 AS until
                            FROM login_session WHERE key_hash=%s AND settings=%s""",
                         (digest(key), settings)).fetchone()
    return Principal(**row) if row and row["until"] > now else None


def end(connect, key):
    if key:
        with connect() as db:
            db.execute("DELETE FROM login_session WHERE key_hash=%s", (digest(key),))


def of_person(db, user, key):
    """Own sessions, the latest first. The key itself never leaves this function."""
    here = digest(key) if key else ""
    return [dict(since=r["created_at"],until=r["expires_at"],you=r["key_hash"] == here) for r in db.execute("""
        SELECT key_hash,created_at,expires_at FROM login_session WHERE tenant=%s AND subject=%s AND expires_at>now()
        ORDER BY created_at DESC LIMIT 100""", (user.tenant, user.subject))]


def end_others(db, user, key):
    return db.execute("DELETE FROM login_session WHERE tenant=%s AND subject=%s AND key_hash<>%s",
                      (user.tenant, user.subject, digest(key) if key else "")).rowcount


class Ending(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=1, max_length=1000)


def register_sessions(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403, "Administrator required")
        return user

    def signed_in(user):
        with connect() as db:
            rows = db.execute("""SELECT subject,max(display_name) AS name,count(*) AS sessions,
                                        max(created_at) AS since,max(expires_at) AS until
                                 FROM login_session WHERE tenant=%s AND expires_at>now()
                                 GROUP BY subject ORDER BY name,subject LIMIT 500""", (user.tenant,)).fetchall()
        return [dict(row, you=row["subject"] == user.subject) for row in rows]

    @app.get("/auth/sessions")
    def show(user=Depends(administrator)):
        return signed_in(user)

    @app.post("/auth/sessions/end")
    def finish(data: Ending, user=Depends(administrator)):
        """End every session of one person in this organization. History keeps who did it."""
        with connect() as db:
            ended = db.execute("DELETE FROM login_session WHERE tenant=%s AND subject=%s",
                               (user.tenant, data.subject)).rowcount
            if ended:
                db.execute("""INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings)
                              VALUES (%s,'sessions',%s,'end',true,true,%s)""",
                           (user.tenant, user.subject, Jsonb({"subject": data.subject, "sessions": ended})))
        return {"ended": ended}
