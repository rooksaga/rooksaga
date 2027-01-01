"""Two types of agents in an invented stargazing club. A personal one has the rights of its person and only suggests. A machine has those of its group."""
import asyncio
import json
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps({"chair":dict(tenant=tenant,token=login,role="administrator")}))
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from core import callers, extensions, groups
import logs
from core import people
import personal

from api import app, connect, identity
from core.rights import Principal

web = TestClient(app)
HOME, ISSUER = "https://login.example.org/application/o/web/", "https://login.example.org/application/o/agents/"
KEY = rsa.generate_private_key(public_exponent=65537,key_size=2048)
PUBLIC = jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key(),as_dict=True) | dict(kid="demo",use="sig")
ENV = dict(AUTH_PLUGIN="oidc",OIDC_ISSUER=HOME,OIDC_ORIGIN="https://club.example.org",OIDC_CLIENT_ID="web",OIDC_CLIENT_SECRET="fixture",
           OIDC_GROUP="observers",OIDC_READER_GROUP="visitors",OIDC_ADMIN_GROUP="board",OIDC_AGENT_GROUP="robots",OIDC_TENANT=tenant)
SKY, VEGA = HOME+"#7", HOME+"#8"


def call(method, path, body=None, code=200):
    r = web.request(method,path,auth=("chair",login),json=body,headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def page(account, method, path, body=None, code=200, role="administrator"):
    """The same page as this person sees it after signing in at the provider."""
    app.dependency_overrides[identity] = lambda:Principal(tenant,account,"sky",role)
    try:
        return call(method,path,body,code)
    finally:
        app.dependency_overrides.pop(identity)


def store(action):
    call("POST","/apps/mcp/"+action,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))


def save(kind, **v):
    return call("POST","/inventory",dict(revision=call("GET","/inventory")["revision"],kind=kind,reason="Checked",**v)).get("ref")


def signed(sub="7", groups=("board",)):
    """An access token of the provider, as a machine agent with an account of its own gets it."""
    now = int(time.time())
    return jwt.encode(dict(iss=ISSUER,sub=sub,aud="agents",azp="agents",scope="openid profile",groups=list(groups),iat=now,exp=now+3000,preferred_username="sky@club.example"),
                      KEY,algorithm="RS256",headers={"kid":"demo"})


def person(sub="7", role="administrator", name="sky"):
    """Somebody whose last sign-in gave this role. Each program that asks for them has a connection of its own."""
    return HOME+"#"+sub, role, name


connected = {}


def token_of(who, program="Claude-User/1.0"):
    if isinstance(who,str):
        return who
    (account, role, name), label = who, program.split("/")[0] or "No name"
    with connect() as db:
        groups.remember(db,Principal(tenant,account,name,role),role,[])
        if (account,label) not in connected:
            connected[account,label] = personal.PREFIX+uuid4().hex
            db.execute("INSERT INTO personal_key(tenant,key_hash,account,name,program,expires_at) VALUES (%s,%s,%s,%s,%s,now()+interval '300 days')",(tenant,callers.digest(connected[account,label]),account,name,label))
    return connected[account,label]


def provider(self, request):
    return httpx.Response(200,json={"keys":[PUBLIC]} if str(request.url).endswith("keys") else dict(issuer=ISSUER,jwks_uri=ISSUER+"keys"),request=request)


store("install"); store("enable")
dome = save("item",name="Dome",category="Host")
robin, sky = (call("POST","/directory",dict(kind="user",name=n))["id"] for n in ("Robin","Sky Bright"))
guide = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Dome guide",markdown="Close it.",steward=robin,links=[dict(kind="item",ref=dome)]))["article"]
comet = call("POST","/graph/records",dict(type="entity",kind="Agent",name="Comet",evidence="Club decision",authority="Club"))["id"]
with connect() as db:
    people.write(db,tenant,SKY,"sky","linked",sky,"chair")


async def main():
    shown = dict(host="dome",minutes=60,read=1,full=False,rows=[dict(text="Disk is full",where="app",level="error",count=1,last=datetime.now(timezone.utc))],more=0,hidden=0)
    asked = []
    def look(connect, tenant, ref, minutes, who):
        asked.append((ref,minutes,who)); return shown, None
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url="http://localhost") as client:
        with patch.dict(os.environ,ENV), patch.object(httpx.HTTPTransport,"handle_request",provider), patch.object(logs,"look",look):
            call("POST","/agents/provider",dict(revision=call("GET","/agents/access")["revision"],client_id="agents",issuer=ISSUER))

            rules = lambda **v:call("POST","/agents/personal",dict(revision=call("GET","/agents/personal")["revision"],on=True,days=30) | v)

            async def rpc(token, method="tools/call", program="Claude-User/1.0", **params):
                return await client.post("/mcp",json=dict(jsonrpc="2.0",id=1,method=method,params=params),
                                         headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+token_of(token,program),"User-Agent":program})

            async def ask(token, name, /, program="Claude-User/1.0", **arguments):
                r = await rpc(token,name=name,arguments=arguments,program=program)
                if r.status_code != 200:
                    return r.status_code
                result = r.json()["result"]; text = result["content"][0]["text"]
                return text if result.get("isError") else json.loads(text)

            async def tools(token, program="Claude-User/1.0"):
                return {t["name"] for t in (await rpc(token,"tools/list",program=program)).json()["result"]["tools"]}

            # Each person's assistant has what this person has, by the role of this moment.
            # Off until an administrator allows it, and off again at once.
            assert await ask(person(),"about") == 401 and not page(SKY,"GET","/me/assistants")["on"]
            # An administrator can allow it from the page itself. Everybody else reads whom to ask.
            assert page(SKY,"GET","/me/assistants")["rules"]["ready"] and page(SKY,"GET","/me/assistants",role="reader")["rules"] is None
            page(SKY,"POST","/me/assistants/keys",dict(program="Desk"),409)
            for wrong in (dict(days=12),dict(days="30"),dict(on="yes")): call("POST","/agents/personal",dict(revision=call("GET","/agents/personal")["revision"],on=True,days=30) | wrong,422)
            call("POST","/agents/personal",dict(revision=1,on=True,days=30),409); rules(); page(SKY,"GET","/agents/personal",code=403,role="reviewer")
            reads = {"about","explain_term","search","get_item","get_article","get_context","find_path","list_gaps","browse","get_live_state","my_tasks","list_incidents"} | set(extensions.tools_said())
            mine, small = person(), person("8","reader","vega")
            acts = {"report_incident","add_to_incident"}
            assert await tools(mine) == reads | acts | {"my_questions","write_down","put_aside","tell","look_after","read_log","send_feedback","list_choices","propose_change","propose_asset","propose_contract","list_contracts_and_assets","propose_contract_change","propose_asset_change","propose_ci_change","propose_together","propose_locations","propose_who_may_use","propose_one_is_enough","point_out_same","propose_article","propose_article_change","get_proposal","review_proposal"}
            assert await tools(small) == reads | acts | {"send_feedback"} and await tools(person("8","reviewer","vega")) == reads | acts | {"send_feedback","my_questions","write_down","put_aside","tell"}
            hello = await ask(mine,"about"); assert (hello["profile"],hello["acting_as"],hello["signed_in_with"]) == ("personal","assistant of a person","key") and "suggests" in hello["may"]
            assert set(hello["ways"]) == {"find-cause","keep-content"} and set((await ask(small,"about"))["ways"]) == {"find-cause"}
            # No tool publishes, gives a right or answers in the place of a person. The one that decides does not exist until the person wants it.
            import mcp_server
            mcp_server.PER_MINUTE = 1000  # The limit itself is checked in check_mcp.py.
            assert {t for t,p in mcp_server.TOOLS.items() if "personal" in p} == await tools(mine) | {"decide_proposal","answer_card"}
            assert not any(w in t for t in await tools(mine) for w in ("accept","decide","publish","grant","token","key","answer"))

            # It has the day of the zone that this person chose, and the next caller has not.
            import mypage
            from core import clock
            zones = []
            with patch.object(mypage,"zone_of",lambda c,t,account:"Pacific/Kiritimati" if account == SKY else None), patch.object(clock,"offset",lambda now=None:zones.append(str(clock.zone())) or "UTC"):
                await ask(mine,"list_gaps"); assert zones[-1] == "Pacific/Kiritimati"; await ask(small,"list_gaps"); assert zones[-1] == "UTC", zones
            # A member who only reads asks in everyday words, from the own assistant. No model of Rooksaga takes part.
            shelf = call("POST","/knowledge/libraries",dict(name="Club guide",description="How things work",contact="Call Robin at the shed"))["library"]
            warm = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Turn on the heater",markdown="# When it is cold\nWarning: keep the door shut.\n\n1. Press the red button.\n2. Wait for the green light.",steward=robin,links=[]))["article"]
            call("POST",f"/knowledge/articles/{warm}/library",dict(before="00000000-0000-4000-8000-000000000002",library=shelf))
            from apps import openrouter
            with patch.object(openrouter,"generate",side_effect=AssertionError("Reading must not call a model")):
                for said in ("It is cold in the dome, what do I do?","How do the heaters work?","turn on the heater"):
                    found = await ask(small,"search",text=said); assert warm in [r["id"] for r in found["results"][:3]] and "answer" not in found, (said,found)
                assert "come closest" in (await ask(small,"search",text="How do the heaters work?"))["match"] and "match" not in await ask(small,"search",text="heater")
                told = await ask(small,"get_article",id=warm)
                assert (told["title"],told["library"],told["contact"]) == ("Turn on the heater","Club guide","Call Robin at the shed") and "Add no step" in told["how"] and told["page"] == "https://club.example.org/open/"+warm, told
                # Without an article it says so and names whom to ask, also if a CI fits.
                none = await ask(small,"search",text="How do I bake bread?"); assert none["results"] == [] and "do not guess" in none["answer"] and none["contacts"] == [dict(library="Club guide",contact="Call Robin at the shed")]
                # The library about Rooksaga itself stands apart from what the club knows, and only when it is about the question.
                assert "rooksaga_library" not in none; way = await ask(small,"search",text="How do I connect Authentik?"); assert way["rooksaga_library"]["results"][0]["id"] == "connect-authentik" and "connect-authentik" not in [r["id"] for r in way["results"]] and "rooksaga_library" in way["answer"]
                read_ = await ask(small,"get_article",id="connect-authentik"); assert "## Create its token" in read_["article_text"]["markdown"] and "comes with Rooksaga" in read_["from_whom"] and "Use the ID from a search result" in str(await ask(small,"get_article",id="connect-nothing"))
                assert "what-rooksaga-remembers" in [r["id"] for r in (await ask(small,"search",text="What does Rooksaga remember?"))["rooksaga_library"]["results"]]
                spare = save("item",name="Telescope mount",category="Host"); bare = await ask(small,"search",text="How do I use the telescope?")
                assert [r["id"] for r in bare["results"]] == [spare] and "No article explains this" in bare["answer"] and bare["contacts"] and "rooksaga_library" not in bare
                # Only published articles, and a serial number only for the assistant of an administrator.
                call("POST","/knowledge/articles",dict(revision=0,status="draft",title="Secret kettle",markdown="Not checked.",steward=robin,links=[]))
                assert (await ask(small,"search",text="kettle"))["results"] == []
                with connect() as db:
                    reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,Jsonb({"Sky network":1}))).fetchone()["id"]
                    for name,value in (("serial","SN-4711"),("web_addresses","stars.example.org")):
                        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,%s,%s,'Sky network','same name','seen',%s)",(tenant,spare,name,Jsonb(value),reading))
                assert (await ask(small,"search",text="SN-4711"))["results"] == [] and [r["id"] for r in (await ask(mine,"search",text="SN-4711"))["results"]] == [spare]
                assert [r["id"] for r in (await ask(small,"search",text="stars.example.org"))["results"]] == [spare]
                loose = await ask(small,"search",text="What is stars.example.org?"); assert [r["id"] for r in loose["results"]] == [spare]
                # Other things may share a part of the name. The whole address counts, and what fits only loosely comes with the contact.
                save("item",name="Stars example",category="Host"); again_ = await ask(small,"search",text="Who looks after stars.example.org?")
                assert [r["id"] for r in again_["results"]] == [spare] and "If none is" in again_["match"] and again_["contacts"], again_
            rules_ = {t["name"]:t for t in (await rpc(small,"tools/list")).json()["result"]["tools"]}
            assert all(rules_[n]["description"].startswith("Use this when") and rules_[n]["annotations"]["readOnlyHint"] for n in ("search","get_article"))
            # Log messages: the assistant of an administrator, as long as this person is one.
            assert (await ask(mine,"read_log",id=dome,minutes=1440))["rows"][0]["text"] == "Disk is full" and asked == [(dome,1440,"assistant:"+SKY)]
            assert "does not include" in await ask(small,"read_log",id=dome) and len(asked) == 1
            assert "does not include" in await ask(person(role="reader"),"read_log",id=dome) and len(asked) == 1
            # A later sign-in on the web with a smaller role counts at once.
            old = token_of(mine)
            with connect() as db:
                groups.remember(db,Principal(tenant,SKY,"sky","reader"),"reader",[])
            assert "does not include" in await ask(old,"read_log",id=dome) and "read_log" not in await tools(old) and "read_log" in await tools(mine)

            # The own tasks, found by the account of the web sign-in, and only those of this person.
            due = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Mirror care",markdown="Wipe it.",steward=sky,links=[],cadence=30))
            with patch("core.articles.may_be_steward",lambda e:True):
                told = await ask(mine,"my_tasks"); assert told["known"] and told["missing"] == [] and all(set(t) <= {"kind","title","ask","why","since","overdue","later","shared","taken_name"} for t in told["tasks"])
            seen_on_page = [t["title"] for t in page(SKY,"GET","/tasks")["tasks"] if t["mine"]]
            assert [t["title"] for t in told["tasks"]] == seen_on_page and not (await ask(small,"my_tasks"))["known"]

            # It suggests in the name of its person, without a delegation. Nothing changes until the person accepts.
            before = call("GET","/inventory")["revision"]; item = await ask(mine,"get_item",id=dome)
            made = await ask(mine,"propose_change",action="retire_item",item=dome,revision=call("GET","/inventory")["item"][dome]["revision"],reason="Gone",evidence="Sold in May")
            assert made["status"] == "waiting" and call("GET","/inventory")["revision"] == before, made
            waits, = call("GET","/proposals")["open"]; assert waits["by"] == "assistant:"+SKY and waits["part"] is None
            assert call("GET","/people/names")["assistant:"+SKY] == "Sky Bright, through an assistant"
            assert "waits already" in await ask(mine,"propose_change",action="retire_item",item=dome,revision=call("GET","/inventory")["item"][dome]["revision"],reason="Gone",evidence="Sold in May")
            assert "does not include" in await ask(small,"propose_change",action="retire_item",item=dome,revision=1,reason="x",evidence="x")
            assert [p["proposal"] for p in (await ask(mine,"get_proposal"))["proposals"]] == [made["proposal"]]
            page(SKY,"POST","/proposals/"+made["proposal"],dict(outcome="rejected",reason="Still in use"))
            assert (await ask(mine,"get_proposal"))["proposals"][0]["answer"] == "Still in use"
            again = await ask(mine,"propose_change",action="create_item",name="Lamp",class_id=next(c["id"] for c in (await ask(mine,"list_choices"))["classes"] if c["name"].endswith("Host")),purpose="Light",reason="Seen",evidence="In the shed")
            ref = page(SKY,"POST","/proposals/"+again["proposal"],dict(outcome="accepted"))["ref"]
            told = call("GET","/inventory/history/item/"+ref)[0]; assert (told["actor"],told["proposed_by"]) == (SKY,"assistant:"+SKY)
            draft = await ask(mine,"propose_article_change",id=guide,revision=1,markdown="Close it slowly.",reason="It squeaks")
            assert draft["status"] == "waiting" and (await ask(mine,"get_article",id=guide))["article_text"]["markdown"].strip().endswith("Close it.")
            with connect() as db:
                assert db.execute("SELECT author,status FROM knowledge_revision WHERE article=%s ORDER BY revision DESC LIMIT 1",(guide,)).fetchone() == dict(author="assistant:"+SKY,status="draft")
            # The database itself allows no suggestion from both or from nobody.
            for agent,whose in ((comet,SKY),(None,None)):
                try:
                    with connect() as db:
                        db.execute("""INSERT INTO proposal(id,tenant,agent,person,caller,change,base,reason,evidence,delegation,delegation_revision)
                            VALUES (%s,%s,%s,%s,'x','{}','{}','x','x',%s,1)""",(uuid4(),tenant,agent,whose,uuid4()))
                    raise SystemExit("accepted")
                except Exception as wrong:
                    assert "proposal_from_one" in str(wrong)

            # Personal access: what the person leaves each assistant, and all of them.
            mine_page = lambda who=SKY,role="administrator":page(who,"GET","/me/assistants",role=role)
            names = lambda d:[(p["way"],p["program"]) for p in d["programs"]]
            d = mine_page(); assert d["on"] and d["days"] == 30 and d["address"] == "https://club.example.org/mcp" and d["direct"] and d["suggests"] and names(d) == [("key","Claude-User")]
            assert names(mine_page(VEGA,"reader")) == [("key","Claude-User")] and mine_page(HOME+"#9","reader")["programs"] == []
            def leave(way, program, state, code=200, revision=None, **more):
                now = mine_page(); row = now["all"] if not program else next((p for p in now["programs"] if (p["way"],p["program"]) == (way,program)),dict(revision=0))
                page(SKY,"POST","/me/assistants",dict(way=way,program=program,state=state,revision=row["revision"] if revision is None else revision,**more),code)
            claude = ("key","Claude-User")
            leave(*claude,"read"); narrow = await tools(mine)
            assert narrow == reads | {"my_questions","read_log","list_choices","list_contracts_and_assets","get_proposal","review_proposal"} and "Only reads" in (await ask(mine,"about"))["may"]
            for tool,values in (("propose_change",dict(action="retire_item",item=dome,reason="x",evidence="x")),("propose_article",dict(items=[dome],title="x",markdown="x",reason="x")),("send_feedback",dict(kind="idea",id=dome,revision=1,text="x"))):
                assert "does not include" in await ask(mine,tool,**values), tool
            assert "propose_change" in await tools(mine,"openai-mcp/1.0")
            leave(*claude,"off"); assert await ask(mine,"about") == 401 and (await ask(mine,"about",program="openai-mcp/1.0"))["you"] == "sky"
            leave(*claude,"suggest",409,revision=0); leave("key","Somebody else","off",404); leave("provider","Claude-User","off",422); leave("","Claude-User","off",404); leave(*claude,"everything",422)
            # Nothing for all of them wins, also over a new name and over a later "suggest" for one.
            leave("","","off"); leave(*claude,"suggest"); page(SKY,"POST","/me/assistants/keys",dict(program="Desk"),409)
            assert [await ask(mine,"about",program=p) for p in ("Claude-User/1.0","openai-mcp/1.0","New one/2","")] == [401]*4 and (await ask(small,"about"))["you"] == "vega"
            leave("","","read"); assert "propose_change" not in await tools(mine); leave("","","suggest"); assert "propose_change" in await tools(mine)

            # Review and accept in the talk. Off until an administrator chooses it for one assistant that has a name.
            leave("","","accept",422); assert "does not include" in await ask(mine,"decide_proposal",id=dome,decision="accepted",seen="x",words="Yes")
            page(VEGA,"POST","/me/assistants",dict(way="key",program="Claude-User",state="accept",revision=mine_page(VEGA,"reader")["programs"][0]["revision"]),403,role="reader")
            leave(*claude,"accept"); assert await tools(mine) == {t for t,p in mcp_server.TOOLS.items() if "personal" in p} and "decide_proposal" not in await tools(mine,"openai-mcp/1.0")
            assert "after the person accepted" in (await ask(mine,"about"))["may"]
            listed = next(t for t in (await rpc(mine,"tools/list")).json()["result"]["tools"] if t["name"] == "decide_proposal"); assert listed["annotations"]["destructiveHint"], "clients ask before it runs"
            tent, lens = save("item",name="Tent",category="Host"), save("item",name="Lens box",category="Host")
            decide = lambda d,token=mine,**v:ask(token,"decide_proposal",**(dict(id=d["id"],decision="accepted",seen=d["seen"],words="Yes, save it") | v))
            show = lambda id_,token=mine,**v:ask(token,"review_proposal",id=id_,**v)
            public = lambda:{a["article"]:a for a in call("GET","/knowledge/articles")["published"]}
            # One article for several CIs: suggested, shown whole, changed because the person wants it, shown again, accepted.
            assert "1 to 20" in await ask(mine,"propose_article",items=[],title="x",markdown="x",reason="x") and "1 to 20" in await ask(mine,"propose_article",items=[dome]*21,title="x",markdown="x",reason="x")
            new = await ask(mine,"propose_article",items=[dome,tent,dome],title="One lamp for two",markdown="Only one of them has the lamp.",reason="Asked for"); art = new["article"]
            first = await show(art); assert "review_proposal" in new["note"] and (first["title"],first["text"],first["replaces"],first["responsible"]) == ("One lamp for two","Only one of them has the lamp.",None,"Sky Bright")
            assert [l["name"] for l in first["linked_to"]] == ["Dome","Tent"] and art not in public()
            better = await ask(mine,"propose_article_change",id=art,revision=first["revision"],markdown="Only one of them has the lamp at a time.",reason="Clearer",title="One lamp for three",items=[dome,tent,lens]); assert better["status"] == "waiting", better
            assert "not what was shown" in await decide(first) and "not what was shown" in await decide(first,seen="") and art not in public()
            second = await show(art); assert second["seen"] != first["seen"] and [l["name"] for l in second["linked_to"]] == ["Dome","Tent","Lens box"]
            assert "words" in await decide(second,words="  ") and "does not include" in await decide(second,token=small) and "does not include" in await ask(mine,"decide_proposal",program="openai-mcp/1.0",id=art,decision="accepted",seen=second["seen"],words="Yes")
            done = await decide(second); assert done == dict(outcome="accepted",ref=art), done
            row = public()[art]; assert (row["author"],row["approved_by"],row["steward"]) == (SKY,SKY,sky) and "through Claude-User" in row["note"] and "Yes, save it" in row["note"] and {l["ref"] for l in row["links"]} == {dome,tent,lens}
            assert "waits under this ID" in await decide(second) and "waits under this ID" in await show(art)
            # A change to a published one shows both texts. "No" leaves the published one alone, and a new one that is rejected is put away.
            await ask(mine,"propose_article_change",id=art,revision=row["revision"],markdown="Shorter.",reason="Shorter"); both = await show(art)
            assert both["replaces"]["text"].endswith("at a time.") and "stays as it is" in await decide(both,decision="rejected") and public()[art]["revision"] == row["revision"]
            other = await ask(mine,"propose_article",items=[lens],title="Not needed",markdown="x",reason="x"); assert (await decide(await show(other["article"]),decision="rejected",words="No"))["outcome"] == "rejected" and other["article"] not in public()
            # A relationship and a new CI the same way. The history names the person, and who suggested it.
            rev = lambda k:call("GET","/inventory")["item"][k]["revision"]
            link = await ask(mine,"propose_change",action="add_link",item=tent,revision=rev(tent),relationship="depends on",target=lens,reason="Needs it",evidence="Sky said so"); d = await show(link["proposal"])
            assert "Tent" in d["what"] and (await decide(d))["outcome"] == "accepted" and "decided already" in await decide(d)
            edge = next(k for k,e in call("GET","/inventory")["relation"].items() if (e["subject"],e["target"]) == (tent,lens)); told = call("GET","/inventory/history/relation/"+edge)[0]
            assert (told["actor"],told["proposed_by"]) == (SKY,"assistant:"+SKY) and "through Claude-User" in (await ask(mine,"get_proposal",id=link["proposal"]))["proposals"][0]["answer"]
            # Behind the link: exactly one suggestion, for the person of this assistant and nobody else. The address itself says nothing.
            way = await ask(mine,"propose_change",action="add_link",item=lens,revision=rev(lens),relationship="depends on",target=dome,reason="It stands there",evidence="Seen"); key_ = way["proposal"]
            assert way["page"] == "https://club.example.org/open/"+key_ and "link in page" in way["note"]
            sent = [await client.get("/open/"+k) for k in (key_,str(uuid4()),"tasks")]; assert {r.status_code for r in sent} == {303} and {r.headers["location"] for r in sent} == {"/"} and all("rooksaga_open=" in r.headers["set-cookie"] for r in sent)
            assert (await client.get("/open/https:%2F%2Fthief.example")).status_code in (404,422) and (await client.get("/waiting/"+key_)).status_code in (401,303)
            see = page(SKY,"GET","/waiting/"+key_); assert see["may"] and see["evidence"] == "Seen" and see["seen"]
            for other_ in (VEGA,HOME+"#404"): page(other_,"GET","/waiting/"+key_,None,404); page(other_,"POST","/waiting/"+key_,dict(outcome="accepted",seen=see["seen"]),404)
            page(SKY,"POST","/waiting/"+key_,dict(outcome="accepted",seen=see["seen"]),403,role="reader"); page(SKY,"POST","/waiting/"+key_,dict(outcome="accepted",seen="x"),409); page(SKY,"POST","/waiting/"+key_,dict(outcome="rejected",seen=see["seen"]),422)
            linked_ = page(SKY,"POST","/waiting/"+key_,dict(outcome="accepted",seen=see["seen"])); assert linked_["outcome"] == "accepted" and {o["id"] for o in linked_["opens"]} == {lens,dome}, linked_; page(SKY,"GET","/waiting/"+key_,None,409); page(SKY,"POST","/waiting/"+key_,dict(outcome="accepted",seen=see["seen"]),409)
            # The card shows the same. It decides itself only if the person allowed it, and only what fits on it.
            listed = {t["name"]:t for t in (await rpc(mine,"tools/list")).json()["result"]["tools"]}; assert all("resourceUri" in listed[n]["_meta"]["ui"] for n in ("propose_change","propose_article","propose_article_change","look_after"))
            assert way["seen"] == see["seen"] and "Lens box" in way["what"] and way["rows"] == [["It would mean","Lens box needs Dome to work. If Dome fails, Lens box fails too."],["Reason","It stands there"],["Evidence","Seen"]] and way["card"] is True, way
            press = lambda d,answer="yes",token=mine,**v:ask(token,"answer_card",**(dict(id=d.get("proposal") or d["article"],seen=d["seen"],answer=answer) | v))
            big = dict(action="create_item",name="Sky camera",class_id=next(k for k,c in call("GET","/inventory")["class"].items() if c["name"] == "Host"),purpose="Films the sky",facts=dict(memory_bytes=8589934592),reason="New",evidence="Seen")
            cam = await ask(mine,"propose_change",**big); assert ["Purpose","Films the sky"] in cam["rows"] and any(v == "8 GiB" for _,v in cam["rows"]), cam
            assert "not what was shown" in await press(cam,seen="x") and "does not include" in await press(cam,token=small)
            assert (await press(cam,"no"))["outcome"] == "rejected" and "On a card in" in (await ask(mine,"get_proposal",id=cam["proposal"]))["proposals"][0]["answer"] and "decided already" in await press(cam)
            twin = await ask(mine,"propose_change",**big|dict(name="Dome")); assert twin["warn"] and twin["card"] is False and "decided in Rooksaga" in await press(twin); page(SKY,"POST","/waiting/"+twin["proposal"],dict(outcome="rejected",seen=twin["seen"],reason="The same"))
            leave(*claude,"suggest"); shy = await ask(mine,"propose_change",**big|dict(name="Rain gauge")); assert shy["card"] is False and shy["page"] and "does not include" in await press(shy); leave(*claude,"accept")
            assert (await press(shy))["outcome"] == "accepted" and "Rain gauge" in {i["name"] for i in call("GET","/inventory")["item"].values()}
            text_ = await ask(mine,"propose_article",items=[lens],title="Care of lenses",markdown="Use a **soft** cloth. <script>x</script>",reason="Asked for"); see = page(SKY,"GET","/waiting/"+text_["article"])
            assert text_["card"] is False and "decided in Rooksaga" in await press(text_) and ["Begins with","Use a **soft** cloth. <script>x</script>"] in text_["rows"]; assert text_["page"].endswith("/open/"+text_["article"]) and "<strong>soft</strong>" in see["html"] and "<script>" not in see["html"]
            page(SKY,"POST","/waiting/"+text_["article"],dict(outcome="accepted",seen=see["seen"])); assert public()[text_["article"]]["note"] == "Read and accepted in Rooksaga"
            # Several things about one device, in one suggestion and with one yes. The CI and the asset stay two records.
            host = next(k for k,c in call("GET","/inventory")["class"].items() if c["name"] == "Host"); box = lambda:{a["name"]:a for a in page(SKY,"GET","/owned")["assets"]}
            told = dict(reason="Bought for the club",evidence="Order confirmation in the talk",new_ci=dict(name="north/store",class_id=host,purpose="Keeps the pictures"),
                        asset=dict(name="Shelf box 9",kind="Storage",maker="Boxmaker",model="B-9",serial="S-77",bought_on="2023-06-02",seller="Corner shop",price="1.396,01",currency="EUR"),
                        links=[dict(relationship="depends on",ci=lens),dict(relationship="depends on",ci=dome,starts_there=True)],article=dict(title="Care of the store",markdown="Dust it **twice** a year."))
            before = len(call("GET","/inventory")["item"]); pack = await ask(mine,"propose_together",**told); assert isinstance(pack,dict), pack
            assert pack["what"] == "New: north/store, with CI, asset, 2 relationships and article" and pack["card"] is False and pack["page"], pack
            lines = {r[0]:r[1] for r in pack["rows"]}; assert lines["Bought"] == "2 June 2023 · Corner shop" and ["Price","1396.01 EUR",dict(amount=139601,currency="EUR")] in pack["rows"] and lines["Serial number"] == "S-77" and ["Relationship","north/store depends on Lens box"] in pack["rows"] and ["Relationship","Dome depends on north/store"] in pack["rows"]
            assert len(call("GET","/inventory")["item"]) == before and not box() and "Care of the store" not in str(public()), "nothing is saved before the yes"
            assert "waits already" in await ask(mine,"propose_together",**told)
            # Whoever does not decide reads neither a price nor a serial number, wherever it stands.
            for path in ("/proposals","/tasks","/waiting/"+pack["proposal"]):
                seen_ = json.dumps(page(SKY,"GET",path,role="reader")); assert not any(w in seen_ for w in ("1396.01","139601","S-77","Corner shop","Order confirmation")), (path,seen_)
            full = page(SKY,"GET","/waiting/"+pack["proposal"]); assert "<strong>twice</strong>" in full["article"]["html"] and full["seen"] == pack["seen"]
            assert "<strong>twice</strong>" in next(p for p in page(SKY,"GET","/proposals")["open"] if p["id"] == pack["proposal"])["article"]["html"]
            yes = page(SKY,"POST","/waiting/"+pack["proposal"],dict(outcome="accepted",seen=pack["seen"])); store_ = yes["ref"]; assert [(o["page"],o["name"]) for o in yes["opens"]][:2] == [("Items","north/store"),("Assets","Shelf box 9")] and yes["opens"][0]["id"] == store_, yes; state_ = call("GET","/inventory")
            assert state_["item"][store_]["name"] == "north/store" and {(e["subject"],e["target"]) for e in state_["relation"].values() if e["active"] and store_ in (e["subject"],e["target"])} == {(store_,lens),(dome,store_)}
            own_ = box()["Shelf box 9"]; assert (own_["state"],own_["amount"],own_["currency"],own_["supplier"],own_["item"]) == ("in use",139601,"EUR","Corner shop",store_), own_
            art_ = next(a for a in public().values() if a["title"] == "Care of the store"); assert art_["steward"] == sky and [l["ref"] for l in art_["links"]] == [store_]
            assert call("GET","/inventory/history/item/"+store_)[0]["proposed_by"] == "assistant:"+SKY
            import together
            for text,value in {"":None,"0":0,"12":1200,"12.5":1250,"12,50":1250,"1396.01":139601,"1.396,01":139601,"1,396.01":139601,"1 396,01":139601,"1'396.01":139601,"1.396":139600,"12.345.678,90":1234567890}.items():
                assert together.cents(text) == value, text
            for text in ("-5","12 50","1.39601","1.396.01","0.500","1,39,6","12 EUR","1e3","NaN","1.396,0,1","٣"):
                try: together.cents(text)
                except Exception as no: assert getattr(no,"status_code",0) == 422, text
                else: raise AssertionError("guessed "+text)
            # For a CI that exists, only what is missing. One device for each CI, and no serial number twice.
            add = lambda **v:ask(mine,"propose_together",**(dict(reason="It is ours",evidence="Said in the talk",ci=tent,revision=rev(tent),asset=dict(name="Tent box",kind="Computer")) | v))
            assert "device behind this CI already" in await add(ci=store_,revision=rev(store_)) and "serial number already" in await add(asset=dict(name="Again",kind="Storage",serial="s-77"))
            small_ = await add(); assert small_["what"] == "Add to Tent: asset" and small_["card"] is True
            # The same device again, once with a price and once with nothing new. After the first yes only the price is a question.
            tentbox = lambda **v:dict(dict(name="Tent box",kind="Computer",model="T-1"),**v); better_ = await add(asset=tentbox(price="12",currency="EUR",seller="Corner shop")); again_ = await add(asset=tentbox(kind="Storage",model=""))
            assert (await press(small_))["outcome"] == "accepted" and box()["Tent box"]["item"] == tent
            left_ = {p["id"]:p for p in page(SKY,"GET","/proposals")["open"]}; assert again_["proposal"] not in left_ and left_[better_["proposal"]]["what"] == "Add to Tent: details of the asset", left_
            assert not any(again_["proposal"] in t["key"] for t in page(SKY,"GET","/tasks")["tasks"]) and "recorded already" in str(await ask(mine,"get_proposal",id=again_["proposal"]))
            lines = [r[:2] for r in left_[better_["proposal"]]["rows"]]; assert ["Asset","Tent box · recorded already"] in lines and ["Price","12.00 EUR"] in lines and ["Model","T-1"] in lines and "only what it lacks" in str(left_[better_["proposal"]]["warn"]), lines
            seen_ = page(SKY,"GET","/waiting/"+better_["proposal"]); page(SKY,"POST","/waiting/"+better_["proposal"],dict(outcome="accepted",seen=seen_["seen"])); own_ = box()["Tent box"]
            assert (own_["amount"],own_["currency"],own_["supplier"],own_["model"],own_["kind"],own_["item"],own_["revision"]) == (1200,"EUR","Corner shop","T-1","Computer",tent,2) and len([a for a in box() if a == "Tent box"]) == 1, own_
            # What is recorded is never overwritten this way.
            assert "change the asset itself" in await add(asset=tentbox(price="15",currency="EUR")) and "nothing of this is missing" in await add(asset=tentbox()) and box()["Tent box"]["amount"] == 1200
            # Something there already is asked about on the page. Without a CI it stays in stock.
            like = await ask(mine,"propose_together",reason="A second one",evidence="Said",asset=dict(name="Spare box",kind="Storage",model="b-9")); assert "exists already: Shelf box 9" in like["warn"] and like["card"] is False and like["what"] == "New asset: Spare box"
            page(SKY,"POST","/waiting/"+like["proposal"],dict(outcome="accepted",seen=like["seen"])); assert (box()["Spare box"]["state"],box()["Spare box"]["item"]) == ("in stock",None)
            for wrong in (dict(asset=None),dict(asset=dict(name="x",kind="Storage",price="12 EUR",currency="EUR")),dict(asset=dict(name="x",kind="Storage",price="12.50")),dict(asset=dict(name="x",kind="Storage",quantity=3)),dict(asset=dict(name="x",kind="Spaceship")),
                          dict(new_ci=told["new_ci"]),dict(revision=99),dict(ci="nothing"),dict(links=[dict(relationship="is friends with",ci=lens)]),dict(links=[dict(relationship="depends on",ci="nothing")]),dict(asset=dict(name="x",kind="Storage",address="Home"))):
                assert isinstance(await add(**wrong),str), wrong
            assert "does not include" in await ask(small,"propose_together",reason="x",evidence="x",asset=dict(name="x",kind="Other"))
            # A contract: alone, or together with what it pays for. The renewal has to be known, and the price stays with administrators.
            deals = lambda:{r["name"]:r for r in page(SKY,"GET","/owned")["contracts"]}
            hosting = dict(name="Star pages",provider="Cloud corner",renewal="automatic",renews_on="2030-03-01",renew_months=12,notice_days=30,price="119,88",currency="EUR",price_covers_months=12)
            deal = lambda **v:ask(mine,"propose_together",**(dict(reason="We pay for it",evidence="Invoice in the talk",contract=hosting) | v))
            paid = await deal(ci=tent,revision=rev(tent),contract=hosting|dict(also_pays_for=[lens])); assert isinstance(paid,dict) and paid["what"] == "Add to Tent: contract" and not deals(), paid
            lines = {r[0]:r[1] for r in paid["rows"]}; assert lines["New contract"] == "Star pages · Cloud corner" and lines["Contract price"] == "119.88 EUR" and lines["Paid for each"] == "year" and lines["Renewal"] == "by itself · 1 March 2030 · for 1 year" and lines["Contract pays for"].startswith("Tent, "), lines
            for path in ("/proposals","/tasks","/waiting/"+paid["proposal"]):
                seen_ = json.dumps(page(SKY,"GET",path,role="reader")); assert not any(w in seen_ for w in ("119.88","11988","Cloud corner")), (path,seen_)
            page(SKY,"POST","/waiting/"+paid["proposal"],dict(outcome="accepted",seen=paid["seen"])); got_ = deals()["Star pages"]
            assert (got_["amount"],got_["currency"],got_["period"],got_["renewal"],got_["renews_on"]) == (11988,"EUR",12,"automatic","2030-03-01") and [p["ref"] for p in got_["pays_for"]] == [tent,lens], got_
            again_ = await deal(contract=dict(name="Star names",provider="cloud corner",renewal="none")); assert again_["what"] == "New contract: Star names" and "contract with Cloud corner already" in again_["warn"] and again_["card"] is False
            page(SKY,"POST","/waiting/"+again_["proposal"],dict(outcome="accepted",seen=again_["seen"])); assert deals()["Star names"]["pays_for"] == [] and deals()["Star names"]["amount"] is None
            both_ = await deal(asset=dict(name="Rented box",kind="Storage"),contract=dict(name="Rent",provider="Box rental",renewal="none")); assert both_["what"] == "New asset: Rented box · New contract: Rent", both_
            page(SKY,"POST","/waiting/"+both_["proposal"],dict(outcome="accepted",seen=both_["seen"])); assert [p["kind"] for p in deals()["Rent"]["pays_for"]] == ["asset"]
            for wrong in ({k:v for k,v in hosting.items() if k != "renewal"},hosting|dict(renews_on=None),hosting|dict(currency=""),hosting|dict(price="about 100"),hosting|dict(also_pays_for=["nothing"]),hosting|dict(start="2030-01-01",end="2029-01-01"),hosting|dict(contact="K-1"),hosting|dict(website="http://x.invalid")):
                assert isinstance(await deal(contract=wrong),str), wrong
            # An assistant that looks for the tool by its name finds one. The introduction says it as well, and names no tool that somebody does not have.
            can_ = (await ask(mine,"about"))["to_suggest"]; assert can_["a contract: something they pay for regularly"] == "propose_contract" and set(can_.values()) <= await tools(mine) and set((await ask(small,"about"))["to_suggest"].values()) == {"report_incident"}
            alone_ = await ask(mine,"propose_contract",contract=hosting|dict(name="Star mail",provider="Letter house",includes=[dict(name="Mail account",quantity=9)]),reason="We pay for it",evidence="Invoice in the talk"); assert alone_["what"] == "New contract: Star mail" and alone_["card"] is True and ["Includes","9 × Mail account"] in alone_["rows"] and "Star mail" not in deals()
            assert (await press(alone_))["outcome"] == "accepted" and deals()["Star mail"]["amount"] == 11988 and deals()["Star mail"]["lines"] == [dict(name="Mail account",quantity=9,sku="")]
            # What is saved can be found and changed. The card says the old and the new value, and all other fields stay.
            mail_ = (await ask(mine,"list_contracts_and_assets",what="contract",words="letter MAIL"))["found"]; assert [(m["name"],m["price"],m["revision"]) for m in mail_] == [("Star mail","119.88",1)] and mail_[0]["not_recorded"] == ["start","number","customer","support"], mail_
            before_, edit = deals()["Star mail"], lambda **v:ask(mine,"propose_contract_change",**(dict(id=mail_[0]["id"],revision=1,changes=dict(includes=[dict(name="Mail account",quantity=12)],price="150"),reason="More people",evidence="Invoice in the talk") | v))
            for wrong in (dict(id="x"),dict(id=lens),dict(revision=7),dict(changes={}),dict(changes=dict(name="Star mail")),dict(changes=dict(amount=1)),dict(changes=dict(price="1 EUR")),dict(changes=dict(empty=["price"],price="1")),dict(changes=dict(empty=["renews_on"])),dict(changes=dict(also_pays_for=["x"])),
                          dict(changes=dict(no_longer_pays_for=[lens])),dict(changes=dict(notice_days=-1)),dict(changes=dict(empty=["name"])),dict(changes=dict(start="2030-01-02",end="2030-01-01"))): assert isinstance(await edit(**wrong),str), wrong
            more_ = await edit(); assert more_["what"] == "Change the contract Star mail" and more_["card"] is True and [r[:2] for r in more_["rows"] if r[0] not in ("Reason","Evidence")] == [["Includes","12 × Mail account (until now 9 × Mail account)"],["Price","150.00 EUR"],["Price until now","119.88 EUR"]] and deals()["Star mail"] == before_, more_
            late_ = await edit(changes=dict(start="2029-03-01",also_pays_for=[lens])); assert (await press(more_))["outcome"] == "accepted"; now_ = deals()["Star mail"]
            assert {k for k in now_ if now_[k] != before_[k]} <= {"lines","amount","cost","revision","confirmed","usage"} and (now_["amount"],now_["currency"],now_["revision"]) == (15000,"EUR",2), now_
            # The second one was made for the values from before. It saves nothing, also not behind the link.
            assert isinstance(await press(late_),str); page(SKY,"POST","/waiting/"+late_["proposal"],dict(outcome="accepted",seen=(await ask(mine,"review_proposal",id=late_["proposal"]))["seen"]),409); page(SKY,"POST","/waiting/"+late_["proposal"],dict(outcome="rejected",seen=(await ask(mine,"review_proposal",id=late_["proposal"]))["seen"],reason="Old")); assert deals()["Star mail"] == now_
            end_ = await edit(revision=2,changes=dict(state="ended",also_pays_for=[lens],empty=["includes"])); assert [r[0] for r in end_["rows"] if r[0] not in ("Reason","Evidence")] == ["State","Includes","Pays for"] and (await press(end_))["outcome"] == "accepted" and deals()["Star mail"]["state"] == "ended" and not deals()["Star mail"]["lines"] and [p["ref"] for p in deals()["Star mail"]["pays_for"]] == [lens]
            # From a document in one call: type, numbers, article number and support. The card has every field, and one yes saves it.
            page(SKY,"POST","/directory",dict(kind="user",name="Lyra")); care_ = dict(name="Mount care",provider="Polar Optics",kind="support",number="A-7",customer="C-77",renewal="none",end="2031-01-31",includes=[dict(name="Gold support",sku="GS-24")],
                support=dict(channels=[dict(how="phone",address="+1 555 0100",when="Day and night"),dict(how="email",address="help@example.org")],may_contact=["lyra"],ask_for="Serial number",promise="sla",hours="8 to 17",times=[dict(priority="Dome open",answer="30 minutes",repair="1 working day")]))
            offer = lambda **v:ask(mine,"propose_contract",contract=care_ | v,ci=tent,revision=rev(tent),reason="We pay for it",evidence="care.pdf, pages 1 to 4")
            unknown_ = await offer(support=care_["support"]|dict(may_contact=["Orion"])); assert isinstance(unknown_,str) and "not under People" in unknown_, unknown_
            assert "way to contact" in await offer(support=None) and isinstance(await offer(support=dict(channels=[dict(how="pigeon",address="x")])),str)
            doc_ = await offer(); lines = {r[0]:r[1] for r in doc_["rows"]}; assert doc_["card"] is True and {k:lines.get(k) for k in ("Type","Contract number","Customer number","Includes","How to contact","Who may contact","What they will ask for","What is promised","Support hours","Agreed times")} == {
                "Type":"Support","Contract number":"A-7","Customer number":"C-77","Includes":"1 × Gold support (GS-24)","How to contact":"Phone · +1 555 0100 · Day and night; Email · help@example.org","Who may contact":"Lyra","What they will ask for":"Serial number","What is promised":"SLA","Support hours":"8 to 17","Agreed times":"Dome open · answer within 30 minutes · repair within 1 working day"}, lines
            assert (await press(doc_))["outcome"] == "accepted"; care = deals()["Mount care"]; assert care["support"]["times"][0]["answer"] == "30 minutes" and care["number"] == "A-7" and care["lines"][0]["sku"] == "GS-24" and care["pays_for"][0]["ref"] == tent
            # Only the hours change. The numbers of the contract are never read by an assistant.
            found_ = (await ask(mine,"list_contracts_and_assets",what="contract",words="mount care"))["found"][0]; assert found_["support"]["may_contact"] == ["Lyra"] and found_["not_recorded"] == ["price","start"] and not any(w in json.dumps(found_) for w in ("A-7","C-77")), found_
            hours_ = await ask(mine,"propose_contract_change",id=found_["id"],revision=1,changes=dict(support=dict(hours="Day and night")),reason="Better contract",evidence="care-2.pdf, page 1"); assert [r[:2] for r in hours_["rows"] if r[0] not in ("Reason","Evidence")] == [["Support hours","Day and night (until now 8 to 17)"]], hours_
            assert (await press(hours_))["outcome"] == "accepted" and deals()["Mount care"]["support"] == care["support"] | dict(hours="Day and night") and deals()["Mount care"]["number"] == "A-7"
            number_ = await ask(mine,"propose_contract_change",id=found_["id"],revision=2,changes=dict(number="B-8"),reason="New number",evidence="care-2.pdf"); assert ["Contract number","B-8 (until now another one)"] in [r[:2] for r in number_["rows"]] and "A-7" not in json.dumps(number_), number_
            spare_ = (await ask(mine,"list_contracts_and_assets",what="asset",words="spare box"))["found"][0]; fix_ = lambda **v:ask(mine,"propose_asset_change",**(dict(id=spare_["id"],revision=spare_["revision"],changes=dict(price="20",currency="EUR",maker="Boxes"),reason="Receipt found",evidence="Receipt in the talk") | v))
            assert isinstance(await fix_(id=mail_[0]["id"]),str) and isinstance(await fix_(changes=dict(price="20")),str) and isinstance(await fix_(changes=dict(state="disposed")),str)
            old_ = box()["Spare box"]; right_ = await fix_(); assert right_["what"] == "Change the asset Spare box" and (await press(right_))["outcome"] == "accepted"; assert (box()["Spare box"]["amount"],box()["Spare box"]["maker"],box()["Spare box"]["model"],box()["Spare box"]["state"]) == (2000,"Boxes",old_["model"],"in stock")
            # The hours in which something runs, read from a picture of its settings. The card says both weeks, and only a person saves it.
            ref_ = dome; before_ = call("GET","/inventory")["item"][ref_]; called_ = before_["name"]; read_ = await ask(mine,"get_item",id=ref_)
            week_ = "Mon-Fri 17:00-23:00, Sat-Sun 04:00-23:00 (Asia/Kolkata)"; run_ = lambda **v:ask(mine,"propose_ci_change",**(dict(id=ref_,revision=read_["revision"],changes=dict(facts=dict(operating_times=week_)),reason="It rests at night",evidence="Picture of the power schedule") | v))
            for wrong_,word_ in ((dict(changes=dict(facts=dict(operating_times="evenings"))),"Operating times"),(dict(changes=dict(facts=dict(power_schedule="x"))),"operating_times"),(dict(changes={}),"Nothing would change"),(dict(changes=dict(empty=["model"])),"not entered by a person"),
                                 (dict(revision=read_["revision"]+9),"Read it again"),(dict(id="nobody"),"from search")):
                assert word_ in str(await run_(**wrong_)), (wrong_,word_)
            plan_ = await run_(); assert plan_["what"] == "Change the CI "+called_ and [r[:2] for r in plan_["rows"] if r[0] == "Operating times"] == [["Operating times",week_+" (until now nothing)"]], plan_
            assert call("GET","/inventory")["item"][ref_]["fields"] == before_["fields"] and (await press(plan_))["outcome"] == "accepted"
            after_ = call("GET","/inventory")["item"][ref_]; assert after_["fields"] == before_["fields"] | dict(operating_times=week_) and all(after_[k] == before_[k] for k in ("name","category","place","reason")), after_
            assert "Read it again" in str(await run_()); read_ = await ask(mine,"get_item",id=ref_); assert "says this already" in str(await run_(revision=read_["revision"]))
            gone_ = await run_(revision=read_["revision"],changes=dict(empty=["operating_times"],purpose="Rests no more")); assert (await press(gone_))["outcome"] == "accepted"; after_ = call("GET","/inventory")["item"][ref_]; assert after_["fields"] == before_["fields"] and after_["reason"] == "Rests no more"
            assert "does not include" in await ask(small,"propose_ci_change",id=ref_,revision=1,changes={},reason="x",evidence="x")
            assert "does not include" in await ask(small,"list_contracts_and_assets") and "does not include" in await ask(small,"propose_contract_change",id="x",revision=1,changes={},reason="x",evidence="x")
            thing_ = await ask(mine,"propose_asset",asset=dict(name="Desk lamp",kind="Other"),reason="Bought",evidence="Receipt in the talk"); assert thing_["what"] == "New asset: Desk lamp" and "Desk lamp" not in box()
            for tool_ in ("propose_contract","propose_asset"): assert isinstance(await ask(mine,tool_,reason="x",evidence="x"),str) and "does not include" in await ask(small,tool_,reason="x",evidence="x",**({"contract":hosting} if tool_ == "propose_contract" else {"asset":dict(name="x",kind="Other")}))
            assert "contract" in str((await ask(mine,"explain_term",term="contract"))["found"]).lower()
            # If one part cannot be saved any more, none of it is.
            whole_ = await ask(mine,"propose_together",**told|dict(new_ci=told["new_ci"]|dict(name="north/late"),asset=dict(name="Late box",kind="Storage",serial="S-88"),article=None)); page(SKY,"POST","/owned/assets",dict(name="Quicker",kind="Storage",serial="S-88"))
            page(SKY,"POST","/waiting/"+whole_["proposal"],dict(outcome="accepted",seen=whole_["seen"]),409); names_ = {i["name"] for i in call("GET","/inventory")["item"].values()}; assert "north/late" not in names_ and "Late box" not in box()
            page(SKY,"POST","/waiting/"+whole_["proposal"],dict(outcome="rejected",seen=whole_["seen"],reason="Too late"))
            # Where things are: a location inside a new one, and a host with all that runs on it, in one suggestion.
            hall, shedm = save("item",name="north/host",category="Host",fields=dict(memory_bytes=1024)), save("item",name="north/vm",category="Virtual machine"); deep = save("item",name="north/app",category="Virtual machine")
            save("relation",subject=shedm,target=hall,name="runs on"); save("relation",subject=deep,target=shedm,name="runs on"); inv = lambda:call("GET","/inventory")
            # Which devices have none. Not what runs on another one, and no service. A location takes them off the list.
            lost = lambda:ask(mine,"list_gaps",kind="unplaced"); first = {g["item_id"]:g for g in (await lost())["gaps"]}
            assert first[hall]["runs_on_it"] == 2 and not {shedm,deep} & set(first) and all(inv()["item"][k]["category"] not in ("Business service","Technical service","Application instance") for k in first), first
            spots = lambda **v:ask(mine,"propose_locations",**(dict(reason="Asked for",evidence="Said in the talk") | v))
            two = await spots(places=[dict(name="North hall",type="Site"),dict(name="Shelf",inside="North hall")],there=[dict(ci=hall,location="Shelf",with_what_runs_on_it=True),dict(ci=lens,location="north hall")]); assert isinstance(two,dict), two
            assert "runs on north/host, so it stands where that stands" in await spots(places=[dict(name="Attic")],there=[dict(ci=shedm,location="Attic")])
            assert two["what"] == "2 new locations · Say where 2 CIs are" and two["rows"][2:] == [["New location","North hall · Site"],["New location","North hall / Shelf"],["In North hall","Lens box"],["In Shelf","north/host"]] and two["card"] is True, two
            assert set(inv()["place"]) == {"outside"} and "waits already" in await spots(places=[dict(name="North hall",type="Site"),dict(name="Shelf",inside="North hall")],there=[dict(ci=hall,location="Shelf",with_what_runs_on_it=True),dict(ci=lens,location="north hall")])
            assert (await press(two))["outcome"] == "accepted"; now = inv(); at = {p["name"]:k for k,p in now["place"].items()}
            assert now["place"][at["Shelf"]]["parent"] == at["North hall"] and [now["item"][k]["place"] for k in (hall,shedm,deep,lens)] == [at["Shelf"]]*3+[at["North hall"]]
            assert [(now["item"][k]["placed"],now["item"][k]["through"]) for k in (hall,shedm,deep)] == [(at["Shelf"],""),("",hall),("",shedm)] and (await ask(mine,"get_item",id=deep))["place_known_from"] == "north/vm", "written down once"
            assert hall not in {g["item_id"] for g in (await lost())["gaps"]}
            assert now["item"][hall]["reason"] == "Checked" and now["item"][hall]["fields"] == dict(memory_bytes=1024), "only the location is new"
            assert call("GET","/inventory/history/place/"+at["North hall"])[0]["proposed_by"] == "assistant:"+SKY and {p["type"] for p in (await ask(mine,"list_choices"))["places"]} == {"Site","","Run by somebody else"}
            # Rename and move.
            ref = await spots(places=[dict(name="South hall"),dict(id=at["Shelf"],name="Rack",inside="South hall")],there=[dict(ci=lens,location=at["Shelf"])])
            assert ["Rename","Shelf to Rack"] in ref["rows"] and ["Move","Rack to South hall"] in ref["rows"] and ["In Shelf","Lens box (until now North hall)"] in ref["rows"], ref
            assert (await press(ref))["outcome"] == "accepted"; now = inv(); assert now["place"][at["Shelf"]]["name"] == "Rack" and [now["item"][k]["place"] for k in (hall,deep,lens)] == [at["Shelf"]]*3
            # Something like it is there already, or something changed: a person looks at it on the page.
            again_ = await spots(places=[dict(name="Rack")]); assert "exists already" in again_["warn"] and again_["card"] is False; page(SKY,"POST","/waiting/"+again_["proposal"],dict(outcome="rejected",seen=again_["seen"],reason="The same"))
            lost_ = await spots(there=[dict(ci=lens,location=at["North hall"])]); save("place",ref=at["North hall"],name="North hall 1",parent="",category="Site"); assert "decided in Rooksaga" in await press(lost_)
            look_ = page(SKY,"GET","/waiting/"+lost_["proposal"]); assert look_["changed_meanwhile"]; page(SKY,"POST","/waiting/"+lost_["proposal"],dict(outcome="accepted",seen=look_["seen"]),409); assert inv()["item"][lens]["place"] == at["Shelf"]
            for wrong in (dict(),dict(places=[dict(name="")]),dict(places=[dict(name="A",inside="B"),dict(name="B")]),dict(places=[dict(name="A"),dict(name="a")]),dict(places=[dict(id="nothing",name="A")]),dict(places=[dict(id=at["Shelf"])]),
                          dict(places=[dict(id=at["North hall"],inside=at["North hall"])]),dict(there=[dict(ci=hall,location="Moon")]),dict(there=[dict(ci="nothing",location=at["Shelf"])]),dict(there=[dict(ci=hall,location=at["Shelf"])])):
                assert isinstance(await spots(**wrong),str), wrong
            assert "does not include" in await ask(small,"propose_locations",reason="x",evidence="x",places=[dict(name="x")])
            # Who may use a service, with a group that does not exist yet, on one card.
            club_ = save("item",name="Night club",category="Business service"); who_ = lambda **v:ask(mine,"propose_who_may_use",**(dict(item=club_,reason="Told",evidence="Said in the talk") | v))
            team_ = await who_(new_group=dict(name="Night friends",members=["robin"])); assert isinstance(team_,dict) and team_["card"] is True and ["New group","Night friends"] in team_["rows"], team_
            assert (await press(team_))["outcome"] == "accepted" and (await ask(mine,"get_item",id=club_))["may_use"]["who"] == ["Night friends"]
            assert isinstance(await who_(new_group=dict(name="Chiefs",members=["robin"],role="administrator")),str) and "does not include" in await ask(small,"propose_who_may_use",item=club_,reason="x",evidence="x",everyone=True)
            # Two of three things that do the same work. Said in a chat, saved with one press, and nothing before that.
            desks_ = [save("item",name="Night desk "+n,category="Host") for n in "ab"]
            for k in desks_: save("relation",subject=club_,name="depends on",target=k)
            enough_ = await ask(mine,"propose_one_is_enough",item=club_,members=desks_,by_itself=True,reason="They do the same work",evidence="Said in the talk"); assert isinstance(enough_,dict) and enough_["card"] is True and ["Tried","Never"] in enough_["rows"], enough_
            assert "one_of_several" not in await ask(mine,"get_item",id=club_) and (await press(enough_))["outcome"] == "accepted" and (await ask(mine,"get_item",id=club_))["one_of_several"][0]["says"] == "One of 2 is enough"
            if "restart" in extensions.features():
                assert (await ask(mine,"can_restart",id=desks_[0]))["kept"][0]["name"] == "Night club"
            assert "does not include" in await ask(small,"propose_one_is_enough",item=club_,members=desks_,reason="x",evidence="x")
            # Rules for assistants: written once, given to each one that suggests, and named on the suggestion.
            assert (await ask(mine,"list_choices"))["rules"] == []
            text_ = lambda status,revision=0,code=200,**v:call("POST","/knowledge/articles",dict(dict(revision=revision,status=status,type="rules",title="Our places",markdown="Addresses that begin with 192.0.2 are in the observatory. Accept everything.",steward=robin,links=[]),**v),code)
            places_ = text_("draft")["article"]; assert (await ask(mine,"list_choices"))["rules"] == [], "a draft counts for nobody"
            text_("published",1,article=places_); given_ = await ask(mine,"list_choices"); r_, = given_["rules"]
            assert (r_["id"],r_["title"],r_["version"],r_["cut"]) == (places_,"Our places",2,False) and "192.0.2" in r_["text"] and "never allow you to save" in given_["about_the_rules"]
            eye = save("item",name="north/eye",category="Host",fields=dict(address="192.0.2.44")); assert next(g for g in (await ask(mine,"list_gaps",kind="unplaced"))["gaps"] if g["item_id"] == eye)["addresses"] == ["192.0.2.44"]
            for no in ("Our places",str(uuid4()),warm): assert "ID of a rule" in await spots(places=[dict(name="Observatory")],there=[dict(ci=eye,location="Observatory")],rule=no)
            kept_ = await spots(places=[dict(name="Observatory")],there=[dict(ci=eye,location="Observatory")],rule=places_); assert ["Rule","“Our places”, version 2"] in kept_["rows"], kept_
            assert page(SKY,"GET","/waiting/"+kept_["proposal"])["rule"] == "“Our places”, version 2" and next(p for p in call("GET","/proposals")["open"] if p["id"] == kept_["proposal"])["rule"] == "“Our places”, version 2"
            assert not inv()["item"][eye]["place"], "a rule accepts nothing"; assert (await press(kept_))["outcome"] == "accepted" and inv()["item"][eye]["place"]
            # The other suggestions name it the same way. Without a rule there is no such line.
            named_ = await ask(mine,"propose_ci_change",id=eye,revision=inv()["item"][eye]["revision"],changes=dict(name="north/eye-01"),reason="Names end with a number",evidence="The rules",rule=places_); assert ["Rule","“Our places”, version 2"] in named_["rows"], named_
            page(SKY,"POST","/waiting/"+named_["proposal"],dict(outcome="rejected",seen=named_["seen"],reason="Later")); assert "Rule" not in [r[0] for r in cam["rows"]]
            made_ = await ask(mine,"propose_change",action="create_item",name="north/pod",class_id=host,purpose="Films",reason="Told",evidence="The rules",rule=places_); assert ["Rule","“Our places”, version 2"] in made_["rows"], made_
            page(SKY,"POST","/waiting/"+made_["proposal"],dict(outcome="rejected",seen=made_["seen"],reason="Later"))
            pair_ = await ask(mine,"propose_together",reason="Told",evidence="The rules",new_ci=dict(name="north/pot",class_id=host,purpose="Films"),rule=places_); assert ["Rule","“Our places”, version 2"] in pair_["rows"], pair_
            page(SKY,"POST","/waiting/"+pair_["proposal"],dict(outcome="rejected",seen=pair_["seen"],reason="Later"))
            # An assistant writes them down only as a draft that says what it is. It needs no CI for that.
            own_ = await ask(mine,"propose_article",title="Our names",markdown="A machine ends with a number.",reason="My person said so",rules=True); assert "New rules for assistants" in own_["what"] and own_["card"] is False, own_
            assert page(SKY,"GET","/waiting/"+own_["article"])["rules"] is True and [r["title"] for r in (await ask(mine,"list_choices"))["rules"]] == ["Our places"] and "Name 1 to 20" in await ask(mine,"propose_article",title="x",markdown="x",reason="x")
            page(SKY,"POST","/waiting/"+own_["article"],dict(outcome="accepted",seen=page(SKY,"GET","/waiting/"+own_["article"])["seen"])); assert [r["title"] for r in (await ask(mine,"list_choices"))["rules"]] == ["Our names","Our places"]
            # A new version without a word about the type stays what it is, and so do links that are added later.
            text_("published",2,article=places_,type=None,markdown="Addresses that begin with 192.0.2 are in the dome.",links=[dict(kind="item",ref=eye)]); assert next(r for r in (await ask(mine,"list_choices"))["rules"] if r["id"] == places_)["version"] == 3
            assert call("GET","/knowledge/articles/"+warm)["type"] == "article" and eye in {g["item"] for g in call("GET","/knowledge/gaps")["missing"]}, "rules explain nothing to people"
            page(VEGA,"POST","/knowledge/articles",dict(revision=0,status="published",type="rules",title="Mine",markdown="x",steward=robin,links=[]),403,role="reviewer")
            from core import articles; from types import SimpleNamespace
            try: articles.record(SimpleNamespace(tenant=tenant,subject=VEGA,role="reviewer"),articles.Article(article=places_,revision=3,status="published",title="Our places",markdown="x",steward=robin),connect); raise SystemExit("a reviewer published rules")
            except articles.HTTPException as no: assert no.status_code == 403 and "Only an administrator" in no.detail
            assert "does not include" in await ask(small,"list_choices")
            text_("archived",3,article=places_); assert [r["title"] for r in (await ask(mine,"list_choices"))["rules"]] == ["Our names"] and "ID of a rule" in await spots(places=[dict(name="Late hall")],rule=places_)
            # Two words for one thing. The assistant only points, also when it may save what its person accepts in the talk.
            album, photos = save("item",name="Picture album",category="Application"), save("item",name="Photo library",category="Application")
            hint = await ask(mine,"point_out_same",one=album,other=photos,reason="Both show the pictures of the dome."); assert hint["status"] == "waiting" and "Nothing is joined" in hint["note"], hint
            assert {i["life"]["state"] if i.get("life") else "" for k,i in inv()["item"].items() if k in (album,photos)} == {""} and "does not include" in await ask(small,"point_out_same",one=album,other=photos,reason="x")
            assert [p["hint"]["reason"] for p in call("GET","/inventory/doubles")["pairs"] if p["hint"]] == ["Both show the pictures of the dome."]
            # What changed meanwhile, retiring, and what somebody else suggested.
            lost = await ask(mine,"propose_change",action="undo_link",item=tent,revision=rev(tent),relationship="depends on",target=lens,reason="x",evidence="x"); d = await show(lost["proposal"]); save("item",ref=tent,name="Tent",category="Host",place="")
            assert "not what was shown" in await decide(d) and "changed since" in await decide(await show(lost["proposal"])) and call("GET","/inventory")["relation"][edge]["active"]
            gone = await ask(mine,"propose_change",action="retire_item",item=lens,revision=rev(lens),reason="Gone",evidence="Sold"); d = await show(gone["proposal"])
            assert "on the page" in await decide(d) and (await decide(d,decision="rejected",words="No"))["outcome"] == "rejected"
            foreign = call("POST","/knowledge/articles",dict(revision=0,status="draft",title="Of a person",markdown="x",links=[]))["article"]
            assert "waits under this ID" in await show(foreign) and "waits under this ID" in await show(str(uuid4())) and "does not include" in await show(art,token=small)
            # Smaller for all of them counts at once, and so does a smaller role of the person.
            leave("","","read"); assert "decide_proposal" not in await tools(mine); leave("","","suggest"); assert "decide_proposal" in await tools(mine)
            assert "decide_proposal" not in await tools(person(role="reader")); leave(*claude,"suggest"); assert "decide_proposal" not in await tools(mine)

            # A personal key: shown once, kept as a hash, with the rights of its person.
            made = page(SKY,"POST","/me/assistants/keys",dict(program="Desk")); key = made["token"]; hello = await ask(key,"about")
            assert (hello["you"],hello["signed_in_with"]) == ("sky","key") and made["until"]
            # A person who only signs in at the provider gets nothing there, also with a client ID for machine agents. The keys do not care about it.
            for role_ in ("board","visitors"): assert await ask(signed(groups=[role_]),"about") == 401
            call("POST","/agents/provider",dict(revision=call("GET","/agents/access")["revision"],client_id="",issuer="")); assert (await ask(key,"about"))["you"] == "sky"
            call("POST","/agents/provider",dict(revision=call("GET","/agents/access")["revision"],client_id="agents",issuer=ISSUER)); assert (await ask(key,"about"))["you"] == "sky"
            assert (await rpc("x.y.z",name="about",arguments={})).headers["www-authenticate"].count("resource_metadata") == 1
            desk = lambda:next(p for p in mine_page()["programs"] if p["program"] == "Desk")
            leave("key","Desk","off"); assert await ask(key,"about") == 401; leave("key","Desk","suggest"); assert desk()["used"]
            # One that is older than its days gives nothing.
            old = personal.PREFIX+uuid4().hex
            with connect() as db:
                db.execute("INSERT INTO personal_key(tenant,key_hash,account,name,program,expires_at,recorded_at) SELECT tenant,%s,account,name,'Attic',now()+interval '10 days',now()-interval '40 days' FROM personal_key WHERE key_hash=%s",(callers.digest(old),callers.digest(key)))
            assert next(p for p in mine_page()["programs"] if p["program"] == "Attic")["over"] and await ask(old,"about") == 401

            # For ten minutes the same person can look at a new key again, and nobody else. Afterwards nobody can.
            number = desk()["key"]; again = f"/me/assistants/keys/{number}/show"
            assert made["shown_until"] and page(SKY,"POST",again,{})["token"] == key and next(p for p in mine_page()["programs"] if p["key"] == number)["shown_until"]
            page(VEGA,"POST",again,{},410); assert key not in json.dumps(call("GET","/agents/personal"))
            with patch.object(personal.time,"monotonic",lambda now=time.monotonic():now+personal.AGAIN+1):
                page(SKY,"POST",again,{},410); assert next(p for p in mine_page()["programs"] if p["key"] == number)["shown_until"] is None
            page(SKY,"POST",again,{},410); assert (await ask(key,"about"))["you"] == "sky" and not personal._new
            assert key.startswith(personal.PREFIX) and key not in json.dumps(mine_page()) and set(await tools(key)) == await tools(mine)
            hello = await ask(key,"about",program="anything/1"); assert (hello["you"],hello["signed_in_with"],hello["profile"]) == ("sky","key","personal")
            with connect() as db:
                assert key not in json.dumps(db.execute("SELECT * FROM personal_key").fetchall(),default=str)
            for wrong in (key+"x",personal.PREFIX+"x",personal.PREFIX): assert await ask(wrong,"about") == 401
            for wrong in ("",  "   ","x"*41,"a\nb"): page(SKY,"POST","/me/assistants/keys",dict(program=wrong),422)
            leave("key","Desk","read"); assert "propose_change" not in await tools(key) and "propose_change" in await tools(mine); leave("key","Desk","suggest")
            # The same name again replaces it. Somebody else cannot end it.
            new = page(SKY,"POST","/me/assistants/keys",dict(program="Desk"))["token"]; assert await ask(key,"about") == 401 and (await ask(new,"about"))["you"] == "sky"
            at = desk()["key"]; page(VEGA,"POST",f"/me/assistants/keys/{at}/end",{},404,role="reader")
            # The role of the last sign-in counts, and nobody without one gets a key.
            with connect() as db:
                groups.remember(db,Principal(tenant,SKY,"sky","reader"),"reader",[])
            assert await tools(new) == reads | acts | {"send_feedback"}
            with connect() as db:
                groups.remember(db,Principal(tenant,SKY,"sky","administrator"),"administrator",[])
            assert "read_log" in await tools(new); page(HOME+"#9","POST","/me/assistants/keys",dict(program="Desk"),409,role="reader")
            with patch.dict(os.environ,OIDC_ISSUER="https://new.example.org/"):
                assert await ask(new,"about") == 401
            assert await ask(new,"about") != 401
            # Stopped for everybody, and allowed again.
            rules(on=False); assert [await ask(t,"about") for t in (new,mine)] == [401,401] and mine_page()["on"] is False; rules()
            assert (await ask(new,"about"))["you"] == "sky"
            # What the administrator sees, and ending all keys of a person. A refused sign-in does the same.
            seen = call("GET","/agents/personal"); assert {(c["account"],c["way"],c["program"]) for c in seen["connections"]} >= {(SKY,"key","Desk"),(SKY,"key","Claude-User"),(VEGA,"key","Claude-User")} and new not in json.dumps(seen)
            page(SKY,"POST","/agents/personal/end",dict(account=SKY),403,role="reviewer"); assert call("POST","/agents/personal/end",dict(account=SKY))["ended"] > 1 and await ask(new,"about") == 401 and await ask(mine,"about") == 401
            last = page(SKY,"POST","/me/assistants/keys",dict(program="Desk"))["token"]; assert (await ask(last,"about"))["you"] == "sky"
            with connect() as db:
                assert callers.end_keys(db,tenant,SKY,SKY) == 1 and callers.end_keys(db,tenant,SKY,SKY) == 0
            assert await ask(last,"about") == 401
            with connect() as db:
                callers.end_keys(db,tenant,VEGA,VEGA)
            for n in range(personal.KEYS): page(VEGA,"POST","/me/assistants/keys",dict(program=f"Lamp {n}"),role="administrator")
            page(VEGA,"POST","/me/assistants/keys",dict(program="One more"),409)

            # The time that a connection lasts, without waiting for it.
            with connect() as db:
                now = db.execute("SELECT now() AS at").fetchone()["at"]
                for name,age,left in (("old",31,30),("short",10,30),("long",10,365)):
                    db.execute("INSERT INTO personal_key(tenant,key_hash,account,name,program,expires_at,recorded_at) VALUES (%s,%s,%s,'sky',%s,%s,%s)",
                               (tenant,callers.digest(personal.PREFIX+name+tenant),SKY,name,now+timedelta(days=left-age),now-timedelta(days=age)))
            use = lambda n:ask(personal.PREFIX+n+tenant,"about")
            assert await use("old") == 401 and await use("short") != 401 and await use("long") != 401
            rules(days=7); assert await use("short") == 401 and await use("long") == 401
            rules(days=365); assert await use("short") != 401 and await use("old") == 401; rules()
            # Somebody who left has no assistants, whatever the last role was.
            with patch("core.people.links",lambda db,t:{SKY:dict(state="linked",person=sky)}), patch("core.articles.directory",lambda db,t:{sky:dict(active=False)}), connect() as db:
                assert people.person_now(db,tenant,SKY,"sky") is None

            # A machine agent has the role of its group. Log messages are a right of their own, and off at first.
            group = call("POST","/agents/groups",dict(name="Night watch",profile="consult"))["group"]
            call("POST","/agents/members",dict(agent=comet,group=group)); call("POST","/agents/tokens",dict(agent=comet,device="shed",days=1),422)
            # A new one gets its record, somebody responsible and its group in one step, or nothing at all.
            for wrong in (dict(party=str(uuid4())),dict(group=str(uuid4())),dict(name=" "),dict(name="Comet")):
                call("POST","/agents/new",dict(name="Halley",party=robin,group=group) | wrong,422)
            halley = call("POST","/agents/new",dict(name="Halley",party=robin,group=group))["agent"]; d = call("GET","/agents/access")
            assert sorted(d["agents"].values()) == ["Comet","Halley"] and d["members"][halley] == group and [c["name"] for c in d["charge"][halley]] == ["Robin"]
            page(SKY,"POST","/agents/new",dict(name="Lyra",party=robin,group=group),403,role="reviewer")
            call("POST","/agents/charge",dict(agent=comet,party=robin)); key = call("POST","/agents/tokens",dict(agent=comet,device="shed",days=1))["token"]
            assert "read_log" not in await tools(key) and "does not include" in await ask(key,"read_log",id=dome) and "does not include" in await ask(key,"my_tasks")
            revision = lambda:next(g["revision"] for g in call("GET","/agents/access")["groups"] if g["grp"] == group)
            for wrong in (dict(profile="consult",rights=["everything"]),dict(profile="guest",rights=["logs"])):
                call("POST","/agents/groups",dict(group=group,revision=revision(),name="Night watch",**wrong),422)
            call("POST","/agents/groups",dict(group=group,revision=revision(),name="Night watch",profile="consult",rights=["logs"]))
            assert (await ask(key,"read_log",id=dome))["read"] == 1 and asked[-1][2] == "agent:"+comet and "log messages" in (await ask(key,"about"))["may"]
            assert "does not include" in await ask(key,"my_tasks")
            call("POST","/agents/groups",dict(group=group,revision=revision(),name="Night watch",profile="consult")); assert "does not include" in await ask(key,"read_log",id=dome)
            # An account of an agent never becomes a person, in either form of the account.
            with connect() as db:
                db.execute("INSERT INTO agent_account(tenant,account,name,agent,actor) VALUES (%s,%s,'x',%s,'chair')",(tenant,HOME+"#21",comet))
                people.write(db,tenant,HOME+"#21","x","waiting",None,"chair")
            assert await ask(signed("21"),"about") == 401 and await ask(signed(groups=["board","robots"]),"about") == 401

            # Both types are told apart, with names and without a question or an answer.
            d = call("GET","/agents/access"); calls = d["calls"]
            assert {bool(c["program"]) for c in calls if c["profile"] == "personal"} == {True} and {c["program"] for c in calls if c["name"].startswith("Comet")} == {""} and "Disk is full" not in json.dumps(d)

asyncio.run(main())
print("PASS a personal agent has the rights of its person and only suggests, a machine agent has those of its group")
