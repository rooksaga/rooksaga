"""An invented observatory. Somebody who only uses the picture gallery says in one sentence what is wrong, and finds help."""
import json
import os
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
people = {"chair":"administrator","Altair":"reader","Mira":"reader","Kim":"guest"}
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:chair",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=token,role=r) for n,r in people.items()} | {"elsewhere":dict(tenant="other-"+tenant,token=token,role="administrator")}))
from fastapi.testclient import TestClient
from api import app, connect

client = TestClient(app)


def call(name, method, path, body=None, code=200):
    r = client.request(method,path,auth=(name,token),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (name,path,r.status_code,r.text)
    return r.json()


def save(kind="item", **body):
    return call("chair","POST","/inventory",dict(body,kind=kind,reason=body.get("reason","Checked"),revision=call("chair","GET","/inventory")["revision"]))["ref"]


def need(text, by="Altair"):
    return client.get("/need",params=dict(text=text),auth=(by,token)).json()


def used(by="Altair"):
    d = call(by,"GET","/need/services"); return d["mine"], {r["name"]:r for r in d["rows"]}


gallery, choir, box = save(name="Picture gallery",category="Business service"), save(name="Sky calendar",category="Business service"), save(name="Attic box",category="Host")
friends = call("chair","POST","/directory",dict(kind="group",name="Gallery friends",purposes=["knowledge"],members=[]))["id"]
for title,status in (("Open the gallery","published"),("Gallery secrets","draft"),("Clean a lens","published")):
    call("chair","POST","/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Press the round button." if status == "published" else "The gallery is behind the clock.",steward=friends,links=[]))

# A whole sentence finds the article and the service. A draft, a lens and another organization stay out.
d = need("The gallery does not open today")
assert [h["name"] for h in d["helps"]] == ["Open the gallery"] and d["service"]["id"] == gallery and d["items"][0]["service"], d
assert need("Is the attic box switched on?")["items"][0]["name"] == "Attic box" and need("ask the gallery friends")["people"][0]["name"] == "Gallery friends"
assert need("attic")["items"][0]["name"] == "Attic box" and need("attic")["service"] is None, "a part of a name works as in the menu"
nothing = dict(helps=[],items=[],people=[],service=None)
assert need("comet") == nothing == need("The gallery does not open today","elsewhere") and need("is it the") == nothing
call("Kim","GET","/need?text=gallery",code=403); call("Kim","GET","/need/services",code=403)
call("Altair","GET","/need?text=%20",code=422); call("Altair","GET","/need?text="+"x"*201,code=422)

# Nobody wrote down who may use what: all services. Afterwards the own ones, and nothing says "works" on its own.
mine, rows = used(); assert not mine and set(rows) == {"Picture gallery","Sky calendar"} and not any(r["since"] or r["works"] or r["now"] for r in rows.values())
assert call("Altair","GET","/live/states")["states"].get(gallery,{}).get("state","unknown") == "unknown"
seen = call("chair","GET","/may-use/"+gallery)["own"]; call("chair","POST","/may-use/"+gallery,dict(everyone=True,groups=[],revision=seen["revision"]))
mine, rows = used(); assert mine and set(rows) == {"Picture gallery"}

# A report shows for everybody that something is wrong. Only who reported it, or helps, can open it.
told = call("Altair","POST","/incidents",dict(said="The gallery stays dark, and my secret album is gone",service=gallery))["id"]
assert used()[1]["Picture gallery"]["report"] == told and used("chair")[1]["Picture gallery"]["report"] == told
other = used("Mira")[1]["Picture gallery"]; assert other["since"] and other["report"] is None and "secret" not in json.dumps(other)
# What was typed is kept nowhere.
with connect() as db:
    for t in [r["n"] for r in db.execute("SELECT relname AS n FROM pg_class WHERE relkind='r' AND relnamespace='public'::regnamespace AND has_table_privilege(oid,'SELECT')")]:
        assert not db.execute(f'SELECT 1 FROM "{t}" x WHERE x::text ILIKE %s LIMIT 1',("%does not open today%",)).fetchone(), t
print("Need: a sentence finds articles, services and people, reports stay private, and nothing is claimed or stored.")
