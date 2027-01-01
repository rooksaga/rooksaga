"""Members of an invented stargazing club sign in. Each account belongs to one person, and a name proves nothing."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
roles = {"chair":"administrator","Sky":"reviewer","sky.moon@club.example":"reader","Rigel":"reader","newcomer":None,"helper":"agent"}
accounts = {name:dict(tenant=tenant,token=token,**(dict(role=r) if r else {})) for name,r in roles.items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts),GRAPH_AGENTS=json.dumps({"camera":"basic:helper"}))
from fastapi.testclient import TestClient
from api import app, connect
from core.people import person_of, similar

client = TestClient(app)


def call(name, method, path, body=None, code=200):
    response = client.request(method,path,auth=(name,token),headers={"X-Rooksaga":"1"},json=body)
    assert response.status_code == code, (name,path,response.status_code,response.text)
    return response.json()


def me(name):
    return call(name,"GET","/auth/me")["person"]


def signins():
    return {a["account"]:a for a in call("chair","GET","/people/accounts")}


def directory():
    return call("chair","GET","/knowledge/articles")["directory"]


def decide(account, action, code=200, by="chair", **k):
    return call(by,"POST","/people/accounts",dict(dict(account=account,revision=signins()[account]["id"],action=action),**k),code)


def who(name):
    with connect() as db:
        entry = person_of(db,SimpleNamespace(tenant=tenant,subject=name))
    return entry and entry["name"]


def rows():
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM account_link WHERE tenant=%s",(tenant,)).fetchone()["n"]


# The first sign-in creates one record, however often and however fast the page is opened.
with ThreadPoolExecutor(4) as pool:
    first = list(pool.map(lambda _: me("chair"),range(4)))
assert all(p == first[0] for p in first) and first[0]["state"] == "linked" and first[0]["name"] == "chair" and rows() == 1
assert me("newcomer") is None and me("helper") is None and rows() == 1

# A similar name exists: nothing is linked and nothing is created.
sky = call("chair","POST","/directory",dict(kind="user",name="Sky"))["id"]
assert me("Sky") == dict(state="waiting",id=None,name=None) and who("Sky") is None
assert me("sky.moon@club.example")["state"] == "waiting"
assert me("Rigel")["state"] == "linked"
assert sorted(e["name"] for e in directory().values() if e["revision"]) == ["Rigel","Sky","chair"]
seen = signins()
assert seen["Sky"]["similar"] == [sky] == seen["sky.moon@club.example"]["similar"] and seen["chair"]["you"]
assert seen["sky.moon@club.example"]["name"] == "sky.moon"
entries = {"a":dict(kind="user",name="Ásta Björk"),"b":dict(kind="user",name="Orion"),"g":dict(kind="group",name="Asta")}
assert similar("asta@club.example",entries) == ["a"] and similar("bjork.asta",entries) == ["a"] and not similar("Vega",entries)
# A shared last name is no question. A part of the whole name is, also with an initial, and so is the same name in one word.
family = {k:dict(kind="user",name=n) for k,n in dict(s="Sky Miller",r="River Miller",t="Tester Blue").items()}
assert similar("Luna Miller",family) == [] and similar("Tester Red",family) == [] and similar("Miller",family) == ["s","r"]
assert similar("Sky",family) == similar("s.miller",family) == similar("skymiller",family) == ["s"] and similar("Sky Luna Miller",family) == ["s"]

# Only an administrator of this organization decides, on what they saw.
for name in ("Sky","Rigel","helper","elsewhere"):
    call(name,"GET","/people/accounts",code=403)
    call(name,"POST","/people/accounts",dict(account="Sky",revision=seen["Sky"]["id"],action="link",person=sky),403)
group = call("chair","POST","/directory",dict(kind="group",name="Dome team",members=[sky]))["id"]
decide("Sky","link",422,person=group)
decide("Sky","link",422,person=str(uuid4()))
decide("Sky","link",422)
decide("Sky","unlink",422)
decide("Sky","new",422)
call("chair","POST","/people/accounts",dict(account="nobody",revision=1,action="new"),409)
decide("Sky","link",person=sky)
call("chair","POST","/people/accounts",dict(account="Sky",revision=seen["Sky"]["id"],action="link",person=sky),409)
assert me("Sky") == dict(state="linked",id=sky,name="Sky") and who("Sky") == "Sky"

# Two people, both called Sky, stay two people.
decide("sky.moon@club.example","new",name="Sky from the harbour")
assert who("sky.moon@club.example") == "Sky from the harbour" and who("Sky") == "Sky"
assert me("Sky")["id"] != me("sky.moon@club.example")["id"]

# Renaming changes no link. An inactive person counts as nobody. A link gives no right.
call("chair","POST","/directory",dict(id=sky,revision=1,kind="user",name="Sky Adler"))
assert me("Sky") == dict(state="linked",id=sky,name="Sky Adler")
call("chair","POST","/directory",dict(id=sky,revision=2,kind="user",name="Sky Adler",active=False))
assert me("Sky")["state"] == "inactive" and who("Sky") is None
call("chair","POST","/directory",dict(id=sky,revision=3,kind="user",name="Sky Adler"))
# A new name shows everywhere, also for what the account did before. A reader sees it too.
assert call("Rigel","GET","/people/names")["chair"] == "chair" and call("chair","GET","/people/names")["Sky"] == "Sky Adler"
decide("Rigel","unlink")
assert me("Rigel")["state"] == "unlinked" and who("Rigel") is None
decide("Rigel","link",person=first[0]["id"])
assert who("Rigel") == "chair" and call("Rigel","GET","/auth/me")["role"] == "reader"
call("Rigel","POST","/directory",dict(kind="user",name="Vega"),403)

# No email address is kept, apart from the account itself.
with connect() as db:
    names = [r["name"] for r in db.execute("SELECT name FROM account_link WHERE tenant=%s",(tenant,))]
    assert not any("@" in n for n in names)
assert not any("@" in e["name"] for e in directory().values())
count = rows()
for name in roles:
    if roles[name]:
        me(name)
assert rows() == count

# Preferences belong to the person, not to the browser. A reader has them too, and they give no right.
def prefer(name, code=200, **k):
    return call(name,"POST","/me/preferences",k,code)


assert "preferences" not in call("Rigel","GET","/auth/me")
assert prefer("Rigel",temperature="F",overview="services") == dict(temperature="F",overview="services")
assert prefer("Rigel",numbers="de-DE",temperature="C") == dict(temperature="C",overview="services",numbers="de-DE")
assert call("Rigel","GET","/auth/me")["preferences"]["numbers"] == "de-DE"
# Two sign-ins of one person share them. Another person is not touched.
assert who("Rigel") == who("chair") and call("chair","GET","/auth/me")["preferences"]["numbers"] == "de-DE"
assert "preferences" not in call("Sky","GET","/auth/me")
assert prefer("Rigel",zone="America/New_York")["zone"] == "America/New_York" and prefer("Rigel",zone="")["zone"] == ""
for bad in (dict(temperature="K"),dict(zone="Moon/Base"),dict(zone="../../etc/passwd"),dict(role="administrator"),dict(start="Settings"),dict(person=str(uuid4()))):
    prefer("Rigel",422,**bad)
prefer("helper",403,temperature="C"); prefer("newcomer",403,temperature="C")
page = call("Rigel","GET","/me")
assert page["person"]["name"] == "chair" and page["provider"] is None and page["sessions"] == [] and page["account"] == "Rigel"
decide("Rigel","unlink")
assert prefer("Rigel",409,temperature="F")["detail"].startswith("Your sign-in is not connected")
assert call("Rigel","GET","/me")["person"] is None and "preferences" not in call("Rigel","GET","/auth/me")
print("PASS every sign-in belongs to one person, and only an administrator decides who")
