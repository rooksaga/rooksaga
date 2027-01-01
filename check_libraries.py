"""Readers of an invented stargazing club find articles by what they know. Nobody sorts anything."""
import json
import os
import time
from uuid import uuid4


tenant, token = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(accounts))
from fastapi.testclient import TestClient
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,token),json=body)
    assert r.status_code == code, (path,r.status_code,r.text)
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(revision=call("GET","/inventory")["revision"],kind=kind,reason=values.pop("reason","Checked"),**values)).get("ref")


garden = save("place",name="Garden"); dome = save("place",name="Dome",parent=garden); shed = save("place",name="Workshop",parent=garden)
evening = save("item",name="Stargazing evenings",category="Business service",reason="A guided evening",place="")
scope = save("item",name="Telescope",category="Host",reason="Shows stars",place=dome)
old = save("item",name="Old lamp",category="Host",reason="Lit the path",place=shed)
save("relation",subject=evening,name="depends on",target=scope)
vega = call("POST","/directory",dict(kind="user",name="Vega"))["id"]


def article(title, *links, status="published"):
    return call("POST","/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Text",steward=vega,
                links=[dict(kind=k,ref=r,inherit=i) for k,r,i in links]))["article"]


def at(by="", library="", who="Altair", code=200, **where):
    return call("GET","/knowledge/browse?"+"&".join(f"{k}={v}" for k,v in dict(where,by=by,library=library).items()),code=code,by=who)


def names(rows, key="title"):
    return [r[key] for r in rows]


empty = at()
assert empty["total"] == 0 and empty["ways"] == [] and empty["branches"] == []
how, start = article("How an evening works",("item",evening,False)), article("Start the telescope",("item",scope,False))
dark, rules = article("Lamps and darkness",("place",garden,True)), article("Club rules")
lamp, secret = article("Lamp care",("item",old,False)), article("Secret plan",("item",evening,False),status="draft")

# One article, three ways to it, and always the reason.
top = at()
assert [w["way"] for w in top["ways"]] == ["service","place","kind"] and top["by"] == "service" and top["total"] == 5
assert [(b["name"],b["count"]) for b in top["branches"]] == [("Stargazing evenings",2)] and top["general"] == 1 and top["articles"] == []
page = at("service",service=evening)
assert [(a["title"],a["group"]) for a in page["articles"]] == [("How an evening works","direct"),("Start the telescope","part")] and page["about"] == "A guided evening"
assert page["articles"][1]["why"] == "about Telescope, which this service depends on"
place = at("place",place=dome)
assert [(a["title"],a["why"]) for a in place["articles"]] == [("Start the telescope","about Telescope"),("Lamps and darkness","applies to everything in Garden")]
assert [(b["name"],b["count"]) for b in at("place")["branches"]] == [("Garden",3)] and names(at("place",place=garden)["branches"],"name") == ["Dome","Workshop"]
assert names(at("place",place=garden)["articles"]) == ["Lamps and darkness"]
assert [c["name"] for c in at("place",place=dome)["chosen"][0]["path"]] == ["Garden","Dome"]
# A class above without articles of its own and with one way on is skipped.
assert names(at("kind")["branches"],"name") == ["Business service","Host"]
# Two choices narrow together, and one can be removed.
both = at("place",service=evening,place=dome)
assert names(both["articles"]) == ["Start the telescope"] and len(both["chosen"]) == 2 and both["total"] == 1
assert at("place",service=evening,place=shed)["total"] == 0
assert names(at(service="general")["articles"]) == ["Club rules"]
assert "Secret plan" not in json.dumps([top,page,at("service",who="chair",service=evening)])

# The inventory moves the article. Nobody edits it.
item = call("GET","/inventory")["item"][scope]
save("item",ref=scope,name="Telescope",category="Host",reason="Shows stars",place=shed)
assert "Start the telescope" in names(at("place",place=shed)["articles"]) and "Start the telescope" not in names(at("place",place=dome)["articles"])
save("item",ref=old,action="life",life="retired",anyway=True,reason="Broken")
general = at(service="general")
assert [(a["title"],a["why"]) for a in general["articles"]] == [("Club rules",""),("Lamp care","about something no longer in use")]
at("place",place="none",code=404); at("service",service=scope,code=404); at(by="colour",code=422); at(library=str(uuid4()),code=404)
assert at(who="elsewhere")["total"] == 0 and at(who="elsewhere",service=evening,code=404)

# Libraries. An article is in one, and moving it changes no version and no approval.
first = call("GET","/knowledge/libraries")["first"]
for person in ("Robin","Altair","elsewhere"):
    call("POST","/knowledge/libraries",dict(name="Mine"),403,person)
guide = call("POST","/knowledge/libraries",dict(name="Cabin guide",description="For guests"))["library"]
call("POST","/knowledge/libraries",dict(name="cabin GUIDE"),422); call("POST","/knowledge/libraries",dict(name="Rooksaga"),422); call("POST","/knowledge/libraries",dict(name=" "),422)
history = call("GET",f"/knowledge/articles/{start}/history")
def move(key, to, before=first, code=200, by="chair"):
    return call("POST",f"/knowledge/articles/{key}/library",dict(before=before,library=to),code,by)
move(start,guide,code=403,by="Robin"); move(start,str(uuid4()),code=422); move(str(uuid4()),guide,code=404); move(start,guide); move(start,guide,code=409)
assert call("GET",f"/knowledge/articles/{start}/history") == history
assert {l["name"]:l["count"] for l in call("GET","/knowledge/libraries",by="Altair")["libraries"]} == {"Our knowledge":4,"Cabin guide":1}
assert call("GET","/knowledge/libraries",by="Altair")["of"] == {}
assert names(at("service",library=guide,service=evening)["articles"]) == ["Start the telescope"] and names(at("service",library=first,service=evening)["articles"]) == ["How an evening works"]
assert at(library=guide)["branches"][0]["count"] == 1 and at()["total"] == 5
# Renaming breaks nothing. The first one stays, a retired one takes no more articles.
call("POST","/knowledge/libraries",dict(library=guide,revision=1,name="Hut guide")); call("POST","/knowledge/libraries",dict(library=guide,revision=1,name="Again"),409)
call("POST","/knowledge/libraries",dict(library=first,revision=0,name="Club knowledge")); call("POST","/knowledge/libraries",dict(library=first,revision=1,name="Club knowledge",active=False),422)
call("POST","/knowledge/libraries",dict(library=guide,revision=2,name="Hut guide",active=False))
move(how,guide,code=422); assert at(library=guide)["total"] == 1; move(start,first,before=guide)
assert "Hut guide" not in names(call("GET","/knowledge/libraries",by="Altair")["libraries"],"name")

# Large: 2,000 articles and 5,000 items.
with connect() as db, db.cursor() as cur:
    cur.executemany("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES (%s,'item',%s,%s,'load')",
        [(tenant,uuid4().hex,json.dumps(dict(name=f"Star {n}",category="Host",place=dome,reason="Load",fields={}))) for n in range(5000)])
    cur.execute("SELECT ref FROM inventory_revision WHERE tenant=%s AND actor='load' LIMIT 2000",(tenant,))
    refs = [r["ref"] for r in cur.fetchall()]
    cur.executemany("""INSERT INTO knowledge_revision(tenant,article,revision,title,markdown,status,links,images,note,author,steward)
        VALUES (%s,%s,1,%s,'x','published',%s,'{}','','load',%s)""",[(tenant,uuid4(),f"Guide {n}",json.dumps([dict(kind="item",ref=r,inherit=False)]),vega) for n,r in enumerate(refs)])
begun = time.monotonic(); big = at("place",place=dome); took = time.monotonic()-begun
assert len(big["articles"]) == 2001 and took < 3, took
print(f"PASS articles are found by service, place and kind, large library in {took:.2f} s")

# The library is chosen while writing, in the same step as the text. Nobody reads it anywhere else in between.
def write(title, code=200, by="chair", **more):
    return call("POST","/knowledge/articles",dict(dict(revision=0,status="published",title=title,markdown="Text",steward=vega,links=[]),**more),code,by)
make = lambda name,**v:call("POST","/knowledge/libraries",dict(dict(library=None,revision=0,name=name,description="",active=True),**v))["library"]
from core.reading import EVERY
inside, outside = make("Engine room"), make("Visitor shelf",audience=[EVERY],opens=True)
shelf = lambda who="chair":call("GET","/knowledge/libraries",by=who)
note = write("Pump notes",library=inside)["article"]; assert shelf()["of"][note] == inside
before = len(call("GET","/knowledge/articles")["latest"])
write("Visitor hours",409,library=outside); write("Nowhere",422,library=str(uuid4())); assert len(call("GET","/knowledge/articles")["latest"]) == before, "a refusal saves nothing"
hours = write("Visitor hours",library=outside,opens=True)["article"]; assert shelf()["of"][hours] == outside
# A draft opens nothing yet. Publishing it does, and that is asked.
plan = write("Night walk",status="draft",library=outside)["article"]; assert shelf()["of"][plan] == outside
write("Night walk",409,article=plan,revision=1,library=outside); write("Night walk",article=plan,revision=1,library=outside,team_only=True); assert plan in shelf()["team_only"]
# A draft of a published article moves the published one as well, so it is asked too. Without a library it stays where it is.
write("Pump notes",409,article=note,revision=1,status="draft",library=outside); write("Pump notes",article=note,revision=1,status="draft",library=inside)
write("Pump notes",article=note,revision=2); assert shelf()["of"][note] == inside
print("PASS the library is chosen while writing, and no reader is added unasked")
