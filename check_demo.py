"""The demo of an invented harbour club has no sign-in: whoever comes reads, changes nothing and leaves no trace. What changes comes from the server."""
import io
import json
import os
import re
import tarfile
from contextlib import redirect_stdout
from unittest.mock import patch
from uuid import uuid4

tenant = uuid4().hex
os.environ.update(AUTH_PLUGIN="demo",APP_STORE_TENANT=tenant,APP_STORE_ADMIN="local:owner")
os.environ.pop("ACCOUNTS",None)
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from core.rights import Principal

said = io.StringIO()
with redirect_stdout(said):
    from api import app, connect, identity
from core import clock, emergency, rescue
from core.auth import install_auth

SITE, H, SAYS = "https://club.example.org", {"X-Rooksaga":"1"}, "This is a demo."


def browser():
    return TestClient(app,base_url=SITE,follow_redirects=False,headers={"origin":SITE})


def count():
    """The rows of this club in every table. Other tests may run beside this one."""
    with connect() as db:
        names = [r["t"] for r in db.execute("SELECT c.relname AS t FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='tenant' AND NOT a.attisdropped WHERE n.nspname='public' AND c.relkind='r' AND has_table_privilege(c.oid,'SELECT') ORDER BY 1")]
        assert len(names) > 30, names
        return {t:db.execute(f'SELECT count(*) AS n FROM "{t}" WHERE tenant=%s',(tenant,)).fetchone()["n"] for t in names}


# A program on the server fills it, through the same functions as a person.
app.dependency_overrides[identity] = lambda: Principal(tenant,"owner","Sky",role="administrator")
server = browser()
boat = server.post("/inventory",headers=H,json=dict(revision=server.get("/inventory").json()["revision"],kind="item",name="Harbour lights",category="Business service",reason="Boats find the way")).json()["ref"]
app.dependency_overrides.clear()

# No code in the log, no page for a sign-in, no account. The first address opens Rooksaga.
one = browser(); assert "This is a demo" in said.getvalue() and "code" not in said.getvalue() and one.get("/").status_code == 200 and one.get("/auth/login").headers["location"] == "/"
assert not {r.path for r in app.routes} & {"/auth/logout","/me/password"} and one.get("/setup").status_code == 404
before = count()
me = one.get("/auth/me").json(); assert me == dict(mode="demo",name="Visitor",subject="visitor",role="reader",until=None,person=None,visitor=True), me
assert "Harbour lights" in one.get("/inventory").text and not one.get("/apps").json()["manager"]

# Every address: what changes something refuses, what reads answers, and nothing is written.
example = dict(item=boat,question=uuid4(),record=uuid4(),proposal=uuid4(),feedback=uuid4(),article=uuid4(),image=uuid4(),target=1,token=1,ref="none",kind="item",key="openrouter",action="test",provider="proxmox",name="newsreader-italic.woff2",what="tasks")
# These ask for a code or a token that somebody on the server or a signed-in person gave, and no visitor has one.
own = {"/emergency","/emergency/end","/report","/assistants/authorize","/assistants/register","/assistants/token","/setup/backup/state"}
refused = read = 0
for route in app.routes:
    if not isinstance(route,APIRoute) or route.path in own: continue
    path = route.path.format(**{k:example.get(k,"none") for k in route.param_convertors})
    for method in route.methods-{"HEAD"}:
        r = one.request(method,path,headers=H,json=None if method == "GET" else {})
        if method == "GET":
            assert r.status_code < 500 and r.status_code != 401, (path,r.status_code,r.text[:200]); read += r.status_code == 200
        else:
            assert r.status_code == 403 and SAYS in r.json()["detail"], (method,path,r.status_code,r.text[:200]); refused += 1
assert refused > 80 and read > 60, (refused,read)
after = count(); assert after == before, {t:(before[t],n) for t,n in after.items() if before[t] != n}
print("PASS a visitor reads",read,"addresses, is refused at",refused,"and leaves no row")

# The command on the server is the only way to the pages of an administrator, in this one browser and for an hour.
told = io.StringIO()
with redirect_stdout(told): emergency.command("")
code = re.search(r"^    (\S+)$",told.getvalue(),re.M)[1]
assert one.post("/emergency",data=dict(code=code)).status_code == 303 and one.get("/auth/me").json()["role"] == "administrator" and one.get("/apps").json()["manager"]
two = browser(); assert two.get("/auth/me").json()["visitor"] and two.post("/inventory",headers=H,json={}).status_code == 403

# A backup does not carry it along: restored elsewhere nobody finds the records open.
def settings_of(**env):
    held = io.BytesIO()
    with patch.dict(os.environ,env), clock.plain() as db:
        rescue.pack(db,held,whole=False)
    held.seek(0)
    with tarfile.open(fileobj=held) as t:
        return json.load(t.extractfile("settings.json"))


assert "AUTH_PLUGIN" not in settings_of() and settings_of(AUTH_PLUGIN="local")["AUTH_PLUGIN"] == "local"

# The way back is the same line: the sign-in is there again, first with the code from the log, then with the account that was there before.
from core.local_accounts import OWNER, checksum
with patch.dict(os.environ,AUTH_PLUGIN="local"):
    back = FastAPI()
    with redirect_stdout(io.StringIO()): install_auth(back,connect)
    b = TestClient(back,base_url=SITE,follow_redirects=False,headers={"origin":SITE})
    assert b.get("/auth/me").status_code == 401 and b.get("/auth/login").headers["location"] == "/setup"
    with connect() as db:
        db.execute("INSERT INTO local_account(tenant,account,name,password) VALUES (%s,%s,'Sky',%s)",(tenant,OWNER,checksum("seven quiet lighthouses")))
    assert 'name="password"' in b.get("/auth/login").text and b.post("/auth/login",data=dict(name="Sky",password="seven quiet lighthouses")).status_code == 303
    assert b.get("/auth/me").json()["role"] == "administrator"

# It does not start if nobody said whose records these are, or if every visitor would be an administrator.
for name, value in dict(APP_STORE_TENANT="",APP_STORE_ADMIN="demo:visitor").items():
    with patch.dict(os.environ,{name:value}):
        try: install_auth(FastAPI(),connect)
        except RuntimeError as e: assert name in str(e)
        else: raise AssertionError("started with "+name+"="+value)
print("PASS only the server changes something, and a backup does not open anything")
