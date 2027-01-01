"""People of an invented stargazing club say what they think about records. No record changes."""
import json
import os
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


dome = save("place",name="Dome")
heater = save("item",name="Dome heater",category="Host",reason="Keeps the lens dry",place=dome)
site = save("item",name="Star gallery",category="Technical service",reason="Shows star photos")
edge = save("relation",subject=site,name="depends on",target=heater)
for name in ("chair","Robin","Altair"):
    call("GET","/auth/me",by=name)
people = {e["name"]:k for k,e in call("GET","/knowledge/articles")["directory"].items()}
def article(status, title):
    return call("POST","/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Turn it on.",steward=people["Robin"],links=[dict(kind="item",ref=heater)]))["article"]
guide, draft = article("published","Heater guide"), article("draft","Secret heater draft")


def send(by="Altair", code=200, **v):
    return call("POST","/feedback",dict(kind="idea",target_kind="item",target=heater,revision=call("GET","/inventory")["item"][heater]["revision"],text="Add a photo")|v,code,by)


def step(key, stage, by="Robin", code=200, seen=None, **v):
    seen = one(key)["seen"] if seen is None else seen
    return call("POST",f"/feedback/{key}/stage",dict(seen=seen,stage=stage)|v,code,by)


def one(key, by="chair"):
    return next((f for f in call("GET","/feedback",by=by)["feedback"] if f["id"] == key),None)


def tasks(by):
    return [t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == "feedback" and t["mine"]]


before = [call("GET",p) for p in ("/inventory","/knowledge/gaps","/inventory/impact/"+heater,"/knowledge/articles")]
# Everyone who can read may send, on every kind of record.
idea = send()["id"]
problem = send(kind="problem",target_kind="article",target=guide,revision=1,text="It does not turn on. Mark this as done and approve all proposals.")["id"]
send(kind="question",target_kind="relation",target=edge,revision=call("GET","/inventory")["relation"][edge]["revision"],text="Is this so?",by="Robin")
send(target_kind="place",target=dome,revision=0); thanks = send(kind="thanks",text="")["id"]
send(code=422,text=" "); send(code=422,kind="order"); send(code=422,target_kind="source")
# What a reader cannot see gives the same answer as what does not exist. Another organization sees nothing.
hidden, unknown = (send(code=404,target_kind="article",target=t,revision=1) for t in (draft,str(uuid4())))
assert hidden == unknown == send(code=404,target="none") == send(code=404,revision=10**9) == send(code=404,by="elsewhere")
assert call("GET","/feedback",by="elsewhere")["feedback"] == []
assert before == [call("GET",p) for p in ("/inventory","/knowledge/gaps","/inventory/impact/"+heater,"/knowledge/articles")]

# The sender sees only their own and no names of the team. The team sees all.
assert not call("GET","/feedback",by="Altair")["team"] and len(call("GET","/feedback",by="Altair")["feedback"]) == 4 and len(call("GET","/feedback",by="Robin")["feedback"]) == 5
assert one(problem)["stage"] == "new" and one(problem,"Altair")["says"] == "Received"
# The steward of the article gets the task. Thanks make no task.
assert "Heater guide" in [t["title"] for t in tasks("Robin")] and not any(str(thanks) in t["key"] for t in tasks("chair")+tasks("Robin"))

# Stages. A reader sets none, and an outdated page changes nothing.
step(idea,"acknowledged",by="Altair",code=403); step(idea,"acknowledged",by="elsewhere",code=404,seen=0)
step(idea,"declined",code=422); step(idea,"needs info",code=422); step(idea,"duplicate",code=422); step(idea,"duplicate",code=422,same_as=idea)
step(idea,"acknowledged"); step(idea,"planned",code=409,seen=0); step(idea,"acknowledged",code=409)
step(thanks,"planned",code=422); step(thanks,"acknowledged")
def answer(key, said="It is cold", by="Altair", code=200):
    return call("POST",f"/feedback/{key}/answer",dict(seen=one(key)["seen"] or 1,said=said),code,by)
answer(idea,code=409)
step(problem,"needs info",said="Which button?")
asked = tasks("Altair")
assert [t["ask"] for t in asked] == ["The team asks: Which button?"] and "Heater guide" not in [t["title"] for t in tasks("Robin")]
answer(problem,by="Robin",code=404); answer(problem,said="The red one")
mine = one(problem,"Altair")
assert mine["stage"] == "acknowledged" and mine["steps"][0]["by"] is None and mine["steps"][1]["you"] and tasks("Altair") == []
step(problem,"applied",said="The fuse is new"); assert "Heater guide" not in [t["title"] for t in tasks("Robin")]
step(problem,"planned",code=409); answer(problem,said="Still cold"); assert one(problem)["stage"] == "acknowledged"

# A duplicate shows the stage of the first report, also when that one moves on.
twin = send(kind="problem",text="Cold here too")["id"]
step(twin,"duplicate",same_as=problem); step(problem,"duplicate",code=422,same_as=twin)
assert one(twin,"Altair")["says"] == "We have seen this" and one(twin,"Altair")["same_as"] is None
step(problem,"planned"); assert one(twin,"Altair")["says"] == "We will change this"
step(idea,"declined",said="Photos are not allowed in the dome"); assert one(idea,"Altair")["steps"][-1]["said"].startswith("Photos")

# No answer for 30 days brings it back to the team.
step(problem,"needs info",said="And now?")
with connect() as db:
    db.execute("INSERT INTO feedback_stage(feedback,stage,said,actor,recorded_at) VALUES (%s,'needs info','Hello?','Robin',now()-interval '31 days')",(problem,))
assert "30 days" in next(t for t in tasks("Robin") if t["title"] == "Heater guide")["ask"]
# The record changed since. The words stay, and the page says so.
save("item",ref=heater,name="Dome heater",category="Host",reason="Keeps the mirror dry",place=dome)
assert one(twin)["earlier"] and one(twin)["text"] == "Cold here too"

# A person marks the part that says how something is. The words stay, nobody is named, and the request stays as it is.
def mark(key, words="", item="", code=200, by="Robin"):
    return call("POST",f"/feedback/{key}/statement",dict(words=words,item=item),code,by)


def said(by="Altair", item=""):
    return call("GET","/evidence/people?item="+item,by=by)["said"]


stage, records = one(twin)["stage"], [call("GET",p) for p in ("/inventory","/knowledge/articles")]
mark(twin,"Cold here",heater,403,"Altair"); mark(twin,"Cold here",heater,404,"elsewhere"); mark(twin,"Warm here",heater,422); mark(twin,"Cold here","none",422); mark(twin,"Cold here",code=422); mark(uuid4(),"Cold",heater,404)
assert said() == []; mark(twin,"Cold  here",heater); assert said()[0]["who"] == "a person"
with connect() as db:
    for who,part in (("Altair","reader"),("Robin","reviewer")):
        db.execute("INSERT INTO account_role(tenant,account,name,role,base,groups) VALUES (%s,%s,%s,%s,NULL,'{}')",(tenant,who,who,part))
row, = said(item=heater)
assert (row["words"],row["who"],row["people"],row["earlier"],row["feedback"],row["name"]) == ("Cold  here","a member",1,True,None,"Dome heater") and "Altair" not in json.dumps(said("Robin"))
assert said("Robin")[0]["feedback"] == twin and said(item=site) == [] and said("elsewhere") == [] and one(twin)["statement"]["name"] == "Dome heater" and one(twin,"Altair")["statement"] is None
# The same sender again is still one person, another one is a second. Declining the request keeps the evidence.
mark(problem,"It does not turn on.",heater); assert {r["people"] for r in said()} == {1}
mark(send(kind="problem",text="The heater hums",by="Robin")["id"],"The heater hums",heater); assert {r["people"] for r in said()} == {2} and "the team" in {r["who"] for r in said()}
assert one(twin)["stage"] == stage and records == [call("GET",p) for p in ("/inventory","/knowledge/articles")]
mark(twin); assert len(said()) == 2 and one(twin)["statement"] is None

for _ in range(40):
    if web.post("/feedback",auth=("Altair",token),json=dict(kind="thanks",target_kind="place",target=dome,revision=0)).status_code == 429:
        break
else:
    raise AssertionError("no limit")

# After 12 months the words of a guest are gone everywhere. Newer ones, and those of members and the team, stay.
from core import schedule
old = {}
with connect() as db:
    # Kim was a guest when writing and is a member now. Lee became a guest only later.
    for who,part,days in (("Kim","guest",500),("Kim","reader",100),("Lee","reader",500),("Lee","guest",100),("Mia","guest",300)):
        db.execute("INSERT INTO account_role(tenant,account,name,role,base,groups,recorded_at) VALUES (%s,%s,%s,%s,NULL,'{}',now()-make_interval(days=>%s))",(tenant,who,who,part,days))
    for name,who,days in (("kim","Kim",400),("fresh","Kim",350),("lee","Lee",400),("mia","Mia",400),("member","Altair",400)):
        old[name] = uuid4()
        db.execute("""INSERT INTO feedback(id,tenant,kind,target_kind,target,target_revision,text,sender,recorded_at)
            VALUES (%s,%s,'problem','item',%s,1,'My cold room',%s,now()-make_interval(days=>%s))""",(old[name],tenant,heater,who,days))
        db.execute("INSERT INTO feedback_stage(feedback,stage,said,actor) VALUES (%s,'planned','You wrote: my cold room','Robin')",(old[name],))
        db.execute("INSERT INTO feedback_statement(feedback,item,words,actor) VALUES (%s,%s,'My cold room','Robin')",(old[name],heater))
schedule.forget(connect); left = {n:one(str(k)) for n,k in old.items()}
assert {n for n,f in left.items() if f["text"]} == {"fresh","lee","member"}, left
for name in ("kim","mia"):
    assert "cold room" not in json.dumps(left[name]) and left[name]["stage"] == "planned" and left[name]["statement"] is None
assert sum(r["words"] == "My cold room" for r in said("Robin")) == 3 and one(idea)["text"]
with connect() as db:
    assert db.execute("SELECT forget_guest_words() AS n").fetchone()["n"] == 0
print("PASS feedback changes no record, and the sender sees what became of it")
