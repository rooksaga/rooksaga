"""Strangers look around in an invented harbour club: only after the line in .env, only to read, and without a trace."""
import io
import os
from contextlib import redirect_stdout
from unittest.mock import patch
from uuid import uuid4

tenant = uuid4().hex
os.environ.update(AUTH_PLUGIN="local",APP_STORE_ADMIN="local:owner",APP_STORE_TENANT=tenant)
for name in ("ACCOUNTS","LOOK_AROUND"):
    os.environ.pop(name,None)
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

with redirect_stdout(io.StringIO()):
    from api import app, connect
import rescue
from local_accounts import LOGIN, LOOK, LOOKS, OWNER, checksum
from sessions import COOKIE

SITE, SECRET, H = "https://club.example.org", "seven quiet lighthouses", {"X-Rooksaga":"1"}
OPENED, SAYS = patch.dict(os.environ,LOOK_AROUND="yes"), "You are only looking around"


def browser(at=SITE):
    return TestClient(app,base_url=at,follow_redirects=False,headers={"origin":at})


def carrying(value):
    b = browser(); b.cookies.set(COOKIE,value); return b


def count():
    """The rows of this club in every table. Other tests may run beside this one."""
    with connect() as db:
        names = [r["t"] for r in db.execute("SELECT c.relname AS t FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='tenant' AND NOT a.attisdropped WHERE n.nspname='public' AND c.relkind='r' AND has_table_privilege(c.oid,'SELECT') ORDER BY 1")]
        assert len(names) > 30, names
        return {t:db.execute(f'SELECT count(*) AS n FROM "{t}" WHERE tenant=%s',(tenant,)).fetchone()["n"] for t in names}


# Before there is an account nobody looks around, whatever .env says.
with OPENED:
    assert browser().get(LOGIN).headers["location"] == "/setup" and browser().post(LOOK).status_code == 404
with connect() as db:
    db.execute("INSERT INTO local_account(tenant,account,name,password) VALUES (%s,%s,'Sky',%s)",(tenant,OWNER,checksum(SECRET)))
owner = browser(); assert owner.post(LOGIN,data=dict(name="Sky",password=SECRET)).status_code == 303 and owner.get("/auth/me").json()["person"]["state"] == "linked"

# Without the line, or with another word, there is no button, no address, and the cookie opens nothing.
for word in (None,"","no","true"):
    with patch.dict(os.environ,{} if word is None else dict(LOOK_AROUND=word)):
        assert "Look around" not in browser().get(LOGIN).text and "Password" in browser().get(LOGIN).text and browser().post(LOOK).status_code == 404, word
        assert carrying(LOOKS).get("/auth/me").status_code == carrying(LOOKS).get("/inventory").status_code == 401 and carrying(LOOKS).get("/").headers["location"] == LOGIN, word
assert "LOOK_AROUND" not in rescue.SETTINGS, "a backup must not open another installation"

with OPENED:
    page = browser().get(LOGIN); assert page.status_code == 200 and f'action="{LOOK}"' in page.text and "<input" not in page.text and "with=account" in page.text
    assert 'name="password"' in browser().get(LOGIN+"?with=account").text
    assert browser().post(LOOK,headers={"sec-fetch-site":"cross-site"}).status_code == 403 and browser().get(LOOK).status_code == 405
    before = count()
    one = browser(); r = one.post(LOOK); said = r.headers["set-cookie"]
    assert r.status_code == 303 and r.headers["location"] == "/" and all(x in said for x in ("HttpOnly","Secure","SameSite=lax")) and "Max-Age" not in said
    plain = browser("http://192.0.2.7:8080"); assert "Secure" not in plain.post(LOOK).headers["set-cookie"] and plain.get("/auth/me").json()["visitor"]
    me = one.get("/auth/me").json(); assert me == dict(mode="local",name="Visitor",subject="visitor",role="reader",until=None,person=None,visitor=True), me
    assert "visitor" not in owner.get("/auth/me").json() and one.get("/").status_code == 200 and "dashboard" not in one.get(LOGIN).text

    # Every address: what changes something refuses, what reads answers, and nothing is written.
    example = dict(item="none",question=uuid4(),record=uuid4(),proposal=uuid4(),feedback=uuid4(),article=uuid4(),image=uuid4(),target=1,token=1,ref="none",kind="item",key="openrouter",action="test",provider="proxmox",name="newsreader-italic.woff2",what="tasks")
    # The first ones need no sign-in. The password is asked below, because an empty request is refused for what it lacks.
    open_ = {LOGIN,LOOK,"/auth/logout","/me/password","/setup","/setup/new","/setup/backup","/setup/backup/open","/setup/backup/state","/setup/person","/emergency","/emergency/end","/report","/assistants/authorize","/assistants/register","/assistants/token"}
    asked = read = 0
    for route in app.routes:
        if not isinstance(route,APIRoute) or route.path in open_: continue
        path = route.path.format(**{k:example.get(k,"none") for k in route.param_convertors})
        for method in route.methods-{"HEAD"}:
            r = one.request(method,path,headers=H,json=None if method == "GET" else {})
            if method == "GET":
                assert r.status_code < 500 and r.status_code != 401, (path,r.status_code,r.text[:200]); read += r.status_code == 200
            else:
                assert r.status_code == 403 and SAYS in r.json()["detail"], (method,path,r.status_code,r.text[:200]); asked += 1
    assert asked > 80 and read > 60, (asked,read)
    # The password too, the right one included. It would tell a stranger whether a guess is right.
    for guess in (SECRET,"a wrong guess 12"):
        r = one.post("/me/password",headers=H,json=dict(now=guess,new="another password")); assert r.status_code == 403 and SAYS in r.json()["detail"]
    after = count(); assert after == before, {t:(before[t],n) for t,n in after.items() if before[t] != n}
    assert not {"visitor","Visitor"} & set(owner.get("/people/names").json().values()) and [s["subject"] for s in owner.get("/auth/sessions").json()] == [OWNER]
    print("PASS a visitor reads",read,"addresses, is refused at",asked,"and leaves no row")

    # The name of a visitor is no account, and the account still opens in the same browser.
    assert browser().post(LOGIN,data=dict(name="Visitor",password=SECRET)).status_code == browser().post(LOGIN,data=dict(name="visitor",password=LOOKS)).status_code == 403
    assert one.post(LOGIN,data=dict(name="Sky",password=SECRET)).status_code == 303 and one.get("/auth/me").json()["role"] == "administrator"
    two = browser(); two.post(LOOK); assert two.get("/inventory").status_code == 200 and two.post("/auth/logout",headers=H).json()["local"] and two.get("/inventory").status_code == 401
    two.post(LOOK)
# Without the line everybody who came in this way is out again. The account is not.
assert two.get("/inventory").status_code == 401 and one.get("/inventory").status_code == 200
print("PASS only the line in .env opens it, and nothing else")
