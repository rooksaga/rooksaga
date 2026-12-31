"""A volunteer of an invented observatory answers for the new cameras. The old ones stay open, until somebody knows it."""
import asyncio
import json
import os
from datetime import date, timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
people = {n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Altair="reader").items()}
people["elsewhere"] = dict(tenant="other-"+tenant,token=login,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(people))
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, **v):
    return call("POST","/inventory",dict(kind=kind,reason="Checked",revision=state()["revision"],**v)).get("ref")


def person(name):
    call("GET","/auth/me",by=name)
    find = lambda:next(a for a in call("GET","/people/accounts") if a["account"] == name)
    if find()["state"] != "linked":
        call("POST","/people/accounts",dict(account=name,revision=find()["id"],action="new",name=name))
    return str(find()["person"])


robin, kim = person("Robin"), person("Kim")
gallery, new, old = save("item",name="Gallery",category="Business service"), save("item",name="New camera",category="Host"), save("item",name="Old camera",category="Host")
other = save("item",name="Kettle",category="Host")
link = save("relation",subject=gallery,name="depends on",target=new); save("relation",subject=gallery,name="depends on",target=old)
call("POST","/graph/records",dict(type="relationship",name="accountable for",source="directory:"+robin,target="item:"+gallery,evidence="Agreed",authority="Club",origin="declared"))


def ask(code=200, by="chair", **more):
    return call("POST","/interview",dict(dict(item=gallery,text="What happens to pictures taken during a restart?",why="The guide says to wait until dawn",parts=[new,old],request=str(uuid4())),**more),code,by)


def seen(by="Robin"):
    return call("GET","/questions",by=by)


def one(key, by="Robin"):
    return next((q for q in seen(by)["talks"] if q["question"] == key),None)


def turn(key, action, code=200, by="Robin", **more):
    q = one(key,by) or dict(seen=0,parts=[])
    return call("POST","/interview/"+key,dict(dict(seen=q["seen"],request=str(uuid4()),action=action,base={p["ref"]:p["revision"] for p in q["parts"]}),**more),code,by)


def parts(q):
    return {p["name"]:p["status"] for p in q["parts"]}


def task(by="Robin"):
    return [t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == "question" and t["stays"] and t["mine"]]


# A question starts from an item or a connection, and says what it needs an answer for.
for wrong in (dict(text="Tell me"),dict(why=" "),dict(parts=["none"]),dict(item="none"),dict(relation="none"),dict(party=str(uuid4()))):
    ask(422,**wrong)
ask(403,"Altair"); first = str(uuid4()); key = ask(request=first,relation=link)["question"]
assert ask(request=first,relation=link)["question"] == key and "asked already" in ask(409)["detail"]
q = one(key); assert parts(q) == {"New camera":"open","Old camera":"open"} and q["connection"] == "Gallery depends on New camera" and q["by"] == "chair" and q["you"] and q["why"].startswith("The guide")
assert one(key,"Kim") is None and len(task()) == 1 and task("Kim") == [] and call("GET","/tasks",by="elsewhere")["tasks"] == []
turn(key,"answer",404,"Kim",said="x",covers=[new]); turn(key,"answer",403,"Altair",said="x",covers=[new]); turn(key,"answer",404,"elsewhere",said="x",covers=[new])

# Put aside: what was written is kept for this person only, and the task is gone until that day.
soon = str(date.today()+timedelta(days=3))
turn(key,"later",422); turn(key,"later",422,until=str(date.today()-timedelta(days=1)))
turn(key,"later",until=soon,said="They keep them, I think",covers=[new])
q = one(key); assert q["paused"] == soon and q["draft"]["said"] == "They keep them, I think" and q["draft"]["covers"] == [new] and task() == []
assert "I think" not in json.dumps(seen("chair")) and "I think" not in json.dumps(call("GET",f"/questions/item/{gallery}"))

# Taken up again. An answer for the new camera says nothing about the old one.
before = state()["revision"]
for wrong in (dict(said=" ",covers=[new]),dict(said="x",covers=[]),dict(said="x",covers=[other]),dict(said="x",covers=[gallery])):
    turn(key,"answer",422,**wrong)
stale = one(key); again = str(uuid4()); said = "The camera keeps them until the next upload. We tested it."
answer = dict(seen=stale["seen"],request=again,action="answer",said=said,covers=[new],base={p["ref"]:p["revision"] for p in stale["parts"]})
q = call("POST","/interview/"+key,answer,by="Robin"); assert parts(q) == {"New camera":"answered","Old camera":"open"} and q["state"] == "open" and q["draft"] is None and q["paused"] is None
assert call("POST","/interview/"+key,answer,by="Robin")["state"] == "saved" and len(one(key)["parts"][0]["claims"]) == 1, "the same request counts once"
call("POST","/interview/"+key,answer | dict(request=str(uuid4()),said="Something else"),409,"Robin")
assert state()["revision"] == before and "Still open: Old camera." in task()[0]["ask"]
told = call("GET",f"/questions/item/{old}",by="Altair"); assert told["notes"] == [] and [(g["name"],g["status"]) for g in told["gaps"]] == [("Old camera","open")]
told = call("GET",f"/questions/item/{new}",by="Altair"); assert [n["said"] for n in told["notes"]] == [said] and told["gaps"] == []
assert len(call("GET",f"/questions/item/{gallery}")["notes"]) == 1

# A correction replaces the own words, and the earlier ones stay in the history.
turn(key,"answer",said="It keeps them for one day.",covers=[new]); q = one(key); assert [c["said"] for c in q["parts"][0]["claims"]] == ["It keeps them for one day."]
with connect() as db:
    assert [r["said"] for r in db.execute("SELECT said FROM question_event WHERE question=%s AND action='answered' ORDER BY id",(key,))] == [said,"It keeps them for one day."]

# Not known is no answer. It leaves the tasks, the gap stays visible, and it can be asked again.
turn(key,"reopen",409); turn(key,"unknown",covers=[old]); assert one(key) is None and task() == []
mine = next(s for s in seen("chair")["sent"] if s["question"] == key); assert mine["state"] == "unknown" and parts(mine)["Old camera"] == "unknown"
assert call("GET",f"/questions/item/{old}")["gaps"][0]["status"] == "unknown"
call("POST","/interview/"+key,dict(seen=mine["seen"],request=str(uuid4()),action="reopen")); assert parts(one(key))["Old camera"] == "open"

# Passed on: the next person sees the question, the note and what was saved. Not what was only written down.
turn(key,"later",until=soon,said="My private guess about Kim",covers=[old])
turn(key,"pass",422); turn(key,"pass",422,party=str(uuid4())); moved = str(uuid4()); at = one(key)["seen"]
for _ in range(2):
    call("POST","/interview/"+key,dict(seen=at,request=moved,action="pass",party=kim,said="You built the old one"),by="Robin")
q = one(key,"Kim"); assert q["passed"]["to"] == "Kim" and q["passed"]["note"] == "You built the old one" and q["draft"] is None and "private guess" not in json.dumps([seen(n) for n in ("Kim","chair")])
assert parts(q) == {"New camera":"answered","Old camera":"open"} and one(key) is None and task() == [] and len(task("Kim")) == 1
turn(key,"answer",404,said="x",covers=[old])
turn(key,"pass",by="Kim",said="I only painted it"); assert one(key,"Kim") is None and one(key)["draft"]["said"] == "My private guess about Kim"
turn(key,"pass",party=kim)

# Two people, two statements. Nothing is averaged and nothing is lost: the question stays open until somebody decides.
turn(key,"answer",by="Kim",said="It loses them.",covers=[new,old])
q = one(key,"chair"); assert parts(q) == {"New camera":"conflict","Old camera":"answered"} and q["state"] == "open" and len(q["parts"][0]["claims"]) == 2
assert {n["differs"] for n in call("GET",f"/questions/item/{new}")["notes"]} == {True} and "different things about New camera" in task("Kim")[0]["ask"]
right = next(c["id"] for c in q["parts"][0]["claims"] if c["by"] == "Robin")
turn(key,"settle",403,"Kim",keep={new:right}); turn(key,"settle",422,"chair",keep={new:1}); turn(key,"settle",422,"chair",keep={old:right}); turn(key,"settle",422,"chair")
turn(key,"settle",by="chair",keep={new:right}); assert one(key,"chair") is None
done = next(s for s in seen("chair")["sent"] if s["question"] == key); assert done["state"] == "saved" and [c["said"] for p in done["parts"] for c in p["claims"]] == ["It keeps them for one day.","It loses them."]
# The same words from somebody else are no second statement.
key = ask(text="Is the dome dry?",parts=[],party=robin)["question"]; assert list(parts(one(key))) == ["Gallery"]

# The record changed after it was shown: nothing is saved until the person looked again. Old answers are marked.
q = one(key); now = state()["item"][gallery]; save("item",ref=gallery,name="Picture gallery",category=now["category"])
call("POST","/interview/"+key,dict(seen=q["seen"],request=str(uuid4()),action="answer",said="Yes",covers=[gallery],base={gallery:q["parts"][0]["revision"]}),409,"Robin")
key2 = ask(text="Who has the key?",parts=[gallery,new])["question"]; turn(key2,"answer",said="It hangs in the shed",covers=[gallery])
now = state()["item"][gallery]; save("item",ref=gallery,name="Gallery",category=now["category"]); assert next(p for p in one(key2)["parts"] if p["ref"] == gallery)["claims"][0]["changed"]
# What goes out of use needs no answer any more.
save("item",action="life",ref=new,life="retired",name="",category="",anyway=True); assert one(key2) is None

# Somebody who loses the role, or is no longer responsible, cannot answer. A question can be taken back or closed.
turn(key,"withdraw",403); turn(key,"useless"); assert one(key) is None
gone = ask(text="Where is the ladder?",parts=[])["question"]; q = one(gone); call("POST","/interview/"+gone,dict(seen=q["seen"],request=str(uuid4()),action="withdraw")); assert one(gone) is None
assert call("GET",f"/questions/item/{gallery}")["gaps"] == []


async def assistant():
    """The same conversation through an assistant: it reads and writes down, the person saves."""
    for action in ("install","enable"):
        call("POST","/apps/mcp/"+action,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))
    call("POST","/agents/personal",dict(revision=call("GET","/agents/personal")["revision"],on=True,days=30))
    keys = {n:call("POST","/me/assistants/keys",dict(program="Desk"),by=n)["token"] for n in ("Robin","Kim","Altair")}
    key = ask(text="How long is an upload?",parts=[gallery,old],relation="")["question"]
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url="http://localhost") as client:
        async def use(who, name, **arguments):
            r = await client.post("/mcp",json=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=arguments)),
                                  headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+keys[who]})
            result = r.json()["result"]; text = result["content"][0]["text"]
            return text if result.get("isError") else json.loads(text)
        q, = (await use("Robin","my_questions"))["questions"]; assert q["question"] == key and [t["status"] for t in q["things"]] == ["open","open"]
        assert (await use("Kim","my_questions"))["questions"] == [] and "does not include" in await use("Altair","my_questions") and "does not include" in await use("Altair","write_down",question=key,seen=0,said="x",true_for=[old])
        assert "no such question" in await use("Kim","write_down",question=key,seen=q["seen"],said="x",true_for=[old]) and "changed" in await use("Robin","write_down",question=key,seen=1,said="x",true_for=[old])
        assert "listed things" in await use("Robin","write_down",question=key,seen=q["seen"],said="x",true_for=[other]) and "Write down" in await use("Robin","write_down",question=key,seen=q["seen"],said=" ",true_for=[old])
        for _ in range(2):
            assert (await use("Robin","write_down",question=key,seen=q["seen"],said="About ten minutes",true_for=[old]))["status"] == "draft"
        with connect() as db:
            assert db.execute("SELECT count(*) AS n FROM question_event WHERE question=%s AND action='draft'",(key,)).fetchone()["n"] == 1
        # It counts for nobody yet, and nobody else learns of it.
        page = one(key); assert page["draft"]["via"] == "Desk" and page["seen"] == q["seen"] and parts(page)["Old camera"] == "open" and "ten minutes" not in json.dumps(seen("chair"))
        turn(key,"answer",said="About ten minutes",covers=[old]); claim, = next(p for p in one(key)["parts"] if p["ref"] == old)["claims"]; assert (claim["by"],claim["via"]) == ("Robin","Desk")
        # The next day it goes on where it stopped, in either place.
        q, = (await use("Robin","my_questions"))["questions"]; assert {t["name"]:t["status"] for t in q["things"]} == {"Gallery":"open","Old camera":"answered"} and q["written_down"] is None
        own = call("GET","/me/assistants",by="Robin")["programs"][0]; call("POST","/me/assistants",dict(way="key",program="Desk",state="read",revision=own["revision"]),by="Robin")
        assert "does not include" in await use("Robin","write_down",question=key,seen=q["seen"],said="x",true_for=[gallery]) and (await use("Robin","my_questions"))["questions"]
        call("POST","/me/assistants",dict(way="key",program="Desk",state="suggest",revision=call("GET","/me/assistants",by="Robin")["programs"][0]["revision"]),by="Robin")
        # Later: the assistant puts it aside, and the page shows until when. Only a day within a year.
        q = (await use("Robin","my_questions"))["questions"][0]; day = str(date.today()+timedelta(days=7))
        assert (await use("Robin","put_aside",question=q["question"],seen=q["seen"],until=day))["until"] == day and one(q["question"])["paused"] == day
        q = (await use("Robin","my_questions"))["questions"][0]; assert q["put_aside_until"] == day and "within the next year" in await use("Robin","put_aside",question=q["question"],seen=q["seen"],until=str(date.today()))
        assert "no such question" in await use("Kim","put_aside",question=q["question"],seen=q["seen"],until=day) and "changed" in await use("Robin","put_aside",question=q["question"],seen=99,until=day)
        # Something nobody asked for. It waits for the person alone, counts after they saved it, and twice is once.
        said = "The lens cap of the old one sticks in winter"
        first = await use("Robin","tell",item=gallery,said=said,true_for=[old]); assert first["status"] == "draft" and (await use("Robin","tell",item=gallery,said=said,true_for=[old]))["question"] == first["question"]
        mine_ = one(first["question"]); assert mine_["offered"] and mine_["draft"]["said"] == said and mine_["draft"]["covers"] == [old] and mine_["passed"] is None and [t for t in task() if "should be known" in t["title"]+t["ask"]]
        assert said not in json.dumps([seen("chair"),seen("Kim"),call("GET",f"/questions/item/{gallery}")]) and first["question"] not in json.dumps([seen("chair"),seen("Kim")])
        assert "No CI" in await use("Robin","tell",item=str(uuid4()),said="x") and "in use" in await use("Robin","tell",item=gallery,said="x",true_for=["nothing"]) and "does not include" in await use("Altair","tell",item=gallery,said="x")
        turn(first["question"],"answer",said=said,covers=[old]); assert said in json.dumps(await use("Robin","get_item",id=old)) and first["question"] not in json.dumps(await use("Robin","my_questions"))
        drop = (await use("Robin","tell",item=other,said="Not so sure"))["question"]; turn(drop,"useless"); assert "Not so sure" not in json.dumps(await use("Robin","get_item",id=other))
        # Where it can be looked up travels with the words: first only for the person, then with the saved answer.
        spot = "https://handbook.example.org/lens/care"
        noted = (await use("Robin","tell",item=gallery,said="Clean it with the blue cloth only",where=spot))["question"]; assert one(noted)["draft"]["where"] == spot and spot not in json.dumps([seen("chair"),call("GET",f"/questions/item/{gallery}")])
        turn(noted,"answer",said="Clean it with the blue cloth only",covers=[gallery],where=spot)
        n = next(n for n in call("GET",f"/questions/item/{gallery}")["notes"] if "blue cloth" in n["said"]); assert n["where"] == spot and spot in json.dumps(await use("Robin","get_item",id=gallery))
        noted = (await use("Robin","tell",item=gallery,said="The cloth hangs in the shed",where="Red folder, page 4"))["question"]
        for bad in ("https://box.example.org/f?token=abc","https://robin:owl@box.example.org/","x"*301):
            assert "Say in" in (r_ := await use("Robin","tell",item=gallery,said="y",where=bad)) or "key" in r_, bad
            turn(noted,"answer",422,said="The cloth hangs in the shed",covers=[gallery],where=bad)
        turn(noted,"answer",said="The cloth hangs in the shed",covers=[gallery],where="Red folder, page 4")
        # How two things are connected, with the evidence. No way is no proof.
        shelf = save("item",name="Picture shelf",category="Host")
        for thing in (old,shelf):
            save("relation",subject=gallery,name="depends on",target=thing)
        alone = save("item",name="Lonely lamp",category="Host")
        way = await use("Robin","find_path",start=old,end=shelf); assert way["connected"] and [s_["says"] for s_ in way["steps"]] == ["Gallery depends on Old camera","Gallery depends on Picture shelf"] and way["steps"][0]["evidence"] == "Checked"
        none = await use("Robin","find_path",start=old,end=alone); assert none["connected"] is False and none["steps"] == [] and "nobody recorded it" in none["unknown"] and "no CI" in await use("Robin","find_path",start=old,end=str(uuid4()))
        # Whoever loses the right to save loses this too, at the next question.
        less = {n:dict(p,role="reader") if n == "Robin" else p for n,p in people.items()}
        with patch.dict(os.environ,ACCOUNTS=json.dumps(less)):
            assert "does not include" in await use("Robin","my_questions")
        # An agent can ask about several things too, only within its part, and it reads what was said for which.
        who = call("POST","/graph/records",dict(type="entity",kind="Agent",name="Comet",evidence="Club decision",authority="Club"))
        group = call("POST","/agents/groups",dict(name="Writers",profile="maintain"))["group"]; call("POST","/agents/members",dict(agent=who["id"],group=group)); call("POST","/agents/charge",dict(agent=who["id"],party=robin))
        keys["Comet"] = call("POST","/agents/tokens",dict(agent=who["id"],device="desk",days=3))["token"]
        grant = lambda ref:call("POST","/graph/records",dict(type="delegation",source="entity:"+who["id"],target="item:"+ref,until="2099-01-01",policy="Ask people",evidence="Club decision",authority="Club"))
        grant(gallery); question = dict(item=gallery,question="Is the lens clean?",why="Pictures are dull")
        assert "No current delegation" in await use("Comet","ask_question",parts=[gallery,other],**question) and "not both" in await use("Comet","ask_question",parts=[gallery],fields=["loss"],**question)
        asked = (await use("Comet","ask_question",parts=[gallery,old],**question))["question"]; turn(asked,"answer",said="Yes, since May",covers=[old])
        got = next(a for a in (await use("Comet","get_answers"))["questions"] if a["question"] == asked); assert got["status"] == "open" and {p["item"]:(p["status"],p["words"]) for p in got["parts"]} == {gallery:("open",[]),old:("answered",["Yes, since May"])}
        assert "does not include" in await use("Comet","my_questions")
        item = await use("Comet","get_item",id=old); assert any(n["true_for"] == "Old camera" and n["words"] == "Yes, since May" for n in item["people_said"]["notes"])


asyncio.run(assistant())
print("PASS an answer counts for what it was said about, and the rest stays open")
