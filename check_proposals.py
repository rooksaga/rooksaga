"""Agents of an invented stargazing club propose. Only a person changes anything."""
import asyncio
import json
import os
from uuid import uuid4

import httpx

tenant, token = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(accounts))
from fastapi.testclient import TestClient
from core import callers
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,token),json=body)
    assert r.status_code == code, (path,r.status_code,r.text)
    return r.json()


def app_store(action, code=200):
    revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]
    return call("POST","/apps/mcp/"+action,dict(revision=revision),code)


def save(kind, **values):
    return call("POST","/inventory",dict(revision=call("GET","/inventory")["revision"],kind=kind,reason=values.pop("reason","Checked"),**values)).get("ref")


def agent(name):
    return call("POST","/graph/records",dict(type="entity",kind="Agent",name=name,evidence="Club decision",authority="Club"))


def rpc(client, bearer, method="tools/call", params=None):
    return client.post("/mcp",json=dict(jsonrpc="2.0",id=1,method=method,params=params or {}),
                       headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+bearer})


async def ask(client, bearer, tool, /, **arguments):
    r = await rpc(client,bearer,params=dict(name=tool,arguments=arguments))
    assert r.status_code == 200, (tool,r.status_code,r.text)
    result = r.json()["result"]
    text = result["content"][0]["text"]
    return text if result.get("isError") else json.loads(text)


dome = save("place",name="Dome")
site = save("item",name="Star gallery",category="Technical service",reason="Shows star photos",place=dome)
host = save("item",name="Gallery host",category="Virtual machine",reason="Runs the gallery")
other = save("item",name="Weather mast",category="Host",reason="Measures wind")
lamp = save("item",name="Red lamp",category="Host",reason="Lights the path")
save("relation",subject=site,name="depends on",target=host)
robin = call("POST","/directory",dict(kind="user",name="Robin"))["id"]
guide = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Gallery guide",markdown="Restart it.",steward=robin,
             links=[dict(kind="item",ref=site)]))["article"]
mast = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Lamp guide",markdown="Switch it on.",steward=robin,
            links=[dict(kind="item",ref=lamp)]))["article"]
helper, reader = agent("Comet"), agent("Halley")


def item(key):
    return call("GET","/inventory")["item"][key]


def rows():
    with connect() as db:
        return [db.execute(f"SELECT count(*) AS n FROM {t} WHERE tenant=%s",(tenant,)).fetchone()["n"] for t in ("inventory_revision","knowledge_revision")]


def delegate(target, **more):
    return call("POST","/graph/records",dict(type="delegation",source="entity:"+helper["id"],target=target,until="2099-01-01",
                policy="Propose draft",evidence="Club decision",authority="Club")|more)


async def main():
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url="http://localhost") as client:
        app_store("install"); app_store("enable")
        crew = call("POST","/agents/groups",dict(name="Writers",profile="maintain"))
        crew = next(g["grp"] for g in call("GET","/agents/access")["groups"] if g["name"] == "Writers")
        call("POST","/agents/members",dict(agent=helper["id"],group=crew)); call("POST","/agents/members",dict(agent=reader["id"],group=callers.STARTER))
        for a in (helper,reader): call("POST","/agents/charge",dict(agent=a["id"],party=robin))
        key, small = (call("POST","/agents/tokens",dict(agent=a["id"],device="desk",days=3))["token"] for a in (helper,reader))
        def said(answer):
            assert isinstance(answer,dict), answer
            return answer

        # A reading agent neither sees nor reaches the tools.
        names = {t["name"]:t["annotations"]["readOnlyHint"] for t in (await rpc(client,key,"tools/list")).json()["result"]["tools"]}
        assert {n for n,read in names.items() if not read} == {"propose_change","propose_article","propose_article_change","add_evidence","send_feedback","answer_feedback","ask_question","suggest_fields","withdraw_question","answer_lookup","add_to_incident"}
        assert not {"propose_change","get_proposal","list_choices"} & {t["name"] for t in (await rpc(client,small,"tools/list")).json()["result"]["tools"]}
        retire = dict(action="retire_item",item=host,revision=item(host)["revision"],reason="Not used",evidence="Switched off since May")
        assert "does not include" in await ask(client,small,"propose_change",**retire)

        # The role alone is not enough. A delegation says for which part.
        assert "No current delegation" in await ask(client,key,"propose_change",**retire)
        assert said(await ask(client,key,"list_choices"))["may_propose_for"] == [] == said(await ask(client,key,"list_choices"))["may_ask_about"]
        call("POST","/graph/records",dict(type="delegation",source="entity:"+helper["id"],target="item:"+site,until="2099-01-01",policy="Propose draft",evidence="x",authority="x"),403,by="Robin")
        delegate("item:"+site)
        before = rows()
        assert "No current delegation" in await ask(client,key,"propose_change",**retire|dict(item=other,revision=item(other)["revision"]))
        assert "revision" in await ask(client,key,"propose_change",**retire|dict(revision=1))
        assert "evidence" in await ask(client,key,"propose_change",**retire|dict(evidence=" "))
        assert "Choose one of" in await ask(client,key,"propose_change",**retire|dict(action="delete_item"))
        assert "already exists" in await ask(client,key,"propose_change",action="add_link",item=site,revision=item(site)["revision"],relationship="depends on",target=host,reason="r",evidence="e")
        assert "list" in await ask(client,key,"propose_change",action="add_link",item=site,revision=item(site)["revision"],relationship="is friends with",target=other,reason="r",evidence="e")

        # What the item relies on belongs to the part. Nothing changes while it waits.
        seen = [call("GET",p) for p in ("/inventory","/knowledge/gaps","/inventory/impact/"+host)]
        first = said(await ask(client,key,"propose_change",**retire))
        assert first["what"] == "Retire Gallery host" and first["status"] == "waiting"
        assert "waits already" in await ask(client,key,"propose_change",**retire)
        assert rows() == before and seen == [call("GET",p) for p in ("/inventory","/knowledge/gaps","/inventory/impact/"+host)]
        t = next(t for t in call("GET","/tasks")["tasks"] if t["kind"] == "proposal")
        assert t["title"] == "Retire Gallery host" and t["page"] == "Proposals"
        page = call("GET","/proposals",by="Altair")
        assert not page["manager"] and page["open"][0]["by"] == "agent:"+helper["id"] and page["open"][0]["part"] == "Star gallery" and page["open"][0]["left"]
        assert call("GET","/people/names")["agent:"+helper["id"]] == "Comet"
        assert call("GET","/proposals",by="elsewhere")["open"] == []

        # Only an administrator decides, once, and a rejection has a reason that the agent can read.
        path = "/proposals/"+first["proposal"]
        for person in ("Robin","Altair","elsewhere"):
            call("POST",path,dict(outcome="accepted"),403,by=person)
        call("POST",path,dict(outcome="rejected"),422)
        # Feedback that waits for a proposal moves on with it, and only with an open one.
        def wish(text, proposal, code=200):
            f = call("POST","/feedback",dict(kind="idea",target_kind="item",target=site,revision=item(site)["revision"],text=text),by="Altair")["id"]
            call("POST",f"/feedback/{f}/stage",dict(seen=0,stage="acknowledged"),by="Robin")
            seen_now = next(x for x in call("GET","/feedback")["feedback"] if x["id"] == f)["seen"]
            call("POST",f"/feedback/{f}/stage",dict(seen=seen_now,stage="planned",proposal=proposal),code,by="Robin"); return f
        at = lambda f,by="Altair":next(x for x in call("GET","/feedback",by=by)["feedback"] if x["id"] == f)
        assert [p["id"] for p in call("GET","/feedback")["proposals"]] == [first["proposal"]] and call("GET","/feedback",by="Altair")["proposals"] == []
        waits, plain = wish("Switch it off",first["proposal"]), wish("Paint it",""); wish("Something",str(uuid4()),422)
        call("POST",path,dict(outcome="rejected",reason="It runs again in spring."))
        assert at(waits)["stage"] == "acknowledged" and at(plain)["stage"] == "planned"; wish("Too late",first["proposal"],422)
        call("POST",path,dict(outcome="accepted"),409)
        answer = said(await ask(client,key,"get_proposal",id=first["proposal"]))["proposals"][0]
        assert answer["status"] == "rejected" and answer["answer"] == "It runs again in spring."
        assert "It runs again in spring." in await ask(client,key,"propose_change",**retire)
        assert rows() == before and "does not include" in await ask(client,small,"get_proposal")

        # Accepting runs the normal save. The history names both.
        link = dict(action="add_link",item=site,revision=item(site)["revision"],relationship="depends on",target=other,reason="Needs wind data",evidence="Settings page")
        second = said(await ask(client,key,"propose_change",**link))
        waits = wish("Connect the mast",second["proposal"])
        # A connection is said in plain words, wherever somebody decides about it.
        a, b = item(site)["name"], item(other)["name"]; plainly = f"{a} needs {b} to work. If {b} fails, {a} fails too."
        assert next(p for p in call("GET","/proposals")["open"] if p["id"] == second["proposal"])["rows"] == [["It would mean",plainly]]
        from core import words; assert words.link("routes to","gate","{a} album","album.example.org") == ["Visitors of album.example.org reach gate first. It passes them on to {a} album.","If gate fails, nobody gets to {a} album this way."] and words.link("x-own","a","b") == []
        ref = call("POST","/proposals/"+second["proposal"],dict(outcome="accepted"))["ref"]
        assert at(waits)["says"] == "Done" and at(waits)["steps"][-1]["said"] == "The change is made." and at(plain)["stage"] == "planned"
        edge = call("GET","/inventory")["relation"][ref]
        assert edge["active"] and edge["target"] == other
        past = call("GET","/inventory/history/relation/"+ref)[0]
        assert past["actor"] == "chair" and past["proposed_by"] == "agent:"+helper["id"]
        assert call("GET","/inventory/history/item/"+site)[0]["proposed_by"] is None
        assert said(await ask(client,key,"get_proposal",id=second["proposal"]))["proposals"][0]["status"] == "accepted"

        # A record that changed meanwhile is not overwritten.
        third = said(await ask(client,key,"propose_change",action="undo_link",item=site,revision=item(site)["revision"],relationship="depends on",target=other,reason="Wrong",evidence="Looked again"))
        old = item(other)
        save("item",ref=other,name="Weather mast",category=old["category"],reason="Measures wind and rain")
        assert call("GET","/proposals")["open"][0]["changed"]
        assert "changed" in call("POST","/proposals/"+third["proposal"],dict(outcome="accepted"),409)["detail"]
        assert call("GET","/inventory")["relation"][ref]["active"]
        call("POST","/proposals/"+third["proposal"],dict(outcome="rejected",reason="Changed meanwhile"))

        # A new item needs a delegation for its class or place. The same rules as on the page count.
        new = dict(action="create_item",name="Star camera",class_id="Host",place_id=dome,purpose="Takes photos",reason="Found it",evidence="Label",facts={"memory_bytes":4096})
        assert "No current delegation" in await ask(client,key,"propose_change",**new)
        place = delegate("place:"+dome)
        assert "whole number" in await ask(client,key,"propose_change",**new|dict(facts={"memory_bytes":"much"}))
        # What a person bought is an asset. As a fact of a CI nobody would find it.
        assert "belongs to an asset" in await ask(client,key,"propose_change",**new|dict(facts={"purchase_date":"2026-01-02"})) and len(call("GET","/proposals")["open"]) == 0
        fourth = said(await ask(client,key,"propose_change",**new|dict(name="Star Gallery")))
        shown = call("GET","/proposals")["open"][0]
        assert shown["similar"] == [dict(id=site,name="Star gallery")] and shown["purpose"] == "Takes photos" and shown["place"] == "Dome"
        # What would be saved is shown as on every card. A corrected value counts, and it can be taken back.
        assert shown["card"]["values"] == [dict(attribute="memory_bytes",before=None,after=4096)] and ["Name",None,"Star Gallery"] in shown["card"]["lines"], shown["card"]
        path = "/proposals/"+fourth["proposal"]
        call("POST",path,dict(outcome="accepted",values=dict(cpu_count=2)),422)
        made = call("POST",path,dict(outcome="accepted",values=dict(memory_bytes=8192)))
        assert item(made["ref"])["fields"] == {"memory_bytes":8192} and made["answers"]
        assert "stays decided" in call("POST","/tasks/undo",dict(answers=made["answers"]))["said"] and item(made["ref"])["life"]["state"] == "retired"

        # Articles become drafts. The agent cannot publish, and one draft at a time.
        change = dict(id=guide,revision=1,markdown="Restart it twice.",reason="One restart is not enough")
        assert "No current delegation" in await ask(client,key,"propose_article_change",**change|dict(id=mast))
        assert "current publication" in await ask(client,key,"propose_article_change",**change|dict(revision=2))
        assert said(await ask(client,key,"propose_article_change",**change))["revision"] == 2
        assert "pending draft" in await ask(client,key,"propose_article_change",**change)
        assert said(await ask(client,key,"get_article",id=guide))["article_text"]["markdown"] == "Restart it."
        with connect() as db:
            row = db.execute("SELECT * FROM knowledge_revision WHERE article=%s ORDER BY revision DESC LIMIT 1",(guide,)).fetchone()
        assert row["author"] == "agent:"+helper["id"] and row["delegation"] and "not enough" in row["note"] and row["status"] == "draft" and not row["approved_by"]
        assert "No current delegation" in await ask(client,key,"propose_article",items=[lamp],title="Lamp",markdown="x",reason="Gap")
        assert "No current delegation" in await ask(client,key,"propose_article",items=[host,lamp],title="Both",markdown="x",reason="Gap"), "all of them have to be in reach"
        fresh = said(await ask(client,key,"propose_article",items=[host],title="Host guide",markdown="Back up first.",reason="No guide yet"))
        assert said(await ask(client,key,"get_proposal",id=fresh["article"]))["proposals"][0]["status"] == "waiting"
        assert "no published article" in await ask(client,key,"get_article",id=fresh["article"])
        call("POST","/knowledge/articles",dict(article=fresh["article"],revision=1,status="published",title="Host guide",markdown="Back up first.",steward=robin,links=[dict(kind="item",ref=host)]))
        assert said(await ask(client,key,"get_proposal",id=fresh["article"]))["proposals"][0]["status"].startswith("accepted")
        assert "Unexpected" in str(await ask(client,key,"propose_article",items=[host],title="x",markdown="x",reason="x",status="published")) or \
            next(d for d in call("GET","/knowledge/articles")["latest"] if d["title"] == "x")["status"] == "draft"

        # Changes and drafts count together. At the limit nothing new comes in, but a better version of an own draft does.
        from core import proposals
        waits = sum(p["status"] == "waiting" for p in said(await ask(client,key,"get_proposal"))["proposals"]); own_draft = said(await ask(client,key,"propose_article",items=[host],title="Night plan",markdown="Dim it.",reason="Asked for"))
        most, proposals.MOST_OPEN = proposals.MOST_OPEN, waits+1
        for tool,values in (("propose_article",dict(items=[host],title="One more",markdown="x",reason="Gap")),("propose_change",new|dict(name="One more"))):
            assert "wait already" in await ask(client,key,tool,**values), tool
        proposals.MOST_OPEN = most; assert own_draft["status"] == "waiting"
        # Every value that does not fit is named as the tool calls it, with the reason.
        long = await ask(client,key,"propose_article_change",id=guide,revision=1,markdown="x",reason="y"*451); assert "reason (" in long and "450" in long, long

        # An ended delegation and a retired agent stop at once.
        call("POST","/graph/records",dict(type="delegation",source="entity:"+helper["id"],target="place:"+dome,until="2099-01-01",policy="Propose draft",
             evidence="Ended",authority="Club",id=place["id"],revision=1,active=False))
        assert "No current delegation" in await ask(client,key,"propose_change",**new)
        log = call("GET","/agents/access")["calls"]
        # The person who judges whether an agent helps sees how its proposals were decided.
        work = call("GET","/agents/access"); own = work["work"][helper["id"]]; assert own["accepted"] >= 2 and own["rejected"] >= 1, own
        assert {w["key"]:w["profiles"] for w in work["ways"]} == {"find-cause":["consult","maintain","personal"],"keep-content":["maintain","personal"],"device-updates":["maintain"]}
        told = said(await ask(client,key,"about",way="keep-content")); assert "quote both statements" in told["how_to"] and set(told["ways"]) == {"find-cause","keep-content","device-updates"}
        assert "how_to" not in said(await ask(client,small,"about",way="keep-content")) and set(said(await ask(client,small,"about"))["ways"]) == {"find-cause"}
        assert {"refused","not allowed"} & {c["outcome"] for c in log} and "Settings page" not in json.dumps(log)
        call("POST","/graph/records",dict(type="entity",kind="Agent",name="Comet",evidence="Gone",authority="Club",id=helper["id"],revision=1,active=False))
        assert (await rpc(client,key,"tools/list")).status_code == 401
        assert call("GET","/people/names")["agent:"+helper["id"]] == "Comet"


asyncio.run(main())
print("PASS agents propose for their part only, and a person decides")
