"""An assistant that knows only the address connects in an invented rowing club, and several people try to misuse that."""
import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4

import httpx

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory(); os.environ["NODE64_PRIVATE_DIR"] = private.name
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps({"chair":dict(tenant=tenant,token=login,role="administrator")}))
from fastapi.testclient import TestClient
from core import callers
import connecting
from core import groups
import mcp_server
import personal
from api import app, connect, identity
from core.rights import Principal

web = TestClient(app)
HOME, OWN = "https://login.example.org/application/o/web/", "https://club.example.org"
ENV = dict(AUTH_PLUGIN="oidc",OIDC_ISSUER=HOME,OIDC_ORIGIN=OWN,OIDC_CLIENT_ID="web",OIDC_CLIENT_SECRET="fixture",OIDC_GROUP="rowers",OIDC_READER_GROUP="visitors",OIDC_ADMIN_GROUP="board",OIDC_AGENT_GROUP="robots",OIDC_TENANT=tenant)
OAR, COX = HOME+"#7", HOME+"#8"
LATE = "oma_late"+tenant
BACK = "https://assistant.example/api/callback"


def call(method, path, body=None, code=200, headers={"X-Rooksaga":"1"}):
    r = web.request(method,path,auth=("chair",login),json=body,headers=headers)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json() if r.content else None


def page(account, method, path, body=None, code=200, role="administrator", **more):
    app.dependency_overrides[identity] = lambda:Principal(tenant,account,"oar",role)
    try:
        return call(method,path,body,code,**more)
    finally:
        app.dependency_overrides.pop(identity)


def counted():
    with connect() as db:
        mine = "SELECT count(*) AS n FROM personal_key k {} WHERE k.tenant=%s"
        return [db.execute(q,(tenant,)).fetchone()["n"] for q in (mine.format(""),mine.format("JOIN personal_token t ON t.key=k.id"),mine.format("JOIN personal_token t ON t.key=k.id JOIN personal_token_used u ON u.token=t.id"),
                mine.format("JOIN personal_key_end e ON e.key=k.id"),"SELECT count(*) AS n FROM personal_access WHERE tenant=%s")]


call("POST","/apps/mcp/install",dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))
call("POST","/apps/mcp/enable",dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))
rules = lambda on=True,days=30:call("POST","/agents/personal",dict(revision=call("GET","/agents/personal")["revision"],on=on,days=days))


async def main():
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://app") as out:
            async def rpc(token):
                r = await out.post("/mcp",json=dict(jsonrpc="2.0",id=1,method="tools/list",params={}),headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+token} if token else {"Accept":"application/json"})
                return r
            async def tools(token):
                r = await rpc(token); return {t["name"] for t in r.json()["result"]["tools"]} if r.status_code == 200 else r.status_code
            async def introduce(name="Oarbot", addresses=(BACK,), code=201):
                r = await out.post(connecting.INTRODUCE,json=dict(client_name=name,redirect_uris=list(addresses))); assert r.status_code == code, r.text
                return r.json()
            async def token(want=200, **form):
                r = await out.post(connecting.TOKEN,data=form); assert r.status_code == want, (r.status_code,r.text)
                assert r.headers["cache-control"] == "no-store"; return r.json()

            # Without an access provider nothing of this is there, and a personal key is enough.
            rules()
            for path in (mcp_server.METADATA,connecting.ABOUT,connecting.START): assert (await out.get(path)).status_code == 404
            assert (await out.post(connecting.TOKEN,data={})).status_code == (await out.post(connecting.INTRODUCE,json={})).status_code == 404
            made = call("POST","/me/assistants/keys",dict(program="Desk")); assert "search" in await tools(made["token"]) and call("GET","/me/assistants")["direct"] is False

            with patch.dict(os.environ,ENV):
                with connect() as db:
                    groups.remember(db,Principal(tenant,OAR,"oar","administrator"),"administrator",[]); groups.remember(db,Principal(tenant,COX,"cox","reader"),"reader",[])
                assert page(OAR,"GET","/me/assistants")["direct"] is True
                # It finds everything by itself, beginning with the refusal.
                refused = await rpc(""); assert refused.status_code == 401
                where = (await out.get(urlsplit(re.search(r'resource_metadata="([^"]+)"',refused.headers["www-authenticate"])[1]).path)).json()
                assert where["resource"] == OWN+"/mcp" and where["authorization_servers"] == [OWN]
                about = (await out.get("/.well-known/oauth-authorization-server")).json()
                assert about["issuer"] == OWN and about["code_challenge_methods_supported"] == ["S256"] and all(about[k].startswith(OWN+"/") for k in ("authorization_endpoint","token_endpoint","registration_endpoint"))

                # Introducing itself stores nothing, and only safe return addresses are taken.
                before = counted(); known = await introduce(); client = known["client_id"]
                assert known["redirect_uris"] == [BACK] and (await introduce())["client_id"] == client
                for bad in ("http://assistant.example/x","javascript:alert(1)//","https://a.example/#x","https://u:p@a.example/","https://a.example\\@b.example/","//a.example/x","https://","https://a.example:x/","custom://back","https://a.example/\n","https://ä.example/x",7,None,"https://a.example/"+"x"*300):
                    await introduce(addresses=(bad,),code=400)
                await introduce(addresses=(),code=400); await introduce(addresses=[BACK+str(n) for n in range(6)],code=400)
                for body in (b"x",b"[]",b"[["*5000,b"\xff"): assert (await out.post(connecting.INTRODUCE,content=body)).status_code in (400,413)
                assert "<" not in (await introduce(name="<img src=x>"*9))["client_name"]

                verifier = secrets.token_urlsafe(48); challenge = lambda v=verifier:base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).decode().rstrip("=")
                def query(**over):
                    q = dict(response_type="code",client_id=client,redirect_uri=BACK,code_challenge=challenge(),code_challenge_method="S256",state="s&t=1",resource=OWN+"/mcp",scope="any") | over
                    return urlencode({k:v for k,v in q.items() if v is not None})
                # The way in only remembers the request. It sends nobody to the assistant.
                start = await out.get(connecting.START+"?"+query()); kept = re.search(connecting.COOKIE+r"=([^;]+)",start.headers["set-cookie"])
                assert start.headers["location"] == "/" and "Secure" in start.headers["set-cookie"] and base64.urlsafe_b64decode(kept[1]+"==").decode() == query()
                assert (await out.get(connecting.START+"?"+"x"*3000)).status_code == 413

                # What does not fit exactly is refused on the page, and nothing is sent anywhere.
                other = (await introduce(addresses=("https://thief.example/x",)))["client_id"]
                for wrong in (dict(redirect_uri=BACK+"x"),dict(redirect_uri=BACK[:-1]),dict(redirect_uri=BACK+"?a=1"),dict(redirect_uri=BACK.replace("https","http")),dict(redirect_uri="https://thief.example/x"),dict(redirect_uri=None),
                              dict(client_id=other),dict(client_id=client[:-2]),dict(client_id="x"),dict(client_id=None),dict(client_id=connecting.FIRST+"["*3000),dict(code_challenge_method="plain"),dict(code_challenge_method=None),
                              dict(code_challenge=None),dict(code_challenge="short"),dict(response_type="token"),dict(resource="https://other.example/mcp"),dict(state="x"*2001)):
                    for step in ("asked","allow"):
                        said = page(OAR,"POST","/me/assistants/"+step,dict(query=query(**wrong)) | (dict(program="Oarbot",state="suggest") if step == "allow" else {}),422); assert set(said) == {"detail"}, wrong
                page(OAR,"POST","/me/assistants/asked",dict(query=query()+"&redirect_uri=https%3A%2F%2Fthief.example%2Fx"),422)
                assert counted() == before

                seen = page(OAR,"POST","/me/assistants/asked",dict(query=query()))
                # Nobody can be asked here, so a connection lasts seven days and not thirty.
                assert (seen["host"],seen["name"],seen["days"],seen["before"],seen["taken"],seen["here"]) == ("assistant.example","Oarbot",7,{},[],False)
                assert parse_qs(urlsplit(seen["no"]).query)["error"] == ["access_denied"] and seen["no"].startswith(BACK+"?")

                def allow(program="Oarbot", state="suggest", account=OAR, code=200, role="administrator", headers={"X-Rooksaga":"1"}, **over):
                    to = page(account,"POST","/me/assistants/allow",dict(query=query(**over),program=program,state=state),code,role,headers=headers)
                    return to and to.get("to") and {k:v[0] for k,v in parse_qs(urlsplit(to["to"]).query).items()} | dict(at=to["to"].split("?")[0])
                # Nobody presses it from another page or without signing in, and more than suggesting is chosen later.
                allow(code=403,headers={}); allow(state="accept",code=403); allow(state="off",code=422)
                assert (await out.post("/me/assistants/allow",json=dict(query=query(),program="x",state="read"),headers={"X-Rooksaga":"1"})).status_code in (401,303)
                assert counted() == before

                go = lambda c,**over:dict(grant_type="authorization_code",code=c["code"],client_id=client,redirect_uri=BACK,code_verifier=verifier) | over
                given = allow(); assert given["state"] == "s&t=1" and given["iss"] == OWN and given["at"] == BACK and counted() == before
                got = await token(**go(given)); assert got["token_type"] == "Bearer" and 3500 < got["expires_in"] <= 3600
                assert "propose_change" in await tools(got["access_token"])
                # The code works once. With a wrong proof, address or client it is worth nothing, and also gone.
                assert (await token(400,**go(given)))["error"] == "invalid_grant" and "propose_change" in await tools(got["access_token"])
                for wrong in (dict(code_verifier="x"*43),dict(code_verifier=""),dict(redirect_uri=BACK+"x"),dict(client_id=other)):
                    c = allow(); await token(400,**go(c,**wrong)); await token(400,**go(c))
                late = allow()
                with patch.object(connecting.time,"monotonic",lambda now=time.monotonic():now+connecting.MINUTE+1): await token(400,**go(late))
                await token(400,grant_type="password"); await token(400,grant_type="authorization_code"); await token(400,grant_type="refresh_token",refresh_token="x")
                # Nothing that lets somebody in stands in the database.
                with connect() as db:
                    held = json.dumps([db.execute("SELECT * FROM "+t).fetchall() for t in ("personal_token","personal_key","personal_access")],default=str)
                assert not any(x in held for x in (got["access_token"],got["refresh_token"],given["code"],verifier))
                mine = lambda account=OAR,role="administrator":{p["program"]:p for p in page(account,"GET","/me/assistants",role=role)["programs"]}
                assert mine()["Oarbot"]["client"] == "assistant.example" and mine()["Oarbot"]["until"] and got["access_token"] not in json.dumps(page(OAR,"GET","/me/assistants"))
                # A renewal is not an access, and an access is no renewal.
                assert await tools(got["refresh_token"]) == 401; fresh = lambda t,**over:dict(grant_type="refresh_token",refresh_token=t,client_id=client) | over
                await token(400,**fresh(got["access_token"])); await token(400,**fresh(got["refresh_token"],client_id=other))
                with connect() as db: db.execute("INSERT INTO personal_token(key,kind,token_hash,client_hash,expires_at) SELECT key,'access',%s,client_hash,now()-interval '1 second' FROM personal_token WHERE token_hash=%s",(connecting.digest(LATE),connecting.digest(got["access_token"])))
                assert await tools(LATE) == 401
                next_ = await token(**fresh(got["refresh_token"])); assert "search" in await tools(next_["access_token"])
                # Somebody uses the replaced one: the connection ends for both.
                await token(400,**fresh(got["refresh_token"])); assert "search" in await tools(next_["access_token"])
                with patch.object(connecting,"JUST","0 seconds"): await token(400,**fresh(got["refresh_token"]))
                assert await tools(next_["access_token"]) == await tools(got["access_token"]) == 401; await token(400,**fresh(next_["refresh_token"]))
                assert "Oarbot" not in mine()
                # Two renewals at the same moment give one new access, not two.
                a = await token(**go(allow())); r = await asyncio.gather(*(out.post(connecting.TOKEN,data=fresh(a["refresh_token"])) for _ in range(4))); assert sorted(x.status_code for x in r) == [200,400,400,400]

                # What the person leaves it, and what the person has, counts at once.
                a = await token(**go(allow(state="read"))); assert "propose_change" not in await tools(a["access_token"]) and "search" in await tools(a["access_token"])
                leave = lambda state:page(OAR,"POST","/me/assistants",dict(way="key",program="Oarbot",state=state,revision=mine()["Oarbot"]["revision"]))
                leave("off"); assert await tools(a["access_token"]) == 401; await token(400,**fresh(a["refresh_token"])); leave("accept"); assert "decide_proposal" in await tools(a["access_token"])
                # Reconnecting from the same address keeps it. Another program with the same name does not get it.
                assert page(OAR,"POST","/me/assistants/asked",dict(query=query()))["before"] == {"Oarbot":"accept"}
                b = await token(**go(allow(state="accept"))); assert "decide_proposal" in await tools(b["access_token"]) and await tools(a["access_token"]) == 401
                thief = dict(client_id=other,redirect_uri="https://thief.example/x"); seen = page(OAR,"POST","/me/assistants/asked",dict(query=query(**thief))); assert seen["before"] == {} and seen["taken"] == ["Oarbot"]
                allow(state="accept",code=403,**thief); c = await token(**go(allow(**thief),**thief)); assert "decide_proposal" not in await tools(c["access_token"])
                b = await token(**go(allow()))
                with connect() as db: groups.remember(db,Principal(tenant,OAR,"oar","reader"),"reader",[])
                assert "propose_change" not in await tools(b["access_token"])
                with patch.object(groups,"latest_roles",lambda db,t:{}): assert await tools(b["access_token"]) == 401; await token(400,**fresh(b["refresh_token"]))
                with connect() as db: groups.remember(db,Principal(tenant,OAR,"oar","administrator"),"administrator",[])
                # Ended by the person, by an administrator, and by nobody else.
                at = mine()["Oarbot"]["key"]; page(COX,"POST",f"/me/assistants/keys/{at}/end",{},404,"reader"); assert "search" in await tools(b["access_token"])
                page(OAR,"POST",f"/me/assistants/keys/{at}/show",{},410); page(OAR,"POST",f"/me/assistants/keys/{at}/end",{}); assert await tools(b["access_token"]) == 401
                b = await token(**go(allow())); call("POST","/agents/personal/end",dict(account=OAR)); assert await tools(b["access_token"]) == 401
                cox = await token(**go(allow(account=COX,role="reader"))); assert "send_feedback" in await tools(cox["access_token"]) and "propose_change" not in await tools(cox["access_token"])

                # After its days it has to be connected again, and that is all.
                b = await token(**go(allow()))
                with connect() as db: db.execute("INSERT INTO personal_key(tenant,key_hash,account,name,program,client,expires_at,recorded_at) SELECT tenant,'old'||key_hash,account,name,'Old',client,now()+interval '9 days',now()-interval '31 days' FROM personal_key WHERE id=%s",(mine()["Oarbot"]["key"],))
                with connect() as db: db.execute("INSERT INTO personal_token(key,kind,token_hash,client_hash,expires_at) SELECT %s,kind,'old'||token_hash,client_hash,expires_at FROM personal_token WHERE key=%s",(mine()["Old"]["key"],mine()["Oarbot"]["key"]))
                assert mine()["Old"]["over"]; real = connecting.digest
                with patch.object(connecting,"digest",lambda t:"old"+real(t) if t.startswith(("oma_","omr_")) else real(t)): assert await tools(b["access_token"]) == 401; await token(400,**fresh(b["refresh_token"]))
                assert "search" in await tools(b["access_token"]); d = await token(**go(allow("Old"))); assert "search" in await tools(d["access_token"]) and not mine()["Old"]["over"]
                # With a provider that can be asked: it lasts thirty days, and before each renewal the provider says whether the person may still come in.
                said = dict(answer="p2",asked=[])
                async def still(renewal, subject):
                    said["asked"].append((renewal,subject)); await asyncio.sleep(.02)
                    if isinstance(said["answer"],Exception): raise said["answer"]
                    return said["answer"]
                async def asks(): return True
                app.state.provider = SimpleNamespace(asks=asks,still=still)
                def confirmed(renewal="p1", account=OAR, by=None):
                    to = page(account,"POST","/me/assistants/allow",dict(query=query(),program="Asked",state="suggest"))["to"]; assert to.startswith(connecting.CONFIRM+"?ticket=") and "code" not in to
                    ticket = parse_qs(urlsplit(to).query)["ticket"][0]; back = connecting.finish(ticket,Principal(tenant,by or account,"oar","administrator"),renewal)
                    assert connecting.finish(ticket,Principal(tenant,account,"oar","administrator"),renewal) is None
                    return back and {k:v[0] for k,v in parse_qs(urlsplit(back).query).items()}
                files = lambda:sorted(os.listdir(private.name))
                assert page(OAR,"POST","/me/assistants/asked",dict(query=query()))["days"] == 30 and confirmed(by=COX) is None and files() == []
                e = await token(**go(confirmed())); n = mine()["Asked"]["key"]; assert files() == [f"assistant-{n}"] and connecting.kept(n) == "p1"
                assert os.stat(os.path.join(private.name,files()[0])).st_mode & 0o077 == 0
                with connect() as db: assert db.execute("SELECT expires_at-recorded_at AS d FROM personal_key WHERE id=%s",(n,)).fetchone()["d"].days == 30
                e2 = await token(**fresh(e["refresh_token"])); assert said["asked"] == [("p1",OAR)] and connecting.kept(n) == "p2" and "search" in await tools(e2["access_token"])
                # It does not answer: nothing is used up, and the same renewal works later.
                for trouble in (OSError("down"),ValueError("strange")):
                    said["answer"] = trouble; assert (await token(503,**fresh(e2["refresh_token"])))["error"] == "temporarily_unavailable"
                # Somebody without the right renewal cannot make Rooksaga ask.
                before = len(said["asked"]); await token(400,**fresh("omr_x")); await token(400,**fresh(e2["refresh_token"],client_id=other)); assert len(said["asked"]) == before
                said["answer"] = "p3"; r = await asyncio.gather(*(out.post(connecting.TOKEN,data=fresh(e2["refresh_token"])) for _ in range(3)))
                assert sorted(x.status_code for x in r) == [200,400,400] and len(said["asked"]) == before+1 and not connecting._asking
                # It says no: the connection ends at once, with everything that belongs to it.
                e = await token(**go(confirmed())); assert "search" in await tools(e["access_token"]); said["answer"] = None
                await token(400,**fresh(e["refresh_token"])); assert await tools(e["access_token"]) == 401 and files() == [] and "Asked" not in mine()
                # Without what it needs to ask, it does not simply go on.
                said["answer"] = "p4"; e = await token(**go(confirmed())); os.unlink(os.path.join(private.name,files()[0])); await token(400,**fresh(e["refresh_token"])); assert await tools(e["access_token"]) == 401
                del app.state.provider
                # A program on the same computer may take another port, and nothing else.
                near = (await introduce(addresses=("http://localhost:3118/callback",)))["client_id"]
                assert page(OAR,"POST","/me/assistants/asked",dict(query=query(client_id=near,redirect_uri="http://localhost:4000/callback")))["here"]
                page(OAR,"POST","/me/assistants/asked",dict(query=query(client_id=near,redirect_uri="http://localhost:4000/other")),422)
                # Switched off means off, at every door.
                rules(False); assert await tools(d["access_token"]) == 401 and (await out.get(connecting.ABOUT)).status_code == (await out.post(connecting.TOKEN,data=fresh(d["refresh_token"]))).status_code == 404
                rules(); assert "search" in await tools(d["access_token"])
                # A client ID for machine agents at the provider changes nothing for people.
                also = callers.switched_on(connect) | dict(client_id="agents",issuer="https://login.example.org/application/o/agents/")
                with patch.object(callers,"switched_on",lambda c:also), patch.object(mcp_server,"switched_on",lambda c:also):
                    assert (await out.get(mcp_server.METADATA)).json()["authorization_servers"] == [OWN,also["issuer"]] and (await out.get(connecting.ABOUT)).status_code == 200 and "search" in await tools(d["access_token"])


asyncio.run(main())
print("PASS an assistant that knows only the address connects, and nobody else gets in")
