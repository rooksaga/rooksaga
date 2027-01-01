"""An invented observatory club names nobody for single machines. A short list of rules says who gives first help and who repairs."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Vega="reviewer",Kim="reviewer",Altair="reader").items()}))
from api import app, connect
from core.rights import Principal

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(**v):
    return call("POST","/inventory",dict(reason="Checked",revision=call("GET","/inventory")["revision"])|v)["ref"]


def item(name, category="Host", **more):
    return save(kind="item",name=name,category=category,**more)


def needs(a, b, name="depends on"):
    return save(kind="relation",subject=a,name=name,target=b)


def rules(*lines, rest=None, code=200, by="chair", path="/assign", first=None):
    return call("POST",path,dict(revision=call("GET","/assign")["revision"],first=first,lines=list(lines),rest=dict(party=rest)),code,by)


def fails(ref):
    return call("GET","/duties/item/"+ref,by="Altair")


def second(ref):
    return next((s["name"] for s in fails(ref)["steps"] if s["level"] == 2),None)


def choose(duty, party, by, ref):
    made = call("POST","/handover",dict(items=[ref],party=party,duty=duty))
    if not made["yours"]:
        call("POST","/handover/"+made["id"],dict(answer="yes"),by=by)


chair, robin, vega, kim = (call("GET","/auth/me",by=n)["person"]["id"] for n in ("chair","Robin","Vega","Kim")); call("GET","/auth/me",by="Altair")
call("GET","/assign",code=403,by="Robin"); rules(rest=robin,code=403,by="Robin")

# Before anybody saves a rule, the group from earlier is the last line.
night = call("POST","/directory",dict(kind="group",name="Night team",purposes=["support"],members=[kim]))["id"]
with connect() as db:
    db.execute("INSERT INTO task_fallback(tenant,party,actor) VALUES (%s,%s,'check')",(tenant,night))
old = call("GET","/assign"); assert old["revision"] == 0 and old["lines"] == [] and old["rest"]["party"] == night

group = next(e for e in call("GET","/knowledge/articles")["directory"].values() if e["name"] == "Night team")
land = save(kind="place",name="Hill land"); hall, shed = save(kind="place",name="Hall",parent=land), save(kind="place",name="Shed",parent=land); far = save(kind="place",name="Harbour")
camera, clock, buoy, loose = item("Weather camera",place=hall), item("Dome clock",place=shed), item("Buoy",place=far), item("Loose box")
show = item("Sky show","Business service"); needs(show,camera); needs(show,buoy)

# The last line alone is enough: everything has somebody, and the page says that it is a rule.
rules(rest=robin); assert {second(k) for k in (camera,clock,buoy,loose,show)} == {"Robin"}
assert fails(loose)["steps"][0]["why"] == "helps through the rule “Everything else”" and "hand_over_when" not in fails(loose)
assert not next(s for s in call("GET","/duties")["services"] if s["id"] == show)["answers"]["owner"]["name"], "a rule makes nobody an owner"

# A location counts for what is further inside, a class for the narrower ones. What stands at two places belongs to neither.
hill, hosts = dict(place=land,party=vega), dict(category="Compute",party=kim)
rules(hill,rest=robin); assert [second(k) for k in (camera,clock,buoy,loose,show)] == ["Vega","Vega","Robin","Robin","Robin"]
assert [c["covers"] for c in call("GET","/assign")["counts"]] == [2,3]
seen = rules(hosts,hill,rest=robin,path="/assign/count"); assert [c["covers"] for c in seen] == [4,0,1] and second(camera) == "Vega", "counting saves nothing"
rules(hill,hosts,rest=robin); assert [second(k) for k in (camera,buoy,loose,show)] == ["Vega","Kim","Kim","Robin"]
rules(dict(place=hall,category="Compute",party=kim),hill,rest=robin); assert [second(k) for k in (camera,clock)] == ["Kim","Vega"]

# Somebody who was chosen comes first. If two services have different people, the rule decides.
choose("support",kim,"Kim",clock); assert second(clock) == "Kim" and [c["chosen"] for c in call("GET","/assign")["counts"]] == [0,1,0]
news = item("Club news","Business service"); needs(show,loose); needs(news,loose); choose("owner",vega,"Vega",show); assert second(loose) == "Vega"
choose("owner",kim,"Kim",news); assert second(loose) == "Robin"

# A rule asks somebody. It lets nobody decide.
from core.duties import Rights
with connect() as db:
    may = lambda who,key:Rights(db,Principal(tenant,who,who,"reviewer",None)).has("support",key)
    assert may("Kim",clock) and not may("Robin",loose), "the rule asks Robin about the loose box"

# First help is an agent, whatever product it is. It cannot repair, and switched off it is nobody.
from core.callers import STARTER as crew
star = call("POST","/agents/new",dict(name="Star helper",party=vega,group=crew))["agent"]; robot = dict(kind="agent",id=star)
rules(hill,rest=robin,first=robot); now = fails(camera); assert [(s["level"],s["name"]) for s in now["steps"]] == [(1,"Star helper"),(2,"Vega")] and now["steps"][0]["agent"] and "The person asks for a human" in now["hand_over_when"]
assert [s["name"] for s in fails(clock)["steps"]] == ["Star helper","Kim"] == [s["name"] for s in fails(clock)["steps"]] and fails(show)["steps"][0]["name"] == "Star helper"
rules(dict(place=land,party=star),rest=robin,code=422); rules(hill,rest=robin,first=dict(kind="agent",id=str(uuid4())),code=422); rules(dict(hill,first=robot),rest=robin,code=422)
rules(hill,rest=robin,first=dict(kind="party",id=night)); assert fails(camera)["steps"][0]["name"] == "Night team"

# What cannot be: a line about nothing, twice the same, nobody to repair, somebody who cannot sign in, an old version of the page.
stranger = call("POST","/directory",dict(kind="user",name="Never here"))["id"]
for wrong in ([dict(party=vega)],[hill,hill],[dict(place=land)],[dict(place=land,party=stranger)],[dict(place="gone",party=vega)],[dict(category="gone",party=vega)]):
    rules(*wrong,rest=robin,code=422)
call("POST","/assign",dict(revision=0,lines=[],rest=dict(party=robin)),409); call("POST","/assign",dict(revision=call("GET","/assign")["revision"],lines=[],rest=dict(party=robin,place=land)),422)

# A line that lost its people is passed over, and the page says so. The last one cannot lose them.
mast = item("Radio mast",place=hall); rules(dict(place=land,party=night),rest=robin); assert second(mast) == "Night team"
call("POST","/directory",dict(id=night,revision=group["revision"],kind="group",name="Night team",purposes=["support"],members=[],active=True))
assert second(mast) == "Robin" and [c["empty"] for c in call("GET","/assign")["counts"]] == [True,False]
person = call("GET","/knowledge/articles")["directory"][robin]; assert "Assignment rules" in call("POST","/directory",dict(id=robin,revision=person["revision"],kind="user",name=person["name"],active=False),422)["detail"]

# Without anybody in the last line it is as before: the administrators.
lens = item("Spare lens"); rules(); assert fails(lens) == dict(steps=[],unclear="Nobody is recorded for this",fallback="the administrators",inform=[]) and second(buoy) == "Vega"
print("PASS rules say who gives first help and who repairs, and nobody who was chosen is replaced")
