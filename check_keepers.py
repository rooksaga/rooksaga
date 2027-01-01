"""In an invented club, Vega keeps the list of people. She can never give herself, or anybody else, more than that."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
ROLES = dict(chair="administrator",second="administrator",Vega="reader",Rigel="reader",Mira="reviewer",Comet="reader",Cabin="guest")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in ROLES.items()}))
from api import app
from core.groups import PURPOSES, READY, RIGHTS

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,body,r.status_code,r.text[:300])
    return r.json()


me = lambda name:call("GET","/auth/me",by=name)
person = {n:me(n)["person"]["id"] for n in ROLES if n != "Comet"}
entries = lambda:call("GET","/knowledge/articles")["directory"]


def save(name, code=200, by="chair", kind="group", ref=None, **v):
    old = entries().get(ref) if ref else None
    return call("POST","/directory",dict(dict(kind=kind,name=name,revision=old["revision"] if old else 0),**(dict(id=ref) if ref else {}),**v),code,by).get("id")


def account(name):
    return next(a for a in call("GET","/people/accounts") if a["account"] == name)


def link(name, action, /, code=200, by="Vega", **v):
    return call("POST","/people/accounts",dict(dict(account=name,revision=account(name)["id"],action=action),**v),code,by)


# Without the group nobody but an administrator changes anything.
save("Star friends",403,"Vega",purposes=["team"]); save("New member",403,"Mira",kind="user"); assert not me("Vega")["people"] and me("chair")["people"]
call("GET","/people/accounts",code=403,by="Vega"); call("GET","/people/access",code=403,by="Vega")
keepers = save("Keepers",purposes=["people"],members=[person["Vega"]]); assert me("Vega")["people"] and me("Vega")["role"] == "reader" and not me("Rigel")["people"]

# What she may do: people, ordinary groups and their members.
novice = save("Novice",by="Vega",kind="user"); friends = save("Star friends",by="Vega",purposes=["team"],members=[novice,person["chair"]])
save("Star club",by="Vega",ref=friends,purposes=["support"],level=1,members=[novice]); save("Novice Two",by="Vega",kind="user",ref=novice); save("Rigel B",by="Vega",kind="user",ref=person["Rigel"],active=False)
save("Rigel",by="Vega",kind="user",ref=person["Rigel"],active=True)
shown = call("GET","/people/access",by="Vega"); assert not RIGHTS & set(shown["purposes"]) and shown["accounts"] == [] and shown["settings"] is None and {person["chair"],person["Vega"]} <= set(shown["locked"])

# Nothing that gives a right: not a new group, not an old one, not by changing the purpose, not with extra fields.
for right in sorted(RIGHTS):
    save("Mine "+right,403,"Vega",purposes=[right],members=[] if right in ("access","audience") else [person["Vega"]])
    save("Star club",403,"Vega",ref=friends,purposes=[right])
save("Star club",403,"Vega",ref=friends,purposes=["team"],role="administrator",external="board"); save("Star club",403,"Vega",ref=friends,role="administrator")
save("Keepers",403,"Vega",ref=keepers,members=[person["Vega"],novice]); save("Keepers",403,"Vega",ref=keepers,purposes=["team"],members=[]); save("Keepers",403,"Rigel",ref=keepers,members=[person["Rigel"]])
ready = next(k for k,g in READY.items() if g["purposes"] == ["lessons"]); call("POST","/directory",dict(id=ready,revision=0,kind="group",name="Lesson friends",members=[person["Vega"]]),403,"Vega")

# Administrators, and people with a right, are not hers to change or to borrow.
for name in ("chair","second","Vega"):
    save("Somebody",403,"Vega",kind="user",ref=person[name]); save(name,403,"Vega",kind="user",ref=person[name],active=False); link(name,"unlink",403)
locked = {a["account"]:a["locked"] for a in call("GET","/people/accounts",by="Vega")}; assert locked["chair"] and locked["Vega"] and not locked["Rigel"] and not account("chair")["locked"]
save("Comet",by="Vega",kind="user"); assert me("Comet")["person"]["state"] == "waiting"
for name in ("chair","second","Vega"):
    link("Comet","link",403,person=person[name])
link("Comet","link",403,by="Rigel",person=novice); link("Comet","link",person=novice); assert me("Comet")["person"]["id"] == novice and not me("Comet")["people"]
link("Comet","unlink"); link("Comet","new",name="Comet the second"); assert me("Comet")["person"]["name"] == "Comet the second"

# The right ends with the group, with the membership and with the person. It is no way into anything else.
for path in ("/inventory/installed","/agents/access"):
    call("GET",path,code=403,by="Vega")
call("POST","/apps/unifi/install",dict(revision=0),403,"Vega"); call("POST","/knowledge/articles",dict(revision=0,status="draft",title="x",markdown="x",steward=novice),403,"Vega")
save("Keepers",ref=keepers,purposes=["people"],members=[person["Vega"],person["Cabin"]]); assert not me("Cabin").get("people"), "a guest stays a guest"
save("Keepers",ref=keepers,purposes=["people"],members=[person["Vega"]],active=False); save("Late",403,"Vega",kind="user")
save("Keepers",ref=keepers,purposes=["people"],members=[person["Vega"]],active=True); save("Late",by="Vega",kind="user")
save("Vega",ref=person["Vega"],kind="user",active=False); save("Later",403,"Vega",kind="user"); assert not me("Vega")["people"]
assert set(PURPOSES) > RIGHTS
print("PASS whoever keeps the list of people cannot give anybody a right")
