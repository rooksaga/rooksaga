"""The first page of an invented sailing club whose access provider is there from the start: who chooses, what a sign-in leaves behind,
and who somebody is after a restore."""
import json
import os
import re
from unittest.mock import patch
from uuid import uuid4

tenant = uuid4().hex
people = {"north#7":"administrator","harbour":"editor","jetty":"reader"}
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_TENANT=tenant,APP_STORE_ADMIN="basic:nobody",ROOKSAGA_SETTINGS="kept",
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=n*5+"x"*20,role=r) for n,r in people.items()}))
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from core import bring_back, clock, first_page
from api import app, connect
from core.rights import Principal

SAFE, H = "https://club.example.org", {"X-Rooksaga":"1"}


def signed(name):
    b = TestClient(app,base_url=SAFE,follow_redirects=False); b.auth = (name,name*5+"x"*20)
    return b


def rows(sql, *values):
    with connect() as db:
        return db.execute(sql,values).fetchall()


def counts():
    with clock.plain() as db:
        return {r[0]:db.execute(f'SELECT count(*) FROM "{r[0]}" WHERE tenant=%s',(tenant,)).fetchone()[0] for r in
                db.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='tenant' WHERE nspname='public' AND relkind='r' AND has_table_privilege(c.oid,'SELECT')").fetchall()}


admin, editor, reader = (signed(n) for n in people)
# The database of the checks is not empty, so this one says it is.
empty = patch.object(bring_back,"in_use",lambda db:bool(db.execute("SELECT 1 FROM inventory_revision WHERE tenant=%s",(tenant,)).fetchone()))
first_page.first.used = False
with empty:
    before = counts()
    page = admin.get("/").text; assert "Start fresh" in page and "Restore a backup" in page and "code" not in page.lower().split("</style>")[1]
    for other in (editor,reader):
        assert "not set up yet" in other.get("/").text and "Start fresh" not in other.get("/").text
        for way in ("/setup/new","/setup/backup","/setup.js"): assert other.get(way).status_code == 403, way
        assert other.post("/setup/new",data=dict(place="Harbour")).status_code == other.post("/setup/backup/open",json={},headers=H).status_code == other.post("/setup/backup",content=b"{}\n",headers=H).status_code == 403
    assert TestClient(app,base_url=SAFE).get("/setup/backup").status_code == 401 and admin.get("/setup/person").status_code == 404
    # Whoever signs in leaves nobody behind, so the installation stays empty.
    assert all(b.get("/auth/me").json()["person"] is None for b in (admin,editor,reader)) and counts() == before
    # What the sign-in of an access provider writes does not count as use either.
    from entitled import belongs
    from core.groups import decide, remember
    from core import sessions
    who = Principal(tenant,"https://login.example.org/o/club/#7","Sky Miller","administrator",9e9)
    with connect() as db:
        _, base, matching = decide(db,tenant,["board"],{"administrator":"board"}); remember(db,who,base,matching)
    belongs(connect,tenant,who.subject,["board"]); sessions.create(connect,who,"check")
    wrote = {t for t,n in counts().items() if n != before[t]}
    assert wrote and wrote <= bring_back.OWN, wrote-bring_back.OWN
    # No code is asked for. Without the helper the page says how to start it, and without encryption it asks for nothing.
    import tempfile
    from pathlib import Path
    with patch.object(bring_back,"FOLDER",Path(tempfile.mkdtemp())):
        assert "docker compose up -d" in admin.get("/setup/backup").text
        with patch.object(bring_back,"waits",lambda:True):
            page = admin.get("/setup/backup").text; assert "Recovery key" in page and 'name="code"' not in page
            plain = TestClient(app,base_url="http://192.0.2.7:8080"); plain.auth = admin.auth
            assert "<form" not in plain.get("/setup/backup").text and plain.post("/setup/backup/open",json={},headers=H).status_code == 422
        assert admin.post("/setup/backup/open",json={}).status_code == 403, "without the header of the page"
        ticket = admin.post("/setup/backup/open",json={},headers=H).json()["ticket"]
        # A restore ends every session. So the ticket is enough to ask how far it is, and nothing else is.
        asks = lambda t:TestClient(app,base_url=SAFE).post("/setup/backup/state",json=dict(ticket=t),headers=H)
        assert asks(ticket).json() == {"state":"open"} and asks("something").status_code == asks("").status_code == 403
    # Start fresh. After that all of it is gone.
    assert admin.post("/setup/new",data=dict(place="Harbour"),headers={"sec-fetch-site":"cross-site"}).status_code == 403
    assert admin.post("/setup/new",data=dict(place=" ")).status_code == 422
    r = admin.post("/setup/new",data=dict(place="Harbour")); assert r.status_code == 303 and r.headers["location"] == "/"
    assert "Harbour" in admin.get("/inventory").text and "Start fresh" not in admin.get("/").text and "not set up yet" not in reader.get("/").text
    assert {admin.get(w).status_code for w in ("/setup","/setup/new","/setup/backup","/setup.js","/setup/person")} == {404} and admin.post("/setup/backup/open",json={},headers=H).status_code == 404

# After a restore with a sign-in of its own: the people are there, the accounts are new.
with connect() as db:
    from core.articles import Entry, edit_entry
    from core.people import write
    ids = {n:str(edit_entry(db,Principal(tenant,"guide","guide"),Entry(kind="user",name=n))["id"]) for n in ("Sky Miller","North Star","Rain <b>")}
    write(db,tenant,"south#7","sky","linked",ids["Sky Miller"],"guide")
assert admin.get("/").status_code == 200, "without a restore nobody is asked"
with connect() as db:
    db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'setup','restore','change',true,true,%s)",(tenant,Jsonb(dict(what=bring_back.OWN_SIGN_IN))))
assert admin.get("/").headers["location"] == "/setup/person" and "location" not in editor.get("/").headers and editor.get("/setup/person").status_code == 404
import known_accounts
with patch("core.people.KNOWN_BY",[lambda db,t,account:ids["Sky Miller"]]):
    assert "location" not in admin.get("/").headers and admin.get("/setup/person").status_code == 404, "whoever the provider knows is not asked"
page = admin.get("/setup/person").text
assert re.search(r"selected>Sky Miller<",page), "the same number at the provider is the best hint"
assert "Rain &lt;b&gt;" in page and "<b>" not in page and "Nobody in this list" in page
assert admin.post("/setup/person",data=dict(person="something")).status_code == 422 and editor.post("/setup/person",data=dict(person=ids["Sky Miller"])).status_code == 404
assert admin.post("/setup/person",data=dict(person=ids["Sky Miller"])).headers["location"] == "/"
me = admin.get("/auth/me").json()["person"]; assert me == dict(state="linked",id=ids["Sky Miller"],name="Sky Miller")
assert "location" not in admin.get("/").headers and admin.get("/setup/person").status_code == 404
print("PASS an administrator chooses how an installation begins, and says once who they are after a restore")
