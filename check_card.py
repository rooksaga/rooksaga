"""An invented observatory. Somebody tells their assistant "I look after both", and decides with a button on a card in the chat."""
import asyncio
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Kim="administrator",Robin="reviewer").items()}))
import mcp_server
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def item(name):
    return call("POST","/inventory",dict(kind="item",reason="Checked",revision=call("GET","/inventory")["revision"],name=name,category="Host"))["ref"]


def person(name, by):
    call("GET","/auth/me",by=by)
    row = next(a for a in call("GET","/people/accounts") if a["account"] == by)
    if row["state"] == "linked" and name == by:
        return
    if row["state"] == "linked":
        row = call("POST","/people/accounts",dict(account=by,revision=row["id"],action="unlink")) and next(a for a in call("GET","/people/accounts") if a["account"] == by)
    call("POST","/people/accounts",dict(account=by,revision=row["id"],action="new",name=name))


def owner(ref):
    return call("GET","/handover/item/"+ref)["name"]


def tasks(by="chair"):
    return [t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == "care" and t["mine"]]


for action in ("install","enable"):
    call("POST","/apps/mcp/"+action,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))
call("POST","/agents/personal",dict(revision=call("GET","/agents/personal")["revision"],on=True,days=30))
person("Sky Bright","chair"); person("Kim","Kim"); person("Robin","Robin")
dome, lamp, gate, shed = (item(n) for n in ("Dome","Lamp","Gate","Shed"))
key = {by:call("POST","/me/assistants/keys",dict(program="Desk"),by=by)["token"] for by in ("chair","Kim","Robin")}


def leave(state, by="chair"):
    row = next(p for p in call("GET","/me/assistants",by=by)["programs"])
    call("POST","/me/assistants",dict(way="key",program="Desk",state=state,revision=row["revision"]),by=by)


async def main():
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url="http://localhost") as client:
        async def rpc(method, by="chair", **params):
            r = await client.post("/mcp",json=dict(jsonrpc="2.0",id=1,method=method,params=params),headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+key[by]})
            return r.json()["result"]

        async def use(tool, by="chair", **values):
            r = await rpc("tools/call",by,name=tool,arguments=values)
            text = r["content"][0]["text"]
            return text if r.get("isError") else json.loads(text)

        async def tools(by="chair"):
            return {t["name"]:t for t in (await rpc("tools/list",by))["tools"]}

        press = lambda d,answer="yes",by="chair",**v:use("answer_card",by,**(dict(id=d["id"],seen=d["seen"],answer=answer) | v))

        # The card is one page that loads nothing. Its button belongs to the card and not to the model.
        leave("accept"); leave("accept","Kim"); known = await tools(); ui = known["look_after"]["_meta"]["ui"]
        assert ui["resourceUri"] == mcp_server.CARD_AT and known["answer_card"]["_meta"]["ui"]["visibility"] == ["app"] and known["answer_card"]["annotations"]["destructiveHint"]
        page = (await rpc("resources/read",uri=ui["resourceUri"]))["contents"][0]
        assert page["mimeType"] == "text/html;profile=mcp-app" and "http" not in page["text"] and "--ground:" in page["text"] and "/*LOOK*/" not in page["text"] and "innerHTML" not in page["text"]
        # Somebody who is no administrator and looks after nothing says it on the page.
        assert not {"look_after","answer_card"} & set(await tools("Robin")) and "does not include" in await use("look_after","Robin",items=[dome],said="Mine")

        # One sentence for two CIs. Nothing is saved before the button, and it waits under My tasks as well.
        first = await use("look_after",items=[dome,lamp,dome],said="I am responsible for both.")
        assert (first["status"],first["card"],first["person"],first["what"]) == ("waiting",True,"Sky Bright","Sky Bright looks after these 2 CIs")
        assert [(i["name"],i["now"]) for i in first["items"]] == [("Dome",""),("Lamp","")] and not owner(dome)
        [t] = tasks(); assert "You told your assistant" in json.dumps(t) and "I am responsible for both." in t["note"] and t["care"] == first["id"], t
        assert (await use("look_after",items=[lamp,dome],said="Both"))["id"] == first["id"] and "asked already" in await use("look_after",items=[dome,gate],said="And the gate")
        # Only the own assistant, and only what was shown.
        assert "No suggestion of yours" in (r := await press(first,by="Kim")), r
        assert "Something changed" in await press(first,seen="x")
        assert not owner(dome)
        # Behind its link the same: complete, only for the person who said it, and only what was shown.
        see = call("GET","/waiting/"+first["id"]); assert see["kind"] == "care" and see["may"] and see["seen"] == first["seen"] and see["said"] == "I am responsible for both."
        call("GET","/waiting/"+first["id"],by="Kim",code=404); call("POST","/waiting/"+first["id"],dict(outcome="accepted",seen=see["seen"]),by="Kim",code=404); call("POST","/waiting/"+first["id"],dict(outcome="accepted",seen="x"),code=409)
        hut = item("Hut"); third = await use("look_after",items=[hut],said="And the hut"); see = call("GET","/waiting/"+third["id"]); call("POST","/waiting/"+third["id"],dict(outcome="accepted",seen=see["seen"])); assert owner(hut) == "Sky Bright" and not owner(dome)
        call("GET","/waiting/"+third["id"],code=409)
        assert await press(first) == {"saved":True} and (owner(dome),owner(lamp)) == ("Sky Bright","Sky Bright") and not tasks()
        assert "decided already" in await press(first)
        assert (await use("look_after",items=[dome],said="Mine"))["status"] == "known"
        assert "Sky Bright said so and confirmed it" in json.dumps(call("GET","/graph/records")) if web.get("/graph/records",auth=("chair",login)).status_code == 200 else True

        # The card names who has it now. If that changes in between, the button saves nothing.
        other = await use("look_after","Kim",items=[dome,gate],said="I take these"); assert [i["now"] for i in other["items"]] == ["Sky Bright",""]
        # Reject changes nothing and ends the task.
        assert await press(other,"no","Kim") == {"saved":True} and owner(dome) == "Sky Bright" and not owner(gate) and not tasks("Kim")
        late = await use("look_after","Kim",items=[gate],said="The gate"); assert len(tasks("Kim")) == 1
        with patch.dict(os.environ,{}):
            from shared_graph import Record, save
            from auth import Principal
            with connect() as db:
                me = str(next(a for a in call("GET","/people/accounts") if a["account"] == "chair")["person"])
                save(db,Principal(tenant,"chair","chair","administrator"),Record(type="relationship",name="accountable for",source="directory:"+me,target="item:"+gate,evidence="Agreed",authority="Club"))
        assert "Something changed" in await press(late,by="Kim") and owner(gate) == "Sky Bright" and len(tasks("Kim")) == 1

        # Without "save what I accept" the card only leads to the page.
        leave("suggest"); shy = await use("look_after",items=[shed],said="The shed too"); assert shy["card"] is False and "answer_card" not in await tools()
        assert "does not include" in await press(shy) and not owner(shed)
        call("POST","/handover/"+shy["id"],dict(answer="yes")); assert owner(shed) == "Sky Bright"
        leave("read"); assert "look_after" not in await tools()
        leave("suggest")
        # Somebody else: that one is asked, under the name the person said, and only they can answer. No button stands for them.
        leave("accept"); tent = item("Tent"); asked = await use("look_after",items=[tent],said="Kim should help with it",duty="support",who="kim")
        assert (asked["status"],asked["what"]) == ("asked","Kim helps with this CI") and "card" not in asked and "seen" not in asked and not owner(tent), asked
        assert "already" in await use("look_after",items=[tent],said="Again",duty="support",who="Kim") and "whom they mean" in await use("look_after",items=[tent],said="He",who="Someone")
        r = await press(dict(id=asked["id"],seen="x")); assert "Somebody else" in str(r), r; call("GET","/waiting/"+asked["id"],by="Kim",code=404); call("POST","/handover/"+asked["id"],dict(answer="yes"),403)
        [t] = [t for t in tasks("Kim") if t["care"] == asked["id"]]; assert "You told your assistant" not in json.dumps(t) and "Sky Bright" in json.dumps(t), t
        call("POST","/handover/"+asked["id"],dict(answer="yes"),by="Kim"); d = (await use("get_item",id=tent))["responsibilities"]
        assert d["support"]["name"] == "Kim" and d["support"]["may_decide"] == ["Kim"] and d["owner"]["may_decide"] == [] and [s["name"] for s in d["if_it_fails"]["steps"]] == ["Kim"], d
        assert "chosen for a service" in await use("look_after",items=[tent],said="x",duty="steward")

        # Robin has the reviewer role. With a responsibility the own assistant suggests and decides for exactly that, and it never takes one.
        club = call("POST","/inventory",dict(kind="item",reason="Checked",revision=call("GET","/inventory")["revision"],name="Club evenings",category="Business service"))["ref"]
        call("POST","/inventory",dict(kind="relation",subject=club,name="depends on",target=tent,reason="Checked",revision=call("GET","/inventory")["revision"]))
        call("POST","/me/assistants",dict(way="key",program="Desk",state="accept",revision=next(p for p in call("GET","/me/assistants",by="Robin")["programs"])["revision"]),403,"Robin")
        made = await use("look_after",items=[club],said="Robin runs them",who="Robin"); call("POST","/handover/"+made["id"],dict(answer="yes"),by="Robin"); leave("accept","Robin")
        assert {"propose_ci_change","propose_article","decide_proposal","look_after"} <= set(await tools("Robin"))
        assert not {"propose_asset","propose_contract","propose_together","propose_locations","list_contracts_and_assets","point_out_same"} & set(await tools("Robin")) and "what they look after" in (await use("about","Robin"))["may"]
        rev = lambda i:call("GET","/inventory")["item"][i]["revision"]; change = lambda i,**v:use("propose_ci_change","Robin",id=i,revision=rev(i),changes=dict(purpose="Members meet here"),reason="Clearer",evidence="Robin said so")
        assert "does not look after" in await change(gate); mine = await change(club); whole = await use("review_proposal","Robin",id=mine["proposal"])
        assert (await use("decide_proposal","Robin",id=mine["proposal"],decision="accepted",seen=whole["seen"],words="Yes, save it"))["outcome"] == "accepted" and call("GET","/inventory")["item"][club]["reason"] == "Members meet here"
        assert "does not look after" in await use("propose_change","Robin",action="add_link",reason="x",evidence="x",item=club,revision=rev(club),relationship="depends on",target=gate)
        assert "does not look after" in await use("propose_change","Robin",action="create_item",reason="x",evidence="x",name="New thing",class_id="Host",purpose="Something")
        r = await use("propose_article","Robin",title="The gate",markdown="Text",reason="x",items=[gate]); assert "does not look after" in r, r
        text = await use("propose_article","Robin",title="Before the evening",markdown="1. Open the tent",reason="New members ask",items=[club]); whole = await use("review_proposal","Robin",id=text["article"])
        assert (await use("decide_proposal","Robin",id=text["article"],decision="accepted",seen=whole["seen"],words="Publish it"))["outcome"] == "accepted"
        assert "Nobody takes" in await use("look_after","Robin",items=[gate],said="Mine now") and "Only the person who looks after it" in await use("look_after","Robin",items=[gate],said="Kim",who="Kim")
        r = await use("look_after","Robin",items=[club],said="Kim keeps the texts",duty="steward",who="Kim"); assert r["status"] == "asked", r
        assert "page" in await use("my_tasks","Robin")
        # The setting ends it at once, also for a connection that exists.
        call("POST","/duties/decides",dict(decides=False)); assert "propose_ci_change" not in await tools("Robin") and "does not include" in await change(club)
        assert "Only editors" in (await use("get_item",id=club))["responsibilities"]["note"]; call("POST","/duties/decides",dict(decides=True))
        for wrong in (dict(items=[],said="x"),dict(items=[uuid4().hex],said="x"),dict(items=[dome],said=" "),dict(items=["x"],said="x"),dict(items=[uuid4().hex for _ in range(21)],said="x")):
            assert isinstance(await use("look_after",**wrong),str), wrong


asyncio.run(main())
print("PASS a button in the chat saves exactly what it shows, only for its own person")
