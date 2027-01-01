"""An invented observatory wants to know who may use its services. The sign-in says it for some, a person for the others, and nobody approves what was read."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.mkdir(private.name+"/authentik",0o700)
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:sky",APP_STORE_TENANT=tenant,AUTHENTIK_PRIVATE_DIR=private.name+"/authentik",ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("sky","administrator"),("visitor","reader"),("passerby","guest"))}))
import agent_read
import entitled
from core import extensions
from api import app, connect
from apps.authentik import lets_in
from core.inventory import resolve, snapshot
from psycopg.types.json import Jsonb

client, token, asked = TestClient(app), uuid4().hex, []
def one(name, mode="any", provider=1):
    key = str(uuid4())
    return dict(pk=key,pbm_uuid=key,name=name,provider=provider,policy_engine_mode=mode,launch_url=f"https://{name.split()[-1].lower()}.example.org/")
def tie(to, group="", user="", policy="", **more):
    return dict(pk=str(uuid4()),target=to["pk"],policy=policy or None,group=group and "g-"+group or None,user=len(user) or None,policy_obj=dict(name="secret rule") if policy else None,group_obj=dict(name=group) if group else None,
                user_obj=dict(username=user,name="Robin Private",email="robin@private.example") if user else None,negate=False,enabled=True,dry_run=False,expiring=False,expires=None,order=0)|more
ALBUM, CHAT, LAMP, WIKI = one("Sky Album"), one("Star Chat"), one("Dome Lamp"), one("Handbook",provider=None)
now = dict(apps=[ALBUM,CHAT,LAMP,WIKI],ties=[tie(ALBUM,"Observers"),tie(CHAT,"Volunteers"),tie(CHAT,user="robin@private.example")],status=200)


class Door(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append(self.path); url = urlsplit(self.path); q = dict(parse_qsl(url.query))
        def say(status, body):
            self.send_response(status); self.end_headers(); self.wfile.write(json.dumps(body).encode())
        if self.headers.get("authorization") != "Bearer "+token: return say(403,{})
        rows = now["ties"] if "bindings" in url.path else now["apps"]
        if "bindings" in url.path and now["status"] != 200: return say(now["status"],{})
        if "@accessible" in url.path: return say(200,{"pagination":{"next":0},"results":[]})
        n = int(q["page"]); say(200,{"pagination":{"next":n+1 if n*2 < len(rows) else 0},"results":rows[(n-1)*2:n*2]})

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Door); threading.Thread(target=server.serve_forever,daemon=True).start()


def call(method, path, body=None, code=200, by="sky"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


store = lambda path,code=200,by="sky",**b:call("POST","/apps/authentik/"+path,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "authentik")["revision"],**b),code,by)
save = lambda kind,**b:call("POST","/inventory",dict(dict(reason="Checked"),**b,kind=kind,revision=call("GET","/inventory")["revision"])).get("ref")
item = lambda name,category,**b:save("item",name=name,category=category,**b)
tied = lambda a,name,b:save("relation",subject=a,name=name,target=b)
use = lambda ref,by="sky":call("GET","/may-use/"+ref,by=by)
told = lambda ref:[(r["through"],r["everyone"],r["groups"],r["more"],r["people"]) for r in use(ref)["own"]["read"]]
write = lambda ref,code=200,by="sky",**b:call("POST","/may-use/"+ref,dict(dict(revision=use(ref)["own"]["revision"] if code != 403 else 0),**b),code,by)
tasks = lambda:sorted(t["kind"] for t in call("GET","/tasks")["tasks"])
def again():
    entitled.refresh(connect,tenant,force=True)

# Whom the ties of one application let in, in every form that Authentik has.
who = lambda *t,mode="any":(lambda r:(r["everyone"],r["groups"],r["more"],r["people"]))(lets_in(list(t),mode))
A = ALBUM
assert who() == (True,[],False,0) and who(tie(A,"Observers",enabled=False)) == (True,[],False,0) and who(tie(A,"Observers",dry_run=True)) == (True,[],False,0)
assert who(tie(A,"Observers"),tie(A,"Guides")) == (False,["Guides","Observers"],False,0)
assert who(tie(A,"Observers"),tie(A,"Guides"),mode="all")[2] and not who(tie(A,"Observers"),mode="all")[2], "one of two groups is not enough there"
assert who(tie(A,policy="only at home")) == (False,[],True,0) and who(tie(A,"Observers"),tie(A,policy="only at home")) == (False,["Observers"],True,0)
assert who(tie(A,"Banned",negate=True)) == (False,[],True,0), "a group that is kept out must never stand there as one that may"
assert who(tie(A,"Old hands",expiring=True,expires="2001-01-01T00:00:00Z")) == (False,[],True,0) and who(tie(A,"New hands",expiring=True,expires="2099-01-01T00:00:00Z"))[1] == ["New hands"]
assert who(tie(A,user="robin"),tie(A,user="kim")) == (False,[],False,2)

# Two services with a sign-in, one without, and the machine below them.
rack, album, chat, lamp = item("Dome rack","Host"), item("Sky Album rehearsal","Application",fields=dict(web_addresses="album.example.org")), item("Star Chat","Application",fields=dict(web_addresses="chat.example.org")), item("Dome Lamp","Application",fields=dict(web_addresses="lamp.example.org"))
for a in (album,chat,lamp): tied(a,"runs-on",rack)
photos, evening, wifi, uplink = (item(n,c) for n,c in (("Photos","Business service"),("Friday evening","Business service"),("Club room screen","Business service"),("Uplink","Technical service")))
tied(photos,"depends-on",album); tied(evening,"depends-on",album); tied(evening,"depends-on",chat); tied(wifi,"depends-on",uplink)
# An application behind a technical service serves that one. The people of the club room never meet it.
tied(uplink,"depends-on",lamp)

# Off at first: nothing is asked, and everything works as before.
store("install"); store("connect",endpoint=f"http://127.0.0.1:{server.server_port}",cluster="club",secret=token,open=True); again()
assert not any("bindings" in p for p in asked) and use(photos)["own"] == dict(read=[],said=None,revision=0) and use(photos)["unknown"] == ["Photos"]
store("entitled",403,"visitor",on=True); store("entitled",403,"passerby",on=True)
# Without the permission there is one sentence that says what to do, and the rest of the app goes on.
now["status"] = 403; assert "Can view Policy Binding" in store("entitled",on=True)["message"]; assert "Can view Policy Binding" in use(photos)["problem"] and use(photos,"visitor")["problem"] == ""; now["status"] = 200
before = tasks(); again()
from applications import addressed
with connect() as db: assert addressed(db,tenant)["album.example.org"] == album, addressed(db,tenant)
# What was read counts at once, each group with its own application. No task, no question.
assert told(photos) == [("Sky Album rehearsal",False,["Observers"],False,0)], use(photos)
assert told(evening) == [("Sky Album rehearsal",False,["Observers"],False,0),("Star Chat",False,["Volunteers"],False,1)] and told(wifi) == []
assert tasks() == before
# Neither the name nor the address of a person is kept or shown.
with connect() as db: kept = json.dumps(db.execute("SELECT * FROM signin_group WHERE tenant=%s",(tenant,)).fetchall(),default=str)
assert not [w for w in ("robin","private","secret",token) if w in (kept+json.dumps(use(evening))).casefold()], kept
assert "Handbook" not in kept, "a link without a sign-in lets nobody in"

# A change at the sign-in changes the line with the next reading, in both directions.
now["ties"] = [tie(ALBUM,"Guides"),tie(CHAT,policy="only at home")]; again()
assert told(evening) == [("Sky Album rehearsal",False,["Guides"],False,0),("Star Chat",False,[],True,0)] and tasks() == before
now["ties"] = []; again(); assert told(photos) == [("Sky Album rehearsal",True,[],False,0)] and use(photos)["groups"] == [dict(name="Everyone who can sign in",services=["Photos"])]
# Its groups can be chosen for a group for access, but only if people sign in here with the same provider.
from unittest.mock import patch
outside = lambda by="sky":call("GET","/people/access",by=by)["outside"]
now["ties"] = [tie(ALBUM,"Observers"),tie(CHAT,"Volunteers")]; again(); assert outside() == []
for address, names in (("http://127.0.0.1/application/o/club/",["Observers","Volunteers"]),("https://login.example.org/",[])):
    with patch("known_accounts.home",lambda:address): assert outside() == names, (address,outside())
# A failure keeps the last answer and says so.
now["ties"] = [tie(ALBUM,"Observers"),tie(CHAT,"Volunteers")]; again(); now["status"] = 500; again()
assert told(photos)[0][2] == ["Observers"] and use(photos)["problem"] and token not in use(photos)["problem"]; now["status"] = 200; again(); assert not use(photos)["problem"]

# Where there is no sign-in, a person writes it down.
group = lambda name,members=(),**b:str(call("POST","/directory",dict(kind="group",name=name,members=list(members),**b))["id"])
person = str(call("POST","/directory",dict(kind="user",name="Visitor"))["id"]); guests, crew = group("Guests",[person]), group("Dome crew")
write(wifi,403,"visitor",everyone=True); call("GET","/may-use/"+wifi,None,403,"passerby"); write(wifi,422,everyone=True,groups=[guests]); write(wifi,422,groups=[person]); write(wifi,422,groups=[str(uuid4())])
call("POST","/may-use/"+rack,dict(everyone=True,revision=0),422); call("POST","/may-use/"+uplink,dict(everyone=True,revision=0),422)
write(wifi,groups=[guests,crew]); said = use(wifi)["own"]["said"]; assert ([g["name"] for g in said["groups"]],said["by"]) == (["Guests","Dome crew"],"sky") and said["at"]
call("POST","/may-use/"+wifi,dict(everyone=True,revision=0),409)
assert any(e["relation"] == "may use" and e["source"] == "directory:"+guests and e["target"] == "item:"+wifi for e in call("GET","/graph")["edges"])
write(wifi,everyone=True); assert use(wifi)["groups"] == [dict(name="Everyone here",services=["Club room screen"])]
write(wifi); assert use(wifi)["own"]["said"] is None and use(wifi)["unknown"] == ["Club room screen"]; write(wifi,groups=[guests])

# Who may be affected when the machine stops: on its page, before a restart, in a planned outage, in an incident and for an assistant.
hit = dict(groups=[dict(name="Guests",services=["Club room screen"]),dict(name="Observers",services=["Friday evening","Photos"]),dict(name="Volunteers",services=["Friday evening"])],unknown=[])
pick = lambda d:{k:d[k] for k in ("groups","unknown")}
assert pick(use(rack)) == hit and use(rack)["own"] is None, use(rack)
if "restart" in extensions.features():
    assert call("GET","/restart/"+rack)["may_use"] == hit, use(rack)
assert call("POST","/planned/look",dict(starts="2099-01-01T10:00:00Z",ends="2099-01-01T11:00:00Z",items=[rack]))["may_use"] == hit
made = call("POST","/incidents",dict(said="The pictures do not open",service=photos)); assert call("GET","/incidents/"+made["id"])["may_use"]["groups"] == [dict(name="Observers",services=["Photos"])]
with connect() as db:
    state = snapshot(db,tenant); resolve(state)
    r = agent_read.item(db,tenant,photos); assert r["may_use"]["who"] == ["Observers"] and "not who does" in r["may_use"]["note"] and r["if_it_fails"]["may_be_affected"]["groups"]
    assert agent_read.item(db,tenant,rack)["if_it_fails"]["may_be_affected"] == hit

# Whoever reports something sees first what they may use, and still sees everything.
with connect() as db: db.execute("INSERT INTO account_link(tenant,account,name,state,person,actor) VALUES (%s,'visitor','Visitor','linked',%s,'sky')",(tenant,person))
seen = call("POST","/incidents/look",dict(said=""),by="visitor")["services"]; assert {s["name"]:s["mine"] for s in seen} == {"Photos":False,"Friday evening":False,"Club room screen":True}, seen

# With the groups from the sign-in, the services behind them come first as well. Nobody else gets anything by it.
from core import groups
from entitled import belongs
order = lambda by:{s["name"] for s in call("POST","/incidents/look",dict(said=""),by=by)["services"] if s["mine"]}
with patch("known_accounts.home",lambda:"http://127.0.0.1/application/o/club/"):
    before = [call("GET","/auth/me",by=b)["role"] for b in ("visitor","sky")]; belongs(connect,tenant,"visitor",["observers","Choir"])
    assert order("visitor") >= {"Photos","Friday evening","Club room screen"} and "Photos" not in order("sky") and [call("GET","/auth/me",by=b)["role"] for b in ("visitor","sky")] == before, order("visitor")
    with connect() as db:
        assert db.execute("SELECT groups FROM signin_member WHERE tenant=%s",(tenant,)).fetchone()["groups"] == ["Observers"]
        db.execute("UPDATE signin_member SET recorded_at=now()-interval '31 days' WHERE tenant=%s",(tenant,))
    from entitled import tick
    tick(connect); assert order("visitor") == {"Club room screen"}, "after 30 days without a sign-in it is forgotten"
    for odd in (None,"Observers",[7,None],[]): belongs(connect,tenant,"visitor",odd); assert order("visitor") == {"Club room screen"}, odd
    # Something else that fails after a sign-in keeps nobody out, and what comes after it still gets its turn.
    def broken(*told): raise RuntimeError("Invented")
    with patch.object(groups,"DECIDED",[broken,*groups.DECIDED]): groups.decided(connect,tenant,"visitor",["Observers"])
    assert "Photos" in order("visitor")

# A connection from before there was a place for it counts, until somebody writes it down there.
def old(target, party):
    with connect() as db: db.execute("INSERT INTO graph_revision(tenant,id,revision,body,actor) VALUES (%s,%s,1,%s,'river')",(tenant,uuid4(),Jsonb(dict(type="relationship",name="consumes",kind="",source="directory:"+party,target="item:"+target,role="",binding="",
        evidence="They use it",authority="Club",origin="confirmed",confidence=100,start=None,until=None,active=True,basis=[],criticality="Unassessed",commitment="",support="",outcome="",policy="Read only"))))
quiz = item("Quiz night","Business service"); old(quiz,crew); assert [g["name"] for g in use(quiz)["own"]["said"]["groups"]] == ["Dome crew"] and use(quiz)["own"]["said"]["by"] == "river"
edges = lambda:[(e["relation"],e["source"]) for e in call("GET","/graph")["edges"] if e["target"] == "item:"+quiz and e["source"].startswith("directory:")]
assert edges() == [("may use","directory:"+crew)]; write(quiz,groups=[guests]); assert edges() == [("may use","directory:"+guests)]

# The article from the template stands on the service. One without that heading does not.
def article(title, markdown):
    a = call("POST","/knowledge/articles",dict(revision=0,title=title,markdown=markdown,status="published",steward=person,links=[dict(kind="item",ref=photos,inherit=False)],note="Checked"))
    return str(a.get("article") or a.get("id"))
offer = article("What you get: Photos","## What you get\n\nAll pictures of the dome.\n\n## How you get it\n\nAsk a guide.\n\n## Limits\n\nNo prints."); article("Clean the lens","## Steps\n\nUse a cloth.")
assert use(photos)["offers"] == [offer], (use(photos)["offers"],offer)

# An assistant suggests it, with a new group if there is none yet. Before the yes nothing is saved, and one yes saves both.
import mayuse
from core.articles import directory
from fastapi import HTTPException
def suggest(ref, everyone=False, groups=(), new=None, code=200, why="Told in the talk", text=""):
    try:
        made = mayuse.propose(connect,tenant,"sky","Desk",ref,everyone,list(groups),new and mayuse.Group(**new),why,"My person said so")
    except HTTPException as exc:
        assert (exc.status_code,text in exc.detail) == (code,True), exc.detail; return None
    assert code == 200, made; return made["proposal"]
def entries():
    with connect() as db: return directory(db,tenant)
def answer(key, outcome="accepted", code=200, **v): return call("POST","/waiting/"+key,dict(outcome=outcome,seen=call("GET","/waiting/"+key)["seen"],**v),code)
walk = item("Night walk","Business service"); before, role = entries(), call("GET","/auth/me",by="visitor")["role"]
one_yes = suggest(walk,new=dict(name="Walkers",members=["visitor"])); shown = call("GET","/waiting/"+one_yes)
assert shown["what"] == "Who may use Night walk" and shown["rows"][:3] == [["Who may use it","Walkers (until now nobody wrote it down)"],["New group","Walkers"],["Members","Visitor"]] and not shown["warn"] and shown["may"], shown
assert entries() == before and use(walk)["own"]["said"] is None, "nothing of it is saved"
suggest(walk,new=dict(name="Walkers",members=["Visitor"]),code=409,text="waits already")
made = answer(one_yes); assert made["opens"][0]["id"] == walk, made
walkers = next(e for k,e in entries().items() if k not in before); assert (walkers["name"],walkers["purposes"],walkers["role"],walkers["external"],walkers["level"],list(map(str,walkers["members"]))) == ("Walkers",["team"],None,"",None,[person])
assert len(entries()) == len(before)+1 and [g["name"] for g in use(walk)["own"]["said"]["groups"]] == ["Walkers"] and call("GET","/auth/me",by="visitor")["role"] == role
# Nobody is added, a group is not made twice, and nothing is suggested that is there already.
suggest(walk,new=dict(name="Others",members=["Stranger"]),code=422,text="no active person"); suggest(walk,groups=["Stargazers"],code=422,text="no active group"); suggest(walk,groups=["Visitor"],code=422,text="no active group")
suggest(walk,new=dict(name="walkers",members=["Visitor"]),code=422,text="name it in groups"); suggest(walk,groups=["Walkers"],code=422,text="written down already")
suggest(walk,code=422,text="or say everyone"); suggest(walk,everyone=True,groups=["Walkers"],code=422,text="or say everyone"); suggest(rack,everyone=True,code=422,text="business service")
for odd in (dict(name="Board",members=["Visitor"],purposes=["access"]),dict(name="Board",members=["Visitor"],role="administrator"),dict(name="Board",members=[])):
    try: mayuse.Group(**odd)
    except ValueError: pass
    else: raise AssertionError(odd)
assert len(entries()) == len(before)+1
# Somebody wrote down another answer in the meantime: neither that nor the group is saved.
late = suggest(walk,groups=["Walkers"],new=dict(name="Late team",members=["Visitor"])); revision = use(walk)["own"]["revision"]; call("POST","/may-use/"+walk,dict(everyone=True,revision=revision))
assert "changed this" in call("GET","/waiting/"+late)["warn"][0]; answer(late,code=409); assert use(walk)["own"]["said"]["everyone"] and "Late team" not in {e["name"] for e in entries().values()}
answer(late,"rejected",reason="Everyone now"); back = suggest(walk,groups=["Guests","Walkers"]); assert call("GET","/waiting/"+back)["rows"][0][1] == "Guests, Walkers (until now Everyone here)"
answer(back); assert [g["name"] for g in use(walk)["own"]["said"]["groups"]] == ["Guests","Walkers"]
# What the sign-in says already stands on the suggestion.
twice = suggest(photos,everyone=True); assert "sign-in says already" in call("GET","/waiting/"+twice)["warn"][0]; answer(twice,"rejected",reason="It is known")

# As long as it is on, a new connection is read at once, and not a day later.
del asked[:]; store("connect",endpoint=f"http://localhost:{server.server_port}",cluster="annex",secret=token,open=True); assert any("bindings" in p for p in asked)

# Off again: what was read is gone, and what a person wrote stays.
assert "deleted" in store("entitled",on=False)["message"]; assert told(photos) == [] and use(wifi)["own"]["said"]
with connect() as db: assert not db.execute("SELECT 1 FROM signin_group WHERE tenant=%s UNION ALL SELECT 1 FROM signin_member WHERE tenant=%s",(tenant,tenant)).fetchone()
server.shutdown(); print("PASS entitled")
