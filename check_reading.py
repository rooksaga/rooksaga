"""Guests of an invented cabin and an invented observatory read what is open to them, and find no trace of anything else."""
import base64
import io
import json
import os
from uuid import uuid4

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from PIL import Image

tenant, login = uuid4().hex, uuid4().hex
PEOPLE = dict(chair="administrator",Robin="reviewer",Altair="reader",Kim="guest",Lee="guest",Sol="guest")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in PEOPLE.items()} | {"far":dict(tenant="far-"+tenant,token=login,role="guest")}))
import agents
import mcp_server
from core import reading
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:300])
    return r.json() if "json" in r.headers.get("content-type","") else r.text


def save(kind, **values):
    return call("POST","/inventory",dict(revision=call("GET","/inventory")["revision"],kind=kind,reason=values.pop("reason","Checked"),**values)).get("ref")


# Groups follow the access provider, so this test writes them as the provider's groups would arrive.
CABIN, DOME, OLD = str(uuid4()), str(uuid4()), str(uuid4())
with connect() as db:
    for key,name,active in ((CABIN,"Cabin guests",True),(DOME,"Dome guests",True),(OLD,"Last year",False)):
        db.execute("""INSERT INTO directory_revision(tenant,id,revision,kind,name,members,active,actor,purposes,role,external)
            VALUES (%s,%s,1,'group',%s,'{}',%s,'chair','{audience}','guest',%s)""",(tenant,key,name,active,"ext-"+name))
    for who,groups in (("Kim",[CABIN]),("Lee",[DOME,OLD])):
        db.execute("INSERT INTO account_role(tenant,account,name,role,base,groups) VALUES (%s,%s,%s,'guest',NULL,%s::uuid[])",(tenant,who,who,groups))
# Without a connected provider such a group cannot be made on the page.
call("POST","/directory",dict(kind="group",name="Friends",purposes=["audience"],external="friends"),409)
call("POST","/directory",dict(kind="group",name="Friends",purposes=["audience"]),422)
call("POST","/directory",dict(kind="group",name="Friends",purposes=["audience","team"],external="friends"),422)

steward = call("POST","/directory",dict(kind="user",name="Vega Secretname"))["id"]
router = save("item",name="Cabin router Hidden7",category="Host",fields=dict(address="192.0.2.77"))


def library(name, audience=(), code=200, opens=True, **more):
    return call("POST","/knowledge/libraries",dict(name=name,audience=list(audience),opens=opens,**more),code).get("library")


def article(title, text, home=None, status="published", **more):
    key = call("POST","/knowledge/articles",dict(revision=0,status=status,title=title,markdown=text,steward=steward,links=[dict(kind="item",ref=router)]))["article"]
    if home:
        call("POST",f"/knowledge/articles/{key}/library",dict(before=FIRST,library=home,opens=True,**more))
    return key


FIRST = call("GET","/knowledge/libraries")["first"]
library("Cabin guide",[CABIN],409,opens=False); library("Cabin guide",["nobody"],422); library("Cabin guide",[OLD],422)
cabin = library("Cabin guide",[CABIN],contact="Call Robin at the shed")
dome = library("Dome technology",[DOME]); rules = library("House rules",[reading.EVERY]); plain = library("Workshop")
heater = article("Turn on the heater","# When it is cold\nPress the red button for three seconds.\n\n# Kold hytte\nTryk på den røde knap.",cabin)
sauna = article("The sauna","Wait until the light is green. The heater warms the stones.",cabin)
secret = article("How the cabin network is separated","The router has the address 192.0.2.77.",cabin,team_only=True)
opening = article("Opening the dome","Turn the crank slowly.",dome)
quiet = article("Quiet hours","Please be quiet from ten in the evening.",rules)
inner = article("Lamp repair","Unplug the lamp.",plain); common = article("Plans","Only for us.")
draft = article("Draft about the heater","Not checked.",status="draft")


def sees(who, as_=""):
    d = call("GET","/reading"+("?audience="+as_ if as_ else ""),by=who)
    return {l["name"]:[a["title"] for a in l["articles"]] for l in d["libraries"]}


def finds(text, who="Kim"):
    return [a["title"] for a in call("GET","/reading/search?text="+text,by=who)["found"]]


# Everybody sees what is theirs. No group, or a group that is closed, gives only what is open to all guests.
assert sees("Kim") == {"Cabin guide":["The sauna","Turn on the heater"],"House rules":["Quiet hours"]}
assert sees("Lee") == {"Dome technology":["Opening the dome"],"House rules":["Quiet hours"]}
assert sees("Sol") == {"House rules":["Quiet hours"]} and sees("far") == {}
assert len(sum(sees("Altair").values(),[])) == 7 == len(sum(sees("Robin").values(),[])), "the team reads everything that is published"

# Every address, also a new one: what is not named for guests is refused.
# A computer that reports has no person: /report asks for the token of this one computer (check_own_report.py), and the program itself is a fixed text without a secret.
# Without a person: they say where an assistant signs in, or need a code that a signed-in person allowed (check_connect.py).
# /emergency takes only a code that a command on the server made (check_emergency.py).
# /setup/backup/state takes only the ticket of whoever began the restore (check_first_page.py).
open_routes = {"/setup/backup/state","/emergency","/emergency/end","/.well-known/oauth-authorization-server","/.well-known/oauth-authorization-server/mcp","/assistants/authorize","/assistants/register","/assistants/token","/health","/ready","/auth/me","/auth/callback","/.well-known/oauth-protected-resource/mcp","/report","/report/computer.sh","/open/{what}"}
example = dict(item="none",question=uuid4(),record=uuid4(),proposal=uuid4(),feedback=uuid4(),article=uuid4(),image=uuid4(),target=1,token=1,ref="none",kind="item",key="openrouter",action="test",provider="proxmox",name="newsreader-italic.woff2")
refused = 0
for route in app.routes:
    if isinstance(route,APIRoute) and route.path not in open_routes:
        for method in route.methods-{"HEAD"}:
            r = web.request(method,route.path.format(**example),auth=("Kim",login),json=None if method == "GET" else {})
            if route.path in reading.ROUTES.get(method,()):
                assert r.status_code in (200,404,422), (route.path,r.status_code)
            else:
                assert r.status_code == 403 and "open to you" in r.text, (method,route.path,r.status_code)
                refused += 1
assert refused > 80, refused
assert "read.js" in call("GET","/",by="Kim") and "dashboard" not in call("GET","/",by="Kim").lower() and "read.js" not in call("GET","/",by="Altair")

# Hidden and unknown give the same answer, for pages, feedback and pictures.
strange = str(uuid4())
for key in (secret,opening,inner,common,draft,strange):
    r = web.get("/reading/articles/"+key,auth=("Kim",login)); assert (r.status_code,r.text) == (404,'{"detail":"Article unavailable"}'), key
    r = web.post("/feedback",auth=("Kim",login),json=dict(kind="problem",target_kind="article",target=key,revision=1,text="Broken")); assert (r.status_code,r.json()["detail"]) == (404,"Unknown record")
assert web.post("/feedback",auth=("Kim",login),json=dict(kind="problem",target_kind="item",target=router,revision=1,text="Broken")).status_code == 404
# Rules for assistants are for the team, also in a library that is open to everybody.
orders = article("Order of the marmots","Marmots live at 192.0.2.",cabin); assert orders in json.dumps(call("GET","/reading",by="Kim")) and call("GET","/reading/search?text=marmots",by="Kim")["found"]
call("POST","/knowledge/articles",dict(article=orders,revision=call("GET","/knowledge/articles/"+orders)["revision"],status="published",type="rules",title="Order of the marmots",markdown="Marmots live at 192.0.2.",steward=steward,links=[]))
assert orders not in json.dumps(call("GET","/reading",by="Kim")) and not call("GET","/reading/search?text=marmots",by="Kim")["found"] and web.get("/reading/articles/"+orders,auth=("Kim",login)).status_code == 404 and orders in json.dumps(call("GET","/reading",by="Altair"))
# A question that no article answers goes to the library it was asked in. A library that is not open does not exist.
question = lambda target,code=200,**v:call("POST","/feedback",dict(dict(kind="question",target_kind="library",target=target,revision=0,text="Where is the wood?"),**v),code,"Kim")
for hidden in (dome,plain,FIRST,strange,"x"): question(hidden,404)
question(cabin,422,kind="thanks"); question(cabin,422,text=" "); question(cabin)
asked = next(f for f in call("GET","/feedback",by="Robin")["feedback"] if f["text"] == "Where is the wood?"); assert (asked["name"],asked["target_kind"]) == ("Cabin guide","library")
assert [f["name"] for f in call("GET","/feedback",by="Kim")["feedback"] if f["text"] == "Where is the wood?"] == ["Cabin guide"] and "Where is the wood?" not in json.dumps(call("GET","/feedback",by="Lee"))
call("POST",f"/feedback/{asked['id']}/stage",dict(seen=0,stage="declined",said="Sorry"),by="Robin")
# A picture belongs to its article.
drawn = io.BytesIO(); Image.new("RGB",(8,8),"navy").save(drawn,format="PNG")
picture = uuid4().hex
shown = call("POST","/knowledge/articles",dict(revision=0,status="published",title="The crank",markdown=f"![Crank](/knowledge/images/{picture})",steward=steward,links=[],
    uploads={picture:base64.b64encode(drawn.getvalue()).decode()}))["article"]
for who,code in (("Kim",404),("Lee",404),("Altair",200)):
    assert web.get("/knowledge/images/"+picture,auth=(who,login)).status_code == code, who
call("POST",f"/knowledge/articles/{shown}/library",dict(before=FIRST,library=dome,opens=True))
for who,code in (("Kim",404),("Sol",404),("Lee",200)):
    assert web.get("/knowledge/images/"+picture,auth=(who,login)).status_code == code, who
call("POST",f"/knowledge/articles/{shown}/library",dict(before=dome,library=FIRST))
page = call("GET","/reading/articles/"+heater,by="Kim")
assert set(page) == {"article","title","library","html","contact","checked","revision","others"} and page["others"] == [] and "red button" in page["html"] and page["contact"] == "Call Robin at the shed"
everything = json.dumps([call("GET","/reading",by="Kim"),page,*[call("GET","/reading/search?text="+t,by="Kim") for t in ("router","network address","192.0.2.77","Hidden7 dome lamp","Vega")]])
for word in ("Hidden7","192.0.2","Secretname","network","Dome","Workshop","Plans","Lamp",steward,router,dome,plain):
    assert word not in everything, word

# Everyday words, also with other endings, in three languages. A word that says nothing finds nothing.
assert finds("it is cold in the cabin")[0] == "Turn on the heater" and finds("Der er koldt, hvordan tænder jeg?")[0] == "Turn on the heater"
assert finds("How do the heaters work?")[0] == "Turn on the heater" and finds("wie geht die sauna")[0] == "The sauna"
assert finds("is it the") == [] and finds("opening the dome") == [] and finds("opening the dome","Lee") == ["Opening the dome"]
nothing = call("GET","/reading/search?text=parking",by="Kim"); assert nothing == dict(found=[],contacts=[dict(library="Cabin guide",contact="Call Robin at the shed")])
call("GET","/reading/search?text="+"x"*301,by="Kim",code=422)

# Thanks and a problem arrive with the team. A guest sees only their own.
call("POST","/feedback",dict(kind="problem",target_kind="article",target=heater,revision=1,text="The button is stuck"),by="Kim")
assert [f["text"] for f in call("GET","/feedback",by="Kim")["feedback"]] == ["The button is stuck","Where is the wood?"] and call("GET","/feedback",by="Lee")["feedback"] == []
assert "The button is stuck" in json.dumps(call("GET","/feedback",by="Robin"))

# An administrator looks at it as an audience. Nobody else can choose.
assert sees("chair",CABIN) == sees("Kim") and sees("chair",reading.EVERY) == sees("Sol")
for who in ("Kim","Altair","Robin"):
    call("GET","/reading?audience="+DOME,by=who,code=404); call("GET",f"/reading/articles/{opening}?audience={DOME}",by=who,code=404)

# A change works with the next call, and wider needs a confirmation.
def current(key):
    return next(l for l in call("GET","/knowledge/libraries")["libraries"] if l["library"] == key)


def change(key, code=200, **new):
    l = current(key)
    return call("POST","/knowledge/libraries",{**{k:l[k] for k in ("library","revision","name","description","active")},**new},code)


change(cabin,audience=[]); assert "Cabin guide" not in sees("Kim") and finds("heater") == [] and call("GET","/reading/articles/"+heater,by="Kim",code=404)
assert "Cabin guests" in change(cabin,409,audience=[CABIN])["detail"]; change(cabin,audience=[CABIN,DOME],opens=True); assert "Cabin guide" in sees("Lee")
change(cabin,name="Guide to the cabin"); assert "Guide to the cabin" in sees("Kim") and current(cabin)["audience"] == [CABIN,DOME] and current(cabin)["contact"], "a new name changes nobody's access"
move = f"/knowledge/articles/{secret}/library"
assert "Cabin guests" in call("POST",move,dict(before=cabin,library=cabin,team_only=False),409)["detail"]
assert "All guests" in call("POST",f"/knowledge/articles/{common}/library",dict(before=FIRST,library=rules),409)["detail"]
call("POST",move,dict(before=cabin,library=rules)); assert "How the cabin network is separated" not in str(sees("Kim")), "still only for the team after a move"
change(rules,active=False); assert "House rules" not in sees("Kim") and "House rules" in sees("Altair")
assert "audience" not in json.dumps(call("GET","/knowledge/libraries",by="Altair")["libraries"]) and call("GET","/knowledge/libraries",by="Altair")["audiences"] == []
for who in ("Robin","Altair"):
    call("POST","/knowledge/libraries",dict(name="Mine",audience=[]),403,by=who)

# The meaning of a word is the same for a guest, an assistant and the pages, also by another name.
from core import words, extensions
assert {k:v for k,v in call("GET","/words",by="Kim").items() if k != "tools"} == words.WORDS | dict(pages=words.WORDS["pages"] | extensions.pages())
assert [x["name"] for x in words.explain("CIs")["found"]] == ["Configuration item"] == [x["name"] for x in words.explain("ci")["found"]]
assert words.explain("source of truth")["found"][0]["name"] == "Authoritative source" and words.explain("zzz")["found"] == [] and "Impact analysis" in words.explain("")["terms"]

# An agent for guests reads the same, and can look up a word.
assert {k for k,v in mcp_server.TOOLS.items() if "guest" in v} == {"about","explain_term","search","get_article","send_feedback"}
bot = call("POST","/graph/records",dict(type="entity",kind="Agent",name="Cabin helper",evidence="Agreed",authority="Club"))
with TestClient(app) as live:
    def app_store(action):
        revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]
        call("POST","/apps/mcp/"+action,dict(revision=revision))
    app_store("install"); app_store("enable")
    call("POST","/agents/groups",dict(name="Cabin bots",profile="guest",audience=["everything"]),422)
    group = call("POST","/agents/groups",dict(name="Cabin bots",profile="guest",audience=[CABIN]))["group"]
    call("POST","/agents/members",dict(agent=bot["id"],group=group)); call("POST","/agents/charge",dict(agent=bot["id"],party=steward)); key = call("POST","/agents/tokens",dict(agent=bot["id"],device="web",days=1))["token"]

    def rpc(method, **params):
        return live.post("/mcp",json=dict(jsonrpc="2.0",id=1,method=method,params=params),headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+key}).json()["result"]

    def ask(tool, **arguments):
        r = rpc("tools/call",name=tool,arguments=arguments); text = r["content"][0]["text"]
        return text if r.get("isError") else json.loads(text)
    assert {t["name"] for t in rpc("tools/list")["tools"]} == {"about","explain_term","search","get_article","send_feedback"}
    assert [r["name"] for r in ask("search",text="it is cold")["results"]] == ["Turn on the heater"] and "red button" in ask("get_article",id=heater)["article_text"]["markdown"]
    assert "rooksaga_library" not in ask("search",text="How do I connect Authentik?")
    none = ask("search",text="which networks exist here, router address"); assert none["results"] == [] and "do not guess" in none["answer"] and none["contacts"][0]["contact"] == "Call Robin at the shed"
    for key_ in (secret,opening,inner,strange):
        assert ask("get_article",id=key_) == ask("get_article",id=strange)
    for tool,arguments in (("get_item",dict(id=router)),("get_context",dict(id=router)),("list_gaps",{}),("browse",{}),("get_live_state",dict(id=router)),("list_choices",{})):
        assert "does not include" in ask(tool,**arguments), tool
    change(cabin,audience=[DOME]); assert ask("search",text="it is cold")["results"] == []
print("PASS guests read what is open to them,",refused,"other addresses refuse them, and nothing hidden leaves a trace")
