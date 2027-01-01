"""An invented rowing club chooses the accounts of new members before they sign in. A key says who somebody is, never what they may do."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.mkdir(private.name+"/authentik",0o700)
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:cox",APP_STORE_TENANT=tenant,AUTHENTIK_PRIVATE_DIR=private.name+"/authentik",ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("cox","administrator"),("visitor","reader"),("writer","reviewer"))}))
import known_accounts
from core import people
from api import app, connect
from core.articles import directory
from core.rights import Principal
from core.groups import latest_roles
from core.responsible import signed_in

client, token, HOME = TestClient(app), uuid4().hex, "https://login.example.org/application/o/club/"
uid = lambda n:(n.encode().hex()+"0"*64)[:64]
one = lambda name,kind="internal",on=True:dict(pk=len(name),uid=uid(name),uuid=str(uuid4()),username=name.lower()+"@club.example",name=name,email=name.lower()+"@private.example",is_active=on,type=kind,groups=["secret group"],attributes={"phone":"secret phone"})
ROWERS = [one("Sky Miller"),one("River Miller"),one("Cox"),one("Night backup","service_account"),one("Old Hand","external",False)]
now, asked = dict(rows=ROWERS,status=200), []


class Door(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append(self.path); path, _, q = self.path.partition("?"); q = dict(p.split("=") for p in q.split("&"))
        def say(status, body):
            self.send_response(status); self.end_headers(); self.wfile.write(json.dumps(body).encode())
        if self.headers.get("authorization") != "Bearer "+token: return say(403,{})
        if path == "/api/v3/core/users/":
            if now["status"] != 200: return say(now["status"],{})
            n = int(q["page"]); return say(200,{"pagination":{"next":n+1 if n*2 < len(now["rows"]) else 0},"results":now["rows"][(n-1)*2:n*2]})
        return say(200,{"pagination":{"next":0},"results":[dict(name="Boat book",provider=1,launch_url="https://boats.example.org")]})

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Door); threading.Thread(target=server.serve_forever,daemon=True).start()


def call(method, path, body=None, code=200, by="cox"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


store = lambda path,code=200,by="cox",**b:call("POST","/apps/authentik/"+path,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "authentik")["revision"],**b),code,by)
seen = lambda:call("GET","/people/known")
person = lambda name:str(call("POST","/directory",dict(kind="user",name=name))["id"])
ahead = lambda who,key,code=200,by="cox":call("POST","/people/ahead",dict(person=who,key=key),code,by)
def arrives(name, role="reader", called=""):
    r = people.arrive(connect,Principal(tenant,HOME+"#"+uid(name),called or name,role),role)
    return dict(r,id=r["id"] and str(r["id"]))


def rows(sql, *a):
    with connect() as db: return db.execute(sql,a).fetchall()


sky, river = person("Sky Miller"), person("River Miller")
# Without an access provider there are no keys, so nothing can be chosen.
assert seen()["provider"] is False; ahead(sky,uid("Sky Miller"),422)
home = patch.object(known_accounts,"home",lambda:HOME); home.start()

# Off at first: connecting the app reads applications only, and never asks for people.
store("install"); store("connect",endpoint=f"http://127.0.0.1:{server.server_port}",cluster="club",secret=token,open=True)
assert not any("users" in p for p in asked) and not seen()["on"]
known_accounts.refresh(connect,tenant,force=True); assert not any("users" in p for p in asked)
for by in ("visitor","writer"):
    store("accounts",409 if by == "cox" else 403,by,on=True); call("GET","/people/known",None,403,by); call("POST","/people/known",{},403,by); ahead(sky,uid("Sky Miller"),403,by)

# Without the permission there is one sentence that says what to do.
now["status"] = 403; assert "Can view User" in store("accounts",on=True)["message"]; now["status"] = 200
# The list is there, but nobody in it ever signed in here: the keys could be of another kind, so none is offered.
call("POST","/people/known",{}); said = seen(); assert said["on"] and not said["fits"] and said["accounts"] == [] and "hashed ID" in said["hint"], said
assert arrives("Cox")["state"] == "linked"
said = seen(); assert said["fits"] and {a["name"]:(a["active"],bool(a["person"])) for a in said["accounts"]} == {"Cox":(True,True),"Old Hand":(False,False),"River Miller":(True,False),"Sky Miller":(True,False)}, said
assert all(set(a) == {"key","name","active","person"} for a in said["accounts"])
# Three things are kept. No address, no group and nothing else of the answer, and groups were not even asked for.
kept = json.dumps(rows("SELECT * FROM known_account WHERE tenant=%s",tenant),default=str); assert "@" not in kept and "secret" not in kept and "Night backup" not in kept and token not in kept
assert all("include_groups=false&include_roles=false" in p for p in asked if "users" in p)
now["rows"] = [dict(ROWERS[0],name="sky@private.example"),*ROWERS[1:]]; call("POST","/people/known",{}); assert "@" not in json.dumps(seen()); now["rows"] = ROWERS; call("POST","/people/known",{})

# Chosen: it is known who it will be, and nothing else changes. Before the first sign-in nobody gets a task or a role by it.
before = len(directory(connect(),tenant)); ahead(sky,uid("Sky Miller"))
with connect() as db:
    assert sky not in signed_in(db,tenant) and HOME+"#"+uid("Sky Miller") not in latest_roles(db,tenant)
assert "already belongs to Sky Miller" in ahead(river,uid("Sky Miller"),409)["detail"]
ahead(str(uuid4()),uid("River Miller"),422); ahead(river,"two words",422); ahead(river,"",422)
# Without a group at the access provider the person stays outside, chosen or not.
assert people.arrive(connect,Principal(tenant,HOME+"#"+uid("Sky Miller"),"Sky Miller",None),None) is None
row = next(a for a in call("GET","/people/accounts") if a["person"] == sky); assert row["chosen"] and row["state"] == "linked"
# The first sign-in: connected at once, under a new name too, without a second record and without a task.
assert arrives("Sky Miller",called="Sky Harbour") == dict(state="linked",id=sky,name="Sky Miller")
with connect() as db: assert sky in signed_in(db,tenant) and len(directory(db,tenant)) == before
assert not any(t["kind"] == "sign-in" for t in call("GET","/tasks")["tasks"])
assert not next(a for a in call("GET","/people/accounts") if a["person"] == sky)["chosen"]
n = len(rows("SELECT id FROM account_link WHERE tenant=%s",tenant)); arrives("Sky Miller"); assert len(rows("SELECT id FROM account_link WHERE tenant=%s",tenant)) == n
# The history says who chose and when the person came.
assert [(r["state"],r["chosen"],r["actor"]) for r in rows("SELECT state,chosen,actor FROM account_link WHERE tenant=%s AND person=%s ORDER BY id",tenant,sky)] == [("linked",True,"cox"),("linked",False,HOME+"#"+uid("Sky Miller"))]

# Taken back before the first sign-in: as if it never was. Then the name decides whether somebody is asked, as before.
ahead(river,uid("River Miller")); row = next(a for a in call("GET","/people/accounts") if a["person"] == river)
call("POST","/people/accounts",dict(account=row["account"],revision=row["id"],action="unlink")); assert not any(a["account"] == row["account"] for a in call("GET","/people/accounts"))
assert arrives("River Miller")["state"] == "waiting" and any(t["kind"] == "sign-in" for t in call("GET","/tasks")["tasks"])
# Somebody who waits can be connected by the key as well.
ahead(river,uid("River Miller")); assert arrives("River Miller") == dict(state="linked",id=river,name="River Miller")
# An account of an assistant is never a person.
with patch("core.callers.accounts",lambda *_:{HOME+"#robot":dict(agent="x")}): ahead(river,"robot",422)

# Switched off there: it is marked, and nothing is removed. A failure keeps the list before it.
now["rows"] = [dict(ROWERS[0],is_active=False),*ROWERS[1:]]; call("POST","/people/known",{})
assert next(a for a in seen()["accounts"] if a["person"] == sky)["active"] is False and arrives("Sky Miller")["id"] == sky
# An administrator learns about it, once and with what is left to do. Nobody else sees it, and it never changes anything.
def left(by="cox"): return {t["title"]:t["ask"] for t in call("GET","/tasks",by=by)["tasks"] if t["key"].startswith("away:") and t["stays"]}
assert list(left()) == ["Sky Miller"] and "switched off" in left()["Sky Miller"] and "If this person has left" in left()["Sky Miller"], left()
assert not left("writer") and not left("visitor")
call("POST","/knowledge/articles",dict(revision=0,status="published",title="How to rig a boat",markdown="Oars last.",steward=sky,cadence=90,links=[]))
assert "One thing here still has" in left()["Sky Miller"], left()
assert next(e for e in directory(connect(),tenant).values() if str(e["id"]) == sky)["active"]
# A new name there changes nothing. Deleted there is told apart, and an account that was only chosen is never called missing.
now["rows"] = [dict(ROWERS[0],name="Sky Harbour"),*ROWERS[1:]]; call("POST","/people/known",{}); assert not left() and arrives("Sky Miller")["id"] == sky
elm = person("Elm"); ahead(elm,"a-mistyped-key"); now["rows"] = ROWERS[1:]; call("POST","/people/known",{})
assert list(left()) == ["Sky Miller"] and "is not there any more" in left()["Sky Miller"], left()
# While the list cannot be read, nobody is reported by an old one.
now["status"] = 500; call("POST","/people/known",{}); assert not left(); now["status"] = 200
# Two people with one name stay two, until somebody decides.
now["rows"] = [*ROWERS,dict(one("Sky Miller"),uid=uid("Another Sky"))]; call("POST","/people/known",{})
twins = [a for a in seen()["accounts"] if a["name"] == "Sky Miller"]; assert len(twins) == 2 and [a["person"] for a in twins].count(None) == 1, twins
now["rows"] = [dict(ROWERS[0],is_active=False),*ROWERS[1:]]; call("POST","/people/known",{}); assert left()
# Inactive here as well: done.
me = next(e for e in directory(connect(),tenant).values() if str(e["id"]) == sky); call("POST","/directory",dict(id=sky,revision=me["revision"],kind="user",name=me["name"],active=False)); assert not left()
me = next(e for e in directory(connect(),tenant).values() if str(e["id"]) == sky); call("POST","/directory",dict(id=sky,revision=me["revision"],kind="user",name=me["name"],active=True))
now["status"] = 500; call("POST","/people/known",{}); said = seen(); assert said["problem"] and len(said["accounts"]) == 4 and token not in said["problem"]; now["status"] = 200
assert len(rows("SELECT 1 FROM known_account WHERE tenant=%s",tenant)) == 1, "only the last answer is kept"
# After a move the sign-in has a new address at the same provider. Whoever the provider lists is recognised by the key, under any name.
call("POST","/people/known",{}); n = len(directory(connect(),tenant)); MOVED = "https://login.example.org/application/o/boathouse/"
def comes(name, at=MOVED, called=""):
    with patch.object(known_accounts,"home",lambda:at):
        r = people.arrive(connect,Principal(tenant,at+"#"+uid(name),called or name,"reader"),"reader")
    return r["state"], r["id"] and str(r["id"])
with patch.object(known_accounts,"home",lambda:MOVED):
    said = seen(); assert said["fits"] and {a["person"] for a in said["accounts"]} >= {sky,river}, "nobody has to choose them again"
assert comes("River Miller",called="Captain") == ("linked",river) and len(directory(connect(),tenant)) == n
# The same key at another provider can be somebody else, and one that is switched off or not listed is no proof. Then a person decides, as before.
for name,at in (("River Miller","https://other.example.org/application/o/club/"),("River Miller","http://login.example.org/application/o/club/"),("Sky Miller",MOVED)):
    assert comes(name,at)[0] == "waiting", (name,at)
now["status"] = 500; call("POST","/people/known",{}); assert comes("Cox",MOVED)[0] == "waiting"; now["status"] = 200; call("POST","/people/known",{})
# One key that led to two people before leads to nobody.
NEXT = MOVED.replace("boathouse","pier")
with connect() as db: people.write(db,tenant,MOVED+"#"+uid("Cox"),"Cox","linked",river,"cox")
assert comes("Cox",NEXT)[0] == "waiting"
# Off again: the list is gone, and everybody stays connected.
store("accounts",on=False); assert rows("SELECT 1 FROM known_account WHERE tenant=%s",tenant) == [] and not seen()["on"] and arrives("Sky Miller")["id"] == sky
home.stop(); server.shutdown(); print("PASS known accounts")
