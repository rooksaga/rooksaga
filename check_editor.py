"""An editor in an invented stargazing club keeps the records. Settings, prices and rights stay with administrators."""
import json
import os
from datetime import date, datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:chair",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("chair","administrator"),("Robin","editor"),("Altair","reviewer"))} |
    {"elsewhere":dict(tenant="other",token=login,role="editor")}))
import amend
from core import editing
import mcp_server
import nightly
import together
from core.callers import Caller
from api import app, connect
from core.rights import Principal
from core.rights import full, manager

client = TestClient(app)


def call(method, path, body=None, code=200, by="Robin"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert code is None or r.status_code == code, (by,method,path,r.status_code,r.text[:300])
    return r if code is None else r.json()


def save(kind="item", by="Robin", code=200, **body):
    r = call("POST","/inventory",dict(dict(reason="Checked"),**body,kind=kind,revision=call("GET","/inventory",by="chair")["revision"]),code,by)
    return r.get("ref")


for name in ("chair","Robin","Altair"):
    call("GET","/auth/me",by=name)
# An editor sees the page for import and export as before, although the file itself stays with administrators.
assert set(call("GET","/knowledge/exchange")) == {"profiles","example"}; call("GET","/knowledge/exchange",code=403,by="Altair")
call("POST","/knowledge/exchange",{},403)
who = {e["name"]:k for k,e in call("GET","/knowledge/articles")["directory"].items()}

# 1. The list names only addresses that exist. Everywhere else an editor is refused like a reviewer, or gets the same answer.
there = {(m,r.path) for r in app.routes if isinstance(r,APIRoute) for m in r.methods}
assert not (gone := {(m,p) for m,paths in editing.ROUTES.items() for p in paths}-there), gone
me = Principal(tenant,"basic:Robin","Robin","editor")
for method, path in there:
    on = editing.on(me,method,path)
    assert manager(on) == (path in editing.ROUTES.get("GET" if method == "HEAD" else method,())) and not full(on), (method,path)
    for role in ("reader","reviewer","administrator","guest","agent"):
        assert not editing.on(Principal(tenant,"x","x",role),method,path).edits
assert not manager(editing.on(Principal("other","x","x","editor"),"POST","/inventory"))
example = dict(item="none",ref="none",kind="item",name="none",key=uuid4(),target=1,token=1,provider="loki",app_id="loki",what="tasks")
fill = lambda path:__import__("re").sub(r"\{(\w+)(:\w+)?\}",lambda m:str(example.get(m[1],uuid4() if m[1] not in ("id","app") else "none")),path)
# These end a session or change what the person sees. They belong to everybody.
OWN = ("/me/","/auth/","/emergency","/assistants/","/feedback","/report","/open/")
same = 0
for method, path in sorted(there):
    if method == "HEAD" or path in editing.ROUTES.get(method,()) or path.startswith(OWN) or path.startswith("/.well-known"):
        continue
    at, body = fill(path), None if method == "GET" else {}
    a, b = (call(method,at,body,None,n) for n in ("Robin","Altair"))
    assert a.status_code == b.status_code, (method,path,a.status_code,b.status_code,a.text[:200],b.text[:200]); same += 1
    if method == "GET" and "json" in a.headers["content-type"] and isinstance(a.json(),dict):
        assert not a.json().get("manager"), path
assert same > 100, same
for path in ("/apps","/people/access","/settings/history","/classes","/directory"):
    assert ("GET",path) not in there or path not in editing.ROUTES["GET"]
print("PASS an editor has exactly the listed addresses, and is a reviewer on",same,"others")

# 2. The records. A class and a link to a source are not among them.
hut = save("place",name="Hill hut",category="Site")
mount, photos = save(name="mount-pc",category="Host",place=hut), save(name="Night photos",category="Business service")
save("relation",subject=photos,target=mount,name="depends on")
save("class",name="Telescope",parent="host",code=403); save("link",provider="proxmox",ref="x",action="undo",code=403)
save("mapping",ref="proxmox",category="Host",code=403)
save(name="mount-pc",category="Host",by="Altair",code=403)
state = call("GET","/inventory"); assert state["manager"] and not state["full"] and state["feeders"] == [], (state["manager"],state["full"])
assert call("GET","/inventory",by="chair")["full"] and not call("GET","/inventory",by="Altair")["manager"]
text = dict(revision=0,title="Start the mount",markdown="Press the green button.",steward=who["Robin"],links=[dict(kind="item",ref=mount)])
article = call("POST","/knowledge/articles",text|dict(status="published"))["article"]
draft = call("POST","/knowledge/articles",text|dict(status="draft",title="Park the mount"))["article"]
assert draft in {a["article"] for a in call("GET","/knowledge/articles")["latest"]} and call("GET","/knowledge/articles",by="Altair")["latest"] == []
call("GET",f"/knowledge/articles/{article}/history"); call("GET",f"/knowledge/articles/{article}/history",code=403,by="Altair")

# Rules for assistants stay with administrators: new ones, a draft of them, a change, and an article that turns into rules.
rule = text|dict(type="rules",title="Our huts",markdown="The hut on the hill is the site Hill hut.",links=[])
for status in ("draft","published"):
    call("POST","/knowledge/articles",rule|dict(status=status),403)
kept = call("POST","/knowledge/articles",rule|dict(status="published"),by="chair")
call("POST","/knowledge/articles",rule|dict(article=kept["article"],revision=kept["revision"],status="archived"),403)
call("POST","/knowledge/articles",rule|dict(article=kept["article"],revision=kept["revision"],type="article",status="published"),403)
call("POST","/knowledge/articles",text|dict(article=article,revision=1,type="rules",status="published"),403)
print("PASS an editor keeps CIs, locations, relationships and articles, but no class, no link to a source and no rules")

# 3. Rights and prices. An editor makes nobody responsible, gives no role and sees no price.
# Long enough that no random ID has these digits.
spy = lambda out:"98765432" in json.dumps(out) or "987654.32" in json.dumps(out) or "S-0815" in json.dumps(out)
box = call("POST","/owned/assets",dict(name="Mount box",kind="Computer",state="in stock",serial="S-0815",amount=98765432,currency="EUR"),by="chair")["record"]
call("POST",f"/owned/assets/{box}/use",dict(item=mount,use=0,since=str(date.today())),by="chair")
assert spy(call("GET","/owned",by="chair"))
for path in ("/owned",f"/owned/item/{mount}","/inventory","/tasks","/overview","/proposals"):
    r = call("GET",path,code=None); assert r.status_code in (200,404) and not spy(r.text), (path,r.text[:200])
call("POST","/owned/assets",dict(name="Spare box",kind="Computer",state="in stock"),403)
call("POST","/handover",dict(items=[mount],party=who["Robin"],lasting=True),None)
assert not call("GET","/knowledge/articles",by="chair")["directory"][who["Robin"]].get("role")
graph = call("GET","/graph",code=None,by="chair")
assert graph.status_code != 200 or not any(r.get("name") == "accountable for" for r in graph.json().get("records",[]))
r = call("POST","/directory",dict(kind="group",name="Board",members=[who["Robin"]],active=True,purposes=["access"],role="administrator",external="board"),None); assert r.status_code in (403,409,422), r.text
assert "owner" not in {g["what"] for g in call("GET",f"/inventory/missing/{mount}")} and "owner" in {g["what"] for g in call("GET",f"/inventory/missing/{mount}",by="chair")}

# 4. The own assistant. With an asset in it, a suggestion waits for an administrator, and an editor does not see its values.
by = lambda name,role,**more:Caller(tenant,"assistant:basic:"+name,name,"key","personal",True,subject=name,role=role,program="test",**more)
robin, chair, altair = by("Robin","editor",accepts=True), by("chair","administrator",accepts=True), by("Altair","reviewer",accepts=True)
can = lambda c:{t for t in mcp_server.TOOLS if mcp_server.may(c,t)}
assert can(chair)-can(robin) == mcp_server.BEYOND | {"read_log"} and {"propose_change","propose_locations","propose_article","decide_proposal","point_out_same"} <= can(robin)-can(altair), can(chair)-can(robin)
assert not can(by("Robin","editor",limited=True)) & mcp_server.SUGGESTS and "decide_proposal" not in can(by("Robin","editor"))
assert "suggests" in mcp_server.text_for(robin) and "suggests" not in mcp_server.text_for(altair)

new = lambda name:together.NewCI(name=name,class_id="Host",purpose="Turns the dome")
plain = together.propose(connect,tenant,"Robin","key","",0,new("dome-pc"),None,[],None,"New computer","Robin said so")
dear = together.propose(connect,tenant,"Robin","key","",0,new("guide-pc"),together.Device(name="Guide box",kind="Computer",serial="S-0815-B",price="4711",currency="EUR"),[],None,"New computer","A receipt")
one, two = plain["proposal"], dear["proposal"]
asked = {p["id"]:p for p in call("GET","/proposals")["open"]}
assert asked[one]["rows"] and not asked[two]["rows"] and not spy(asked) and spy(call("GET","/proposals",by="chair"))
assert "proposal:"+one in {t["key"] for t in call("GET","/tasks")["tasks"]} and "proposal:"+two not in {t["key"] for t in call("GET","/tasks")["tasks"]}
assert "proposal:"+two in {t["key"] for t in call("GET","/tasks",by="chair")["tasks"]}
shown = call("GET","/waiting/"+two); assert shown["may"] is False and not spy(shown)
call("POST","/proposals/"+two,dict(outcome="accepted"),403); call("POST","/waiting/"+two,dict(outcome="accepted",seen=shown["seen"]),403)
shown = call("GET","/waiting/"+one); assert shown["may"] is True
call("POST","/proposals/"+one,dict(outcome="accepted"),403,"Altair"); call("POST","/waiting/"+one,dict(outcome="accepted",seen=shown["seen"]))
assert "dome-pc" in {i["name"] for i in call("GET","/inventory")["item"].values()} and "guide-pc" not in {i["name"] for i in call("GET","/inventory")["item"].values()}
call("POST","/proposals/"+two,dict(outcome="accepted"),by="chair")
# The same for another price of an asset that is saved already.
box = next(a for a in call("GET","/owned",by="chair")["assets"] if a["name"] == "Guide box")
later = amend.propose(connect,tenant,"Robin","key","asset",box["record"],box["revision"],amend.Asset(price="8150"),"The receipt says more","A receipt")["proposal"]
asked = next(p for p in call("GET","/proposals")["open"] if p["id"] == later); assert not asked["rows"] and not asked["may"] and "8150" not in json.dumps(asked), asked
assert "proposal:"+later not in {t["key"] for t in call("GET","/tasks")["tasks"]} and "proposal:"+later in {t["key"] for t in call("GET","/tasks",by="chair")["tasks"]}
shown = call("GET","/waiting/"+later); assert shown["may"] is False and "8150" not in json.dumps(shown)
call("POST","/proposals/"+later,dict(outcome="accepted"),403); call("POST","/waiting/"+later,dict(outcome="accepted",seen=shown["seen"]),403)
call("POST","/proposals/"+later,dict(outcome="accepted"),by="chair")
print("PASS an editor decides suggestions, but nothing with an asset, a contract, a price or a responsible person")

# 5. Tasks that only an administrator can do are not in the list of an editor.
kinds = lambda name:{t["kind"] for t in call("GET","/tasks",by=name)["tasks"]}
late = [("backup:none","1","No backup yet","Look at it.",datetime.now(timezone.utc))]
with patch.object(nightly,"open_tasks",lambda *a:late):
    assert "backup" in kinds("chair") and not kinds("Robin") & {"backup","sign-in","lookup"}, (kinds("chair"),kinds("Robin"))
print("PASS an editor gets only tasks that they can do")
