"""Sign-ins that were refused, so that somebody notices when a stranger tries.

Each kind is written down at the first try within ten minutes, and again at the 10th, the 100th and so on. So whoever
tries a million times cannot fill the database, and the number is still there. Never kept: what was entered, a key, or the name
of an account that does not exist, because people type passwords into the wrong field."""
import logging
import os
import threading
import time

from fastapi import Depends, HTTPException
from psycopg.types.json import Jsonb

from integrations import manager

log = logging.getLogger("uvicorn.error")
WAYS = {
    "account": "The password for a local account was wrong, or the account does not exist.",
    "provider": "The way through the sign-in service did not end well. Once in a while that is a sign-in page that stood open too long.",
    "group": "The sign-in worked, but this account is in no group that may open Rooksaga.",
    "assistant": "An assistant showed a key that is wrong, ended or was removed.",
    "setup": "The code of the setup page was wrong. The page is gone as soon as there is an account.",
    "emergency": "The code for emergency access was wrong, too old or used already.",
}
SPAN, MANY, SHOWN = 10*60, 10, 30
_lock, _tries = threading.Lock(), {}


def count(key, now):
    """How often this happened within these ten minutes."""
    part = int(now//SPAN)
    with _lock:
        for old in [k for k in _tries if k[0] != part]:
            del _tries[old]
        _tries[(part,*key)] = n = _tries.get((part,*key),0)+1
    return n


def told(n):
    """1, 10, 100, 1000 …"""
    return str(n).strip("0") == "1"


def note(connect, way, tenant=None, who=""):
    """Never in the way of the answer: whoever is refused gets the same one if this cannot be written down.
    `who` is only ever a name that the sign-in service confirmed, or an account that exists."""
    tenant = tenant or os.getenv("APP_STORE_TENANT")
    n = count((way,tenant,who),time.time())
    if not told(n):
        return
    log.warning("Sign-in refused (%s), %s within ten minutes",way,n)
    if not tenant or not connect:
        return
    try:
        with connect() as db:
            db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'refused','sign-in','refused',true,true,%s)",
                       (tenant,Jsonb(dict(way=way,who=who[:200],tries=n,part=int(time.time()//SPAN)))))
    except Exception as exc:
        log.error("A refused sign-in was not written down: %s",type(exc).__name__)


def many(db, tenant):
    """When it last happened often within ten minutes, in the last day. Administrators see it on every page."""
    return db.execute("""SELECT max(recorded_at) AS at FROM integration_event WHERE tenant=%s AND app_id='refused'
        AND (settings->>'tries')::int>=%s AND recorded_at>now()-interval '1 day'""",(tenant,MANY)).fetchone()["at"]


def register_refused(app, identity, connect):
    @app.get("/auth/refused")
    def show(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            rows = db.execute("""SELECT settings->>'way' AS way,settings->>'who' AS who,max((settings->>'tries')::int) AS tries,max(recorded_at) AS at
                FROM integration_event WHERE tenant=%s AND app_id='refused' AND recorded_at>now()-%s*interval '1 day'
                GROUP BY 1,2,settings->>'part' ORDER BY at DESC LIMIT 100""",(user.tenant,SHOWN)).fetchall()
        return dict(days=SHOWN,refused=[dict(r,says=WAYS.get(r["way"],"")) for r in rows])
