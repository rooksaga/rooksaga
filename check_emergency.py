"""Emergency access of an invented observatory: only a command on the server opens it, once, for an hour, and everybody sees it."""
import io
import json
import os
import re
from contextlib import redirect_stdout
from unittest.mock import patch
from uuid import uuid4

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=t,token=login,role=r) for n,t,r in (("guide",tenant,"administrator"),("visitor",tenant,"reader"))}))
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import emergency
from api import app, connect
from core.auth import install_auth
from core.sessions import digest

ORIGIN = "https://dome.example.org"


def browser(of=app):
    return TestClient(of,base_url=ORIGIN,follow_redirects=False)


def server(what=""):
    said = io.StringIO()
    with redirect_stdout(said):
        emergency.command(what)
    return said.getvalue()


def code():
    return re.search(r"^    (\S+)$",server(),re.M).group(1)


def rows(sql, *values):
    with connect() as db:
        return db.execute(sql,values).fetchall()


me = lambda b, **more: b.get("/auth/me",**more)
guide = dict(auth=("guide",login))
one = browser()
assert me(one).status_code == 401
# Closed: the page explains and takes nothing.
shown = one.get("/emergency")
assert shown.status_code == 200 and "<form" not in shown.text and "emergency.sh" in shown.text
assert one.post("/emergency",content="code="+"x"*43).status_code == 403
assert "emergency" not in me(one,**guide).json()

first = code()
kept = rows("SELECT key_hash,to_jsonb(s)::text AS all FROM login_session s WHERE tenant=%s",tenant)
assert [k["key_hash"] for k in kept] == [digest(first)] and first not in kept[0]["all"]
second = code()
assert one.post("/emergency",content="code="+first).status_code == 403, "an earlier code still works"
assert "<form" in one.get("/emergency").text
assert one.post("/emergency",content="code=short").text == one.post("/emergency",content="code="+first).text
opened = one.post("/emergency",content="code="+second)
cookie = opened.headers["set-cookie"]
assert opened.status_code == 303 and all(w in cookie for w in ("Secure","HttpOnly","SameSite=lax","Max-Age=3600")) and second not in cookie
assert browser().post("/emergency",content="code="+second).status_code == 403, "a code worked twice"
now = me(one).json()
assert now["role"] == "administrator" and now["emergency"]["until"] and now["person"] is None
assert one.get("/settings/backup").status_code == 200
assert not rows("SELECT 1 FROM account_link WHERE tenant=%s AND account='emergency'",tenant), "it became a person"
# It asks no other session, and the code is no session.
assert me(browser(),cookies={emergency.COOKIE:second}).status_code == 401
assert me(browser(),cookies={"__Host-rooksaga-session":one.cookies.get(emergency.COOKIE)}).status_code == 401
# Every administrator sees it, others do not.
assert me(browser(),**guide).json()["emergency"]["used"]
assert "emergency" not in me(browser(),auth=("visitor",login)).json()
assert [r["w"] for r in rows("SELECT settings->>'what' AS w FROM integration_event WHERE tenant=%s AND app_id='emergency' ORDER BY id",tenant)] == ["opened","opened","used"]
# The end by the button, by the command, and by the clock.
assert one.post("/emergency/end").status_code == 303 and me(one).status_code == 401
for way in ("command","clock"):
    two = browser(); two.post("/emergency",content="code="+code()); assert me(two).status_code == 200
    if way == "command":
        assert "closed" in server("end") and "was not open" in server("end")
        assert me(two).status_code == 401
    else:
        with patch.object(emergency.time,"time",lambda real=emergency.time.time: real()+3601):
            assert me(two).status_code == 401
        server("end")

# After a restore without passwords: it starts, says why, lets nobody in, and the code works.
for mode, gone in (("basic",dict(ACCOUNTS="")),("oidc",dict(OIDC_CLIENT_SECRET="",OIDC_ISSUER="https://login.example.org/",OIDC_ORIGIN=ORIGIN,OIDC_CLIENT_ID="dome",OIDC_ADMIN_GROUP="board"))):
    with patch.dict(os.environ,gone,AUTH_PLUGIN=mode):
        bare = FastAPI(); install_auth(bare,connect)
        three = browser(bare)
        said = me(three)
        assert said.status_code == 503 and "emergency.sh" in said.text
        assert me(three,**guide).status_code == 503, "an account from before still works"
        assert three.get("/auth/login").status_code == 503
        three.post("/emergency",content="code="+code())
        assert me(three).json()["role"] == "administrator"
        server("end")
# A sign-in that is there but wrong still stops the start, so an update can go back.
with patch.dict(os.environ,dict(OIDC_CLIENT_SECRET="made-up",OIDC_ISSUER="",OIDC_ORIGIN=ORIGIN),AUTH_PLUGIN="oidc"):
    try:
        install_auth(FastAPI(),connect); raise SystemExit("a wrong sign-in was not refused")
    except RuntimeError:
        pass
print("Emergency access is right")
