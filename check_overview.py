"""Members of an invented astronomy club open the first page. Each sees what is theirs, and nothing twice."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
roles = {"chair":"administrator","Robin":"reviewer","Kim":"reviewer","Vega":"reviewer","Altair":"reader","helper":"agent"}
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in roles.items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts),GRAPH_AGENTS=json.dumps({"camera":"basic:helper"}))
from fastapi.testclient import TestClient
from api import app, connect

client = TestClient(app)
today, now = date.today(), datetime.now(timezone.utc)


def call(name, method, path, body=None, code=200):
    r = client.request(method,path,auth=(name,token),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (name,path,r.status_code,r.text)
    return r.json()


def post(path, body, code=200, by="chair"):
    return call(by,"POST",path,body,code)


def save(kind, **values):
    revision = call("chair","GET","/inventory")["revision"]
    return post("/inventory",dict(revision=revision,kind=kind,reason="Checked",**values)).get("ref")


def item(name, category):
    return save("item",name=name,category=category)


def link(a, name, b, **k):
    return save("relation",subject=a,name=name,target=b,**k)


def owner(person, ref, origin="declared", **k):
    return post("/graph/records",dict(type="relationship",name="accountable for",source="directory:"+person,target="item:"+ref,
                                      evidence="Agreed at the club evening",authority="Club",origin=origin,**k))


def article(title, steward="", status="published", links=(), **k):
    made = post("/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Steps for "+title,steward=steward,
                links=[dict(kind="item",ref=r) for r in links],**k))
    return made["article"]


def page(name, view="mine"):
    r = call(name,"GET","/overview?view="+view)
    assert not any(isinstance(b,dict) and b.get("failed") for b in r.values()), r
    return r


def names(block):
    return [x["name"] for x in block["rows"]]


# A new installation says so instead of showing zeros.
first = page("chair")
assert first["empty"] and first["manager"] and first["look_after"]["total"] == 0
assert not page("Altair")["manager"]
assert call("chair","GET","/tasks")["tasks"] == [], "an empty installation is asked something"
for n in ("Robin","Kim"):
    call(n,"GET","/auth/me")
people = {e["name"]:e["id"] for e in call("chair","GET","/knowledge/articles")["directory"].values() if e["revision"]}
team = post("/directory",dict(kind="group",name="Dome team",purposes=["knowledge"],members=[people["Kim"]]))["id"]

gallery, booking = item("Photo gallery","Technical service"), item("Telescope booking","Technical service")
host, spare = item("Star host","Host"), item("Spare camera","Host")
link(gallery,"depends on",host)
owner(people["Robin"],gallery); owner(team,booking)
guide = article("Gallery guide",steward=people["Robin"],links=[gallery])
draft = article("Booking draft",steward=team,links=[booking],status="draft")

# Two members see different pages, each with their own services, also through a group.
robin, kim = page("Robin"), page("Kim")
assert names(robin["look_after"]) == ["Photo gallery","Gallery guide"] and robin["look_after"]["rows"][0]["through"] is None
assert names(kim["look_after"]) == ["Telescope booking"] and kim["look_after"]["rows"][0]["through"] == "Dome team"
assert robin["attention"]["total"] == 0
assert [(x["what"],x["name"]) for x in kim["attention"]["rows"]] == [("article","Telescope booking")]
# What needs a role is not there, and nothing hints at it: sources, and drafts of others.
assert robin["sources"] is None and robin["for_you"]["others"] == 0
for who in ("Robin","Altair"):
    assert "Booking draft" not in json.dumps(page(who,"everything")["look_after"]) + json.dumps(page(who,"everything")["changes"])
assert "Booking draft" in json.dumps(page("chair","everything")["changes"])
call("helper","GET","/overview",code=403)
call("chair","GET","/overview?view=all",code=422)
assert page("elsewhere")["empty"]

# The other views.
everything, services = page("chair","everything"), page("Robin","services")
assert set(names(everything["look_after"])) == {"Photo gallery","Telescope booking","Star host","Spare camera"}
assert names(services["look_after"]) == ["Photo gallery","Telescope booking"]
assert [(r["who"],r["article"]) for r in services["look_after"]["rows"]] == [(["Robin"],True),(["Dome team"],False)]
# A service without anybody is a gap. A resting or planned one is not, and neither is a machine.
lonely = item("Weather page","Technical service")
gap = lambda view="everything":[(x["what"],x["name"]) for x in page("chair",view)["attention"]["rows"]]
assert gap() == [("nobody","Weather page"),("article","Telescope booking"),("article","Weather page")]

# A task is not listed again as a gap. The most urgent items come first.
with connect() as db:
    db.execute("""INSERT INTO knowledge_revision(tenant,article,revision,title,markdown,status,links,images,review_on,note,author,steward)
        SELECT tenant,article,revision+1,title,markdown,status,links,images,CURRENT_DATE-3,'',author,steward FROM knowledge_revision
        WHERE tenant=%s AND article=%s""",(tenant,guide))
robin = page("Robin")
assert robin["for_you"]["total"] == 1 and robin["for_you"]["rows"][0]["overdue"] and robin["attention"]["total"] == 0
assert names(robin["look_after"])[0] == "Gallery guide" and robin["look_after"]["rows"][0]["tasks"] == 1

# All sources together: imports, connected apps and what was entered by hand.
post("/collections",dict(source="Star party list",batch="spring",rows=[dict(service_id="1",name="Dome light"),dict(service_id="2",name="Heater")]))
rows = page("chair")["sources"]["rows"]
assert [(r["type"],r.get("name"),r["records"]) for r in rows] == [("import","Star party list",2),("hand",None,5)]
from core import findings
def fake(db, user, state):
    return [dict(provider="proxmox",connection="club",run=dict(finished_at=now,outcome="complete",problem="",missed=0),findings=[],missing=[])]
with patch.object(findings,"sources",fake):
    rows = page("chair")["sources"]["rows"]
    assert rows[0]["type"] == "app" and rows[0]["connection"] == "club" and rows[0]["outcome"] == "complete" and rows[0]["waiting"] == 0

# One failed block leaves the others alone.
import overview
def broken(self):
    self.db.execute("SELECT 1/0")
with patch.object(overview.Page,"attention",broken):
    part = call("Robin","GET","/overview")
    assert part["attention"] == {"failed":True} and part["changes"]["total"] and names(part["look_after"])

# Changes say who, and a step with many records is one change.
latest = page("chair","everything")["changes"]["rows"]
assert latest[0]["at"] >= latest[-1]["at"] and len(latest) <= 10
assert any(c["name"] == "Weather page" and c["verb"] == "added" and c["you"] and c["count"] == 1 for c in latest)
assert all(c["kind"] == "article" or c["name"] in ("Photo gallery","Star host") for c in page("Robin")["changes"]["rows"])
save("item",ref=lonely,name="Weather page",category="Technical service")
assert page("chair","everything")["changes"]["rows"][0]["verb"] == "changed"

# Who repairs is a task until the rules were saved once, and only of those who can save them. The first page has no form for it.
asks = lambda name:[t for t in call(name,"GET","/tasks")["tasks"] if t["kind"] == "repairs"]
mine = asks("chair"); assert len(mine) == 1 and mine[0]["mine"] and mine[0]["title"] == "Who repairs when nobody was chosen?" and asks("Robin") == asks("Altair") == []
assert "repairs" not in page("chair") and "repairs" in [t["kind"] for t in page("chair")["for_you"]["rows"]]
rules = call("chair","GET","/assign"); post("/assign",dict(revision=rules["revision"],first=None,lines=[],rest=dict(party=None)))
assert asks("chair") == []
# Many services without anybody are one line. The number of business services without “can be missing for” stands beside it.
for n in ("Star chart","Night walk","Lens loan"):
    item(n,"Business service")
rows = page("chair","everything")["attention"]["rows"]; assert [(r["count"],r["name"]) for r in rows if r["what"] == "nobody"] == [(4,"4 services")], rows
assert page("chair")["soon"] == 3 and page("Robin")["soon"] == page("Altair")["soon"] == 0

# Two thousand items: still one quick answer.
with connect() as db:
    db.execute("""INSERT INTO inventory_revision(tenant,kind,ref,body,actor)
        SELECT %s,'item',md5(%s||n),jsonb_build_object('name','Sensor '||n,'category','Host','place','','reason','Bulk','fields','{}'::jsonb),'chair'
        FROM generate_series(1,2000) n""",(tenant,tenant))
import time
for view in ("mine","everything","services"):
    began = time.monotonic()
    big = page("chair",view)
    took = time.monotonic()-began
    print("overview",view,round(took,2),"s")
    assert took < 3, took
assert page("chair","everything")["look_after"]["total"] == 2008 and page("chair","everything")["changes"]["rows"][0]["count"] == 400
print("PASS the first page shows each person what is theirs")
