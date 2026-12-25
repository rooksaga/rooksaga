"""An invented observatory club says who answers, who helps and who keeps the articles. One answer per service is enough, and nobody is named by guessing."""
import json
import os
from datetime import date
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Vega="reviewer",Altair="reader").items()}))
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(**v):
    return call("POST","/inventory",dict(reason="Checked",revision=call("GET","/inventory")["revision"])|v)["ref"]


def item(name, category="Business service"):
    return save(kind="item",name=name,category=category)


def needs(a, b, name="depends on"):
    return save(kind="relation",subject=a,name=name,target=b)


def ask(duty, party, *items, code=200, by="chair"):
    return call("POST","/handover",dict(items=list(items),party=party,duty=duty),code,by)


def yes(key, by):
    call("POST","/handover/"+str(key),dict(answer="yes"),by=by)


def give(duty, party, by, *items):
    made = ask(duty,party,*items)
    if not made["yours"]:
        yes(made["id"],by)


def who(service, duty):
    return next(s for s in call("GET","/duties")["services"] if s["id"] == service)["answers"][duty]


def fails(ref):
    return call("GET","/duties/item/"+ref,by="Altair")


def tasks(by):
    return {t["title"]:t for t in call("GET","/tasks",by=by)["tasks"] if t["mine"]}


chair, robin, kim, vega = (call("GET","/auth/me",by=n)["person"]["id"] for n in ("chair","Robin","Kim","Vega")); call("GET","/auth/me",by="Altair")
photos, booking, news = item("Photo archive"), item("Telescope booking"), item("Club news")
program, machine = item("Gallery program","Application"), item("Shelf computer","Host")
needs(photos,program); needs(program,machine,"runs on")

# Nobody yet. The administrators get it, and nothing is claimed.
assert fails(machine) == dict(steps=[],unclear="Nobody is recorded for this",fallback="the administrators",inform=[])
assert who(photos,"owner")["name"] is None and call("GET","/duties",by="Altair")["choices"] == {} and not call("GET","/duties",by="Altair")["may"]

# One answer for several services at once, and it counts only after a yes.
many = ask("owner",robin,photos,news); assert not many["yours"] and who(photos,"owner")["name"] is None and who(news,"owner")["waiting"]["to"] == "Robin"
wish = tasks("Robin")["Photo archive and Club news"]; assert "look after them" in wish["ask"] and wish["yes"] == "Yes, I look after them"
ask("owner",kim,news,code=409); yes(many["id"],"Robin"); assert who(photos,"owner") == dict(name="Robin",here=True,why="Robin looks after Photo archive",waiting=None)

# Only an owner: they help too and keep the articles, also for the machine below.
for duty in ("support","steward"):
    assert who(photos,duty)["name"] == "Robin" and not who(photos,duty)["here"], duty
assert [s["name"] for s in fails(machine)["steps"]] == ["Robin"] and "relies on Shelf computer" in fails(machine)["steps"][0]["why"]

# A support team. A group for something else cannot be one, and neither can somebody who only reads.
team = call("POST","/directory",dict(kind="group",name="Lens helpers",purposes=["support"],level=2,members=[kim]))["id"]
readers = call("POST","/directory",dict(kind="group",name="Library friends",purposes=["knowledge"],members=[vega]))["id"]
ask("support",readers,photos,code=422); ask("owner",team,photos,code=422); ask("steward",team,photos,code=422); ask("support",team,"gone",code=422); ask("support",team,photos,code=403,by="Kim")
give("support",team,"Kim",photos); now = fails(machine); assert now["steps"][0]["name"] == "Lens helpers" and now["steps"][0]["level"] == 2 and now["inform"] == [dict(name="Robin",services=["Photo archive"])]
assert who(photos,"owner")["name"] == "Robin" and who(photos,"steward")["name"] == "Lens helpers", "the support team stands in for the steward"

# The same machine carries a second service with another team: then nobody is guessed, until the machine has its own.
desk = item("Booking program","Application"); needs(booking,desk); needs(desk,machine,"runs on"); give("owner",vega,"Vega",booking); give("support",vega,"Vega",booking)
torn = fails(machine); assert torn["steps"] == [] and torn["unclear"] == "It supports services with different support teams: Photo archive, Telescope booking" and [p["name"] for p in torn["inform"]] == ["Robin","Vega"]
give("support",kim,"Kim",machine); assert [s["name"] for s in fails(machine)["steps"]] == ["Kim"] and fails(program)["steps"][0]["name"] == "Lens helpers"

# Step one takes every report, step three is the provider of the contract for the device.
call("POST","/directory",dict(kind="group",name="Front desk",purposes=["support"],level=1,members=[vega]))
device = call("POST","/owned/assets",dict(name="Shelf computer 2024",kind="Computer"))["record"]; call("POST",f"/owned/assets/{device}/use",dict(use=0,item=machine,since=str(date.today())))
care = dict(name="Mount care",provider="Polar Optics",kind="support",renewal="none",support=dict(channels=[dict(how="phone",address="+45 00 00 00 00")]),pays_for=[dict(kind="asset",ref=device)])
call("POST","/owned/contracts",care); call("POST","/owned/contracts",dict(name="Licence",provider="Star Maps",pays_for=[dict(kind="asset",ref=device)],renewal="none"))
steps = fails(machine)["steps"]; assert [(s["level"],s["name"]) for s in steps] == [(1,"Front desk"),(2,"Kim"),(3,"Polar Optics")]

# A group without anybody is never named. The next one is.
group = next(e for e in call("GET","/knowledge/articles")["directory"].values() if e["name"] == "Lens helpers")
call("POST","/directory",dict(id=team,revision=group["revision"],kind="group",name="Lens helpers",members=[],active=True)); assert fails(program)["steps"][1]["name"] == "Robin"

# The steward of a service, and the one of a library for what belongs to no service.
give("steward",vega,"Vega",photos); assert who(photos,"steward")["name"] == "Vega" and who(photos,"steward")["here"]
ask("steward",vega,machine,code=422); ask("library",vega,"none",code=422)
shelf = call("GET","/duties")["libraries"][0]; assert shelf["steward"] is None
wish = ask("library",kim,shelf["id"]); assert "keep the library" in tasks("Kim")[shelf["name"]]["ask"]; yes(wish["id"],"Kim"); assert call("GET","/duties")["libraries"][0]["steward"] == "Kim"


def draft(title, *links):
    call("POST","/knowledge/articles",dict(revision=0,status="draft",title=title,markdown="Steps",links=[dict(kind="item",ref=r) for r in links]))


draft("House rules"); draft("How to scan a photo",photos); draft("Clean the shelf computer",machine)
assert "House rules" in tasks("Kim") and "keeps the library" in tasks("Kim")["House rules"]["why"] and "How to scan a photo" in tasks("Vega") and "How to scan a photo" not in tasks("Kim")
assert "Clean the shelf computer" in tasks("Kim"), "it has no steward, so its support team"
# Saving the library again keeps its steward.
l = next(l for l in call("GET","/knowledge/libraries")["libraries"] if l["library"] == shelf["id"]); call("POST","/knowledge/libraries",dict(library=shelf["id"],revision=l["revision"],name=l["name"],description="For everybody",active=True))
assert call("GET","/duties")["libraries"][0]["steward"] == "Kim"

# A new one replaces the one before, and who chooses themselves is not asked.
assert ask("support",chair,machine)["yours"] and [s["name"] for s in fails(machine)["steps"]] == ["Front desk","chair","Polar Optics"]
call("GET","/duties/item/none",code=404)
print("PASS one answer per service is enough, and nobody is named by guessing")
