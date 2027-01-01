"""The first start of an invented garden club: a code from the log, one account, and then the setup page is gone. Nothing of it exists with another sign-in."""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

tenant = uuid4().hex
os.environ.update(AUTH_PLUGIN="local",APP_STORE_ADMIN="local:owner",APP_STORE_TENANT=tenant)
os.environ.pop("ACCOUNTS",None)
from fastapi import FastAPI
from fastapi.testclient import TestClient

log = io.StringIO()
with redirect_stdout(log):
    from api import app, connect
from core import local_accounts
from core.auth import install_auth
from core.own_keys import make

HOME, SAFE = "http://192.0.2.7:8080", "https://club.example.org"
SECRET, OTHER = "seven quiet beehives", "the gate by the pond"


def browser(at=SAFE, of=app):
    return TestClient(of,base_url=at,follow_redirects=False,headers={"origin":at})


def rows(sql, *values):
    with connect() as db:
        return db.execute(sql,values).fetchall()


def form(b, path, **f):
    return b.post(path,data=f)


code = re.search(r"code: (\S{14})\n",log.getvalue())[1]
full = dict(code=code,place="Garden club",name="Sky <b>Miller</b>",password=SECRET,again=SECRET)
one = browser(HOME)
# Without an account every way leads to the setup. Nothing else answers.
assert one.get("/").headers["location"] == "/auth/login" and one.get("/auth/login").headers["location"] == "/setup"
assert one.get("/inventory").status_code == one.get("/auth/me").status_code == 401
ways = one.get("/setup").text; assert "Start fresh" in ways and "Restore a backup" in ways and 'href="/setup/new"' in ways and 'href="/setup/backup"' in ways and "<form" not in ways
page = one.get("/setup/new"); assert page.status_code == 200 and code not in page.text and "What do you call this place?" in page.text and "<script" not in page.text
assert "is not encrypted" in page.text and "is not encrypted" not in browser().get("/setup/new").text+browser("http://localhost:8080").get("/setup/new").text
# A backup: no form without encryption, and none if the helper is not there. check_install.sh restores one for real.
from core import bring_back
H = {"X-Rooksaga":"1"}
assert "<form" not in one.get("/setup/backup").text and "read your recovery key" in one.get("/setup/backup").text
with patch.object(bring_back,"FOLDER",Path(tempfile.mkdtemp())):
    assert "<form" not in browser().get("/setup/backup").text and "docker compose up -d" in browser().get("/setup/backup").text
    # Without the header of the page, by an open address, with a wrong ticket: nothing is kept.
    assert browser().post("/setup/backup/open",json=dict(code=code)).status_code == 403 and one.post("/setup/backup/open",json=dict(code=code),headers=H).status_code == 422
    b = browser(); ticket = b.post("/setup/backup/open",json=dict(code=code),headers=H).json()["ticket"]
    for body, status in ((json.dumps(dict(ticket="other",key="")).encode()+b"\nfile",403),(b"[]\nfile",422),(b"no line at all",422),(b"x"*6000,422)):
        assert b.post("/setup/backup",content=body,headers=H).status_code == status and not bring_back.file().exists(), body[:20]
    # The helper is gone. The person hears it, and the file does not stay.
    assert b.post("/setup/backup",content=json.dumps(dict(ticket=ticket,key="")).encode()+b"\nfile",headers=H).status_code == 200
    for _ in range(50):
        if (now := b.post("/setup/backup/state",json=dict(ticket=ticket),headers=H).json())["state"] != "works": break
        __import__("time").sleep(.1)
    assert now["state"] == "failed" and "restore.sh" in now["text"] and not bring_back.file().exists()
    assert b.post("/setup/backup/state",json=dict(ticket="other"),headers=H).status_code == 403
# What is wrong is said, and nothing is made. A password never comes back.
for change, status, says in ((dict(again="something else 1"),422,"not the same"),(dict(password="short",again="short"),422,"12 to 200"),(dict(name=" "),422,"your name"),(dict(code=""),403,"not right")):
    r = form(one,"/setup",**full|change); assert r.status_code == status and says in r.text and SECRET not in r.text and "<b>" not in r.text, (change,r.status_code)
assert one.post("/setup",data=full,headers={"sec-fetch-site":"cross-site"}).status_code == 403
for n in range(4): assert form(one,"/setup",**full|dict(code=f"AAAA-BBBB-CCC{n}")).status_code == 403
assert form(one,"/setup",**full).status_code == 429, "after five wrong codes the right one waits as well"
assert rows("SELECT settings->>'way' AS w FROM integration_event WHERE tenant=%s AND app_id='refused'",tenant)[0]["w"] == "setup" and not rows("SELECT 1 FROM local_account WHERE tenant=%s",tenant)
with patch("core.local_accounts.time.monotonic",return_value=local_accounts.time.monotonic()+61):
    # The code may be typed in small letters and without the lines.
    r = form(one,"/setup",**full|dict(code=code.replace("-"," ").lower()))
assert r.status_code == 303 and r.headers["location"] == "/" and "Secure" not in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"]
me = one.get("/auth/me").json(); assert me["role"] == "administrator" and me["name"] == full["name"] and me["person"]["state"] == "linked"
assert [p["name"] for k,p in one.get("/inventory").json()["places"].items() if k != "outside"] == ["Garden club"] if isinstance(one.get("/inventory").json().get("places"),dict) else "Garden club" in one.get("/inventory").text
assert one.get("/apps").json()["manager"] and next(a for a in one.get("/apps").json()["apps"] if a["id"] == "local")["enabled"]
# From now on there is no setup, also with the right code and after a new start, and the log of that start shows none.
again = FastAPI(); said = io.StringIO()
with redirect_stdout(said): install_auth(again,connect)
for at in (app,again):
    assert browser(of=at).get("/setup/new").status_code == browser(of=at).get("/setup/backup").status_code == browser(of=at).post("/setup/backup/open",json=dict(code=code),headers=H).status_code == 404
    assert browser(of=at).get("/setup").status_code == form(browser(of=at),"/setup",**full).status_code == 404 and browser(of=at).get("/auth/login").status_code == 200
assert not said.getvalue() and SECRET not in log.getvalue() and len(rows("SELECT 1 FROM local_account WHERE tenant=%s",tenant)) == 1
kept = rows("SELECT password FROM local_account WHERE tenant=%s",tenant)[0]["password"]; assert kept.startswith("scrypt$") and SECRET not in kept
# Signing in. A wrong name and a wrong password look the same.
two = browser(); wrong = [form(two,"/auth/login",name=n,password=p) for n,p in ((full["name"],OTHER),("Rain",SECRET))]
assert [r.status_code for r in wrong] == [403,403] and len({re.sub('value="[^"]*"',"",r.text) for r in wrong}) == 1
r = form(two,"/auth/login",name=full["name"].upper(),password=SECRET); assert r.status_code == 303 and "__Host-" in r.headers["set-cookie"] and "Secure" in r.headers["set-cookie"]
mine = two.get("/me").json(); assert mine["local"] and mine["provider"] is None and len(mine["sessions"]) == 2
# A new password ends every session.
H = {"X-Rooksaga":"1"}
assert two.post("/me/password",json=dict(now=SECRET,new=OTHER)).status_code == 403, "without the header of the application"
assert two.post("/me/password",json=dict(now=OTHER,new=OTHER),headers=H).status_code == 422 and two.post("/me/password",json=dict(now=SECRET,new="short"),headers=H).status_code == 422
assert two.post("/me/password",json=dict(now=SECRET,new=OTHER),headers=H).is_success and one.get("/auth/me").status_code == two.get("/auth/me").status_code == 401
assert form(two,"/auth/login",name=full["name"],password=SECRET).status_code == 403 and form(two,"/auth/login",name=full["name"],password=OTHER).status_code == 303
assert two.post("/auth/logout",headers=H).json() == {"signed_out":True,"provider":None,"local":True} and two.get("/auth/me").status_code == 401


# The command on the server sets a new password, and makes the first account without a browser.
def server(password, name="", **env):
    r = subprocess.run([sys.executable,"/app/local_accounts.py",*([name] if name else [])],input=password+"\n",capture_output=True,text=True,env=os.environ|env); assert password not in r.stdout+r.stderr
    return r.returncode, r.stdout+r.stderr
assert server("short")[0] == 1 and server(SECRET)[0] == 0 and form(browser(),"/auth/login",name=full["name"],password=SECRET).status_code == 303
fresh = dict(APP_STORE_TENANT=uuid4().hex); assert server(SECRET,**fresh)[0] == 1 and server(SECRET,"River",**fresh)[0] == 0 and rows("SELECT name FROM local_account WHERE tenant=%s",fresh["APP_STORE_TENANT"])[0]["name"] == "River"
assert server(SECRET,"River",AUTH_PLUGIN="basic")[0] == 1
# With another sign-in none of these addresses exists, whatever stands in the table.
with patch.dict(os.environ,dict(AUTH_PLUGIN="basic",ACCOUNTS=json.dumps({"guide":dict(tenant=tenant,token="x"*32,role="reader")}))):
    basic = FastAPI(); said = io.StringIO()
    with redirect_stdout(said): install_auth(basic,connect)
    assert not said.getvalue() and not {r.path for r in basic.routes} & {"/setup","/auth/login","/me/password","/auth/logout"}
# The passwords of the database are made once and never again.
with tempfile.TemporaryDirectory() as d:
    for f in ("db","app"): Path(d,f).mkdir()
    assert make(Path(d)) == ["db_password","app_password"]; read = lambda:[Path(d,*p).read_text() for p in (("db","db_password"),("app","app_password"))]
    first = read(); assert not make(Path(d)) and read() == first and first[0] != first[1] and all(re.fullmatch("[0-9a-f]{64}",x) for x in first)
print("PASS the setup page makes one account and is gone")
