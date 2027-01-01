"""An invented observatory club. Whoever looks after something may decide about exactly that, and an administrator can switch it off."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Vega="reviewer",Altair="reader").items()}))
import amend
from core import proposals, redundancy
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def inventory():
    return call("GET","/inventory")


def save(**v):
    return call("POST","/inventory",dict(reason="Checked",revision=inventory()["revision"])|v)["ref"]


def item(name, category="Business service"):
    return save(kind="item",name=name,category=category)


def needs(a, b, name="depends on"):
    return save(kind="relation",subject=a,name=name,target=b)


def give(duty, party, by, *items):
    made = call("POST","/handover",dict(items=list(items),party=party,duty=duty))
    if not made["yours"]:
        call("POST","/handover/"+made["id"],dict(answer="yes"),by=by)


asked = 0


def other(ref):
    """An assistant of the chair suggests another purpose."""
    global asked
    asked += 1
    return amend.propose_ci(connect,tenant,"chair","Desk",ref,inventory()["item"][ref]["revision"],amend.CI(purpose=f"Purpose number {asked}"),"Better words","The club evening")["proposal"]


def link(a, b, name="depends on"):
    return proposals.propose(connect,tenant,None,"Desk","add_link","It needs it","The club evening",inventory()["item"][a]["revision"],person="chair",item=a,relationship=name,target=b)["proposal"]


def end(ref):
    return proposals.propose(connect,tenant,None,"Desk","retire_item","No longer used","The club evening",inventory()["item"][ref]["revision"],person="chair",item=ref)["proposal"]


def decide(key, by, code=200, outcome="accepted"):
    r = call("POST","/proposals/"+key,dict(outcome=outcome,reason="Decided at the club"),code,by)
    assert code != 200 or by == "chair" or r["answers"] == [], "Undo is offered to somebody who cannot use it"


def may(key, by):
    return next(p for p in call("GET","/proposals",by=by)["open"] if p["id"] == key)["may"]


chair, robin, kim, vega = (call("GET","/auth/me",by=n)["person"]["id"] for n in ("chair","Robin","Kim","Vega")); call("GET","/auth/me",by="Altair")
photos, booking = item("Photo archive"), item("Telescope booking")
program, shared, lone = item("Gallery program","Application"), item("Shelf computer","Host"), item("Camera computer","Host")
needs(photos,program); needs(program,lone,"runs on"); needs(photos,shared); needs(booking,shared)
give("owner",robin,"Robin",photos); give("support",kim,"Kim",photos)

# The support team decides about facts, the owner about the service itself. Nobody about what is not theirs.
key = other(program); assert may(key,"Kim") and may(key,"Robin") and not may(key,"Vega") and not may(key,"Altair")
decide(key,"Vega",403); decide(key,"Altair",403); decide(key,"Kim"); assert inventory()["item"][program]["reason"] == "Purpose number 1"
key = other(photos); assert not may(key,"Kim") and may(key,"Robin"); decide(key,"Kim",403); decide(key,"Robin")
key = other(booking); assert not may(key,"Robin"); decide(key,"Robin",403); decide(key,"chair")
# A machine of this service alone is theirs. One that also carries the booking is nobody's, until it has a team of its own.
key = other(lone); decide(key,"Kim")
key = other(shared); assert not may(key,"Kim") and not may(key,"Robin"); decide(key,"Kim",403); decide(key,"Robin",403); give("support",kim,"Kim",shared); decide(key,"Kim")
# The end of a CI is the owner's. A new CI, an asset and what costs something stay with those who keep the records.
key = end(lone); decide(key,"Kim",403); decide(key,"Robin",outcome="rejected")
fresh = proposals.propose(connect,tenant,None,"Desk","create_item","It is new","The club evening",person="chair",name="Dome lamp",category="Host",place="",purpose="Light in the dome",fields={})["proposal"]; decide(fresh,"Robin",403)
# Nobody takes a machine by connecting it to their own service.
spare = item("Spare computer","Host"); key = link(photos,spare); assert not may(key,"Robin"); decide(key,"Robin",403)
give("owner",robin,"Robin",spare); decide(key,"Robin")
# That one of two is enough is said by whoever owns the service and both of them.
pair = item("Reserve computer","Host"); give("owner",robin,"Robin",pair); needs(photos,pair); needs(booking,pair); needs(booking,spare)
enough = lambda service,*members:redundancy.propose(connect,tenant,"chair","Desk",service,list(members),1,True,None,None,"They do the same work","The club evening")["proposal"]
for key in (enough(booking,spare,pair),enough(photos,spare,shared)):
    assert not may(key,"Robin"); decide(key,"Robin",403); decide(key,"chair",outcome="rejected")
key = enough(photos,spare,pair); assert may(key,"Robin") and not may(key,"Kim"); decide(key,"Kim",403); decide(key,"Robin")

# Articles: the steward writes, publishes and reads drafts of exactly their own.
give("steward",vega,"Vega",photos)
text = lambda **v:dict(revision=0,status="published",title="Scan a photo",markdown="Steps",steward=vega,links=[dict(kind="item",ref=photos)])|v
call("POST","/knowledge/articles",text(),403,"Kim"); call("POST","/knowledge/articles",text(),403,"Robin"); call("POST","/knowledge/articles",text(),403,"Altair")
call("POST","/knowledge/articles",text(links=[dict(kind="item",ref=booking)]),403,"Vega"); call("POST","/knowledge/articles",text(links=[]),403,"Vega"); call("POST","/knowledge/articles",text(type="rules"),403,"Vega")
call("POST","/knowledge/articles",text(steward=robin),403,"Vega")
made = call("POST","/knowledge/articles",text(),by="Vega")["article"]
hidden = call("POST","/knowledge/articles",text(title="Book the dome",steward=chair,status="draft",links=[dict(kind="item",ref=booking)]))["article"]
again = call("POST","/knowledge/articles",text(article=made,revision=1,status="draft",markdown="Better steps"))
seen = call("GET","/knowledge/articles",by="Vega"); assert seen["keeps"] == [made] and seen["writes"] and seen["me"] == vega and [a["revision"] for a in seen["latest"]] == [2]
assert "keeps" not in call("GET","/knowledge/articles",by="Altair") and call("GET","/knowledge/articles",by="Kim")["keeps"] == []
assert call("GET",f"/knowledge/articles/{made}?revision=2",by="Vega")["markdown"] == "Better steps"; call("GET",f"/knowledge/articles/{made}?revision=2",code=404,by="Kim"); call("GET",f"/knowledge/articles/{hidden}?revision=1",code=404,by="Vega")
assert len(call("GET",f"/knowledge/articles/{made}/history",by="Vega")) == 2; call("GET",f"/knowledge/articles/{hidden}/history",code=403,by="Vega")
new = text(article=made,revision=2,markdown="Better steps")
call("POST","/knowledge/articles",new|dict(steward=robin),403,"Vega"); call("POST","/knowledge/articles",new|dict(links=[*new["links"],dict(kind="item",ref=booking)]),403,"Vega")
shelf = call("POST","/knowledge/libraries",dict(name="Second shelf",description="",active=True,revision=0))["library"]; call("POST","/knowledge/articles",new|dict(library=shelf),403,"Vega")
call("POST","/knowledge/articles",new,by="Vega"); call("POST","/knowledge/articles",text(article=hidden,revision=1),403,"Vega")
# "Still correct" too, without a second look by somebody else.
call("POST","/tasks/still-correct",dict(article=made,revision=3,review_on="2099-01-01"),403,"Kim"); call("POST","/tasks/still-correct",dict(article=made,revision=3,review_on="2099-01-01"),by="Vega")
# A draft of somebody else that names other CIs changes nothing about whose article it is.
call("POST","/knowledge/articles",text(article=made,revision=4,status="draft",steward=chair,links=[dict(kind="item",ref=booking)])); assert call("GET","/knowledge/articles",by="Vega")["keeps"] == [made]

# Nothing else opens.
for path in ("/settings/history","/apps","/people/accounts"):
    assert web.get(path,auth=("Vega",login)).status_code == web.get(path,auth=("Altair",login)).status_code, path
for method,path,body in (("POST","/inventory",dict(kind="item",name="Own thing",category="Host",reason="Mine",revision=inventory()["revision"])),("POST","/duties/decides",dict(decides=True)),
                         ("POST","/directory",dict(kind="group",name="My group",members=[robin])),("POST","/owned/assets",dict(name="Lens",kind="Other"))):
    call(method,path,body,403,"Robin")

# Off: a responsibility says who is asked, and nothing more. The tasks stay where they are.
waits = other(program); call("POST","/duties/decides",dict(decides=False)); assert call("GET","/duties")["decides"] is False
for by in ("Kim","Robin","Vega"):
    assert not may(waits,by); decide(waits,by,403)
call("POST","/knowledge/articles",new|dict(revision=5),403,"Vega"); assert "keeps" not in call("GET","/knowledge/articles",by="Vega"); call("GET",f"/knowledge/articles/{made}/history",code=403,by="Vega")
assert any(t["key"] == "proposal:"+waits and t["mine"] for t in call("GET","/tasks",by="Kim")["tasks"])
call("POST","/duties/decides",dict(decides=True)); decide(waits,"Kim")
print("PASS a responsibility decides about exactly what somebody looks after, and only while the setting allows it")
