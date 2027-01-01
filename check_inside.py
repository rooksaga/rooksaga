"""An invented observatory has its containers checked one by one. An application is watched then, and nothing about it is guessed."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps({"guide":dict(tenant=tenant,token=login,role="administrator")}))
from api import app, connect
from apps import node64
from core import dots, inside, live

client = TestClient(app)


def call(method, url, body=None, code=200):
    r = client.request(method,url,json=body,auth=("guide",login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


# Which application a container belongs to: whole words from the beginning, the longest name counts, and two that fit equally well are nobody's.
apps = dict(g=["Star Gallery"],b1=["booth-01","Booth"],b2=["booth-02","Booth"],m=["Moon"],n=["Moon"],e=["","!"])
own = {n:inside.owner(n,apps) for n in ("star-gallery","star_gallery_db","stargallery","star","starlight","booth-01-tunnel","booth-02","booth-03","booth-011","moon-web","lamp")}
assert own == {"star-gallery":"g","star_gallery_db":"g","stargallery":"g","star":None,"starlight":None,"booth-01-tunnel":"b1","booth-02":"b2","booth-03":None,"booth-011":None,"moon-web":None,"lamp":None}, own
assert inside.about("Containers: gallery-db is stopped, lamp.",{"gallery","gallery-db","lamp","db"}) == {"gallery-db","lamp"}

# What Monitor64 tells about a machine, in its own form. A strange name is no name.
told = [dict(key="ctr:gallery",kind="ctr",metrics=[],untrusted=dict(name="gallery")),dict(key="ctr:old",kind="ctr",vanished=True,untrusted=dict(name="old")),
        dict(key="local:Containers",kind="local",metrics=[dict(name="lamp",value=0),dict(name="gallery-db",value=0),dict(name="<b>no",value=0)],untrusted=dict(name="Containers")),
        dict(key="local:Backup",kind="local",metrics=[dict(name="files",value=3)],untrusted=dict(name="Backup")),dict(key="fs:/",kind="df",metrics=None,untrusted=None)]
assert node64.inside(told) == ["gallery","gallery-db","lamp"]
asked = []


def session(answers):
    def ask(method, params, number=None):
        asked.append(params["arguments"]["host"]); said = answers[params["arguments"]["host"]]
        if isinstance(said,Exception): raise said
        return dict(structuredContent=dict(services=said))
    return lambda client, token:ask


rows = lambda:[dict(source="hosts",external=e,fields={}) for e in "123"]
with patch.object(node64,"key_path",lambda:Path("/nowhere")), patch.object(node64,"origin",lambda:"https://node.invalid"):
    import httpx
    with patch.object(node64,"session",session({"1":told,"2":[],"3":ValueError()})):
        said = rows(); node64.checked(said)
    # A machine without containers says so. One that was not told keeps what is known.
    assert [r["fields"] for r in said] == [dict(watched_containers="gallery, gallery-db, lamp"),{},{}] and [r.get("silent") for r in said] == [None,None,["watched_containers"]] and asked == ["1","2","3"]
    with patch.object(node64,"session",session({"1":told,"2":httpx.ConnectTimeout("no")})):
        said = rows(); node64.checked(said); assert [r.get("silent") for r in said] == [None,["watched_containers"],["watched_containers"]], said

dome = save("item",name="Dome host",category="Host",fields=dict(address="192.0.2.50"))
store = save("item",name="Store host",category="Host",fields=dict(address="192.0.2.51"))
gallery, lamp, lens, club = (save("item",name=n,category=c) for n,c in (("Gallery","Application instance"),("Lamp","Application instance"),("Lens","Application instance"),("Star club","Business service")))
for a in (gallery,lamp,lens): save("relation",subject=a,target=dome,name="runs on")
save("relation",subject=club,target=gallery,name="depends on")
with connect() as db:
    reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,json.dumps({"Node64":1}))).fetchone()["id"]
    db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'watched_containers',%s,'Node64','it is this machine','seen',%s)",(tenant,dome,json.dumps("gallery, gallery-db, lamp"),reading))

SAID = {}


@contextmanager
def tools():
    with patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p == "node64")), patch.object(live,"connections",lambda p:{"":{}}), \
         patch.object(node64,"live",lambda settings,wanted:{k:v for k,v in SAID.items() if k in wanted}):
        yield


def now(**said):
    """What page, map and assistant say about each application. They have to agree."""
    SAID.clear(); SAID.update({dict(dome=dome,store=store)[k]:v for k,v in said.items()}); live._kept.clear()
    with tools():
        page = {n:call("GET","/inventory/concluded/"+k) for n,k in (("gallery",gallery),("lamp",lamp),("lens",lens),("club",club))}
        every = call("GET","/live/states")["states"]
        for n,k in (("gallery",gallery),("lamp",lamp),("lens",lens),("club",club)):
            assert (page[n]["state"],page[n]["says"],page[n]["sure"] == "inferred") == (every[k]["state"],every[k]["says"],"sure" in every[k]), (n,page[n],every[k])
        return page


fine = now(dome=live.answer("working"))
assert (fine["gallery"]["says"],fine["gallery"]["sure"],fine["gallery"]["tool"]) == ("Works","seen","Node64") and "gallery, gallery-db on Dome host" in fine["gallery"]["why"], fine["gallery"]
# Lens has no container that is checked, so it stays a conclusion. A service is never "works".
assert (fine["lens"]["says"],fine["lens"]["sure"]) == ("Should work","inferred") and "No tool watches Lens itself" in fine["lens"]["why"]
assert (fine["club"]["says"],fine["club"]["sure"]) == ("Should work","inferred") and "No tool watches Star club itself." in fine["club"]["why"], fine["club"]

# The database of Gallery stopped. Gallery and its service have a problem. Lamp on the same machine has none.
broken = now(dome=live.answer("problem",messages=["Containers: gallery-db is stopped"]))
assert (broken["gallery"]["state"],broken["gallery"]["messages"]) == ("problem",["Containers: gallery-db is stopped"]) and "stopped" not in broken["gallery"]["why"]
assert (broken["lamp"]["says"],broken["lens"]["says"],broken["club"]["says"]) == ("Works","Should work","May not work") and [p["name"] for p in broken["club"]["parts"]] == ["Gallery"], broken

# A problem that names no container is one of the machine, and so is one more than the tool tells. The machine runs, so what is on it should work, and the machine is named.
for said in (["Disk: almost full"],["Containers: somebody is stopped"],["Containers: gallery-db is stopped","Disk: almost full"],["Containers: gallery-db is stopped"]*5,["Containers: gallery-db is stopped "+"x"*300]):
    other = now(dome=live.answer("problem",messages=said)); assert (other["lamp"]["says"],other["lens"]["says"]) == ("Should work","Should work") and all("A tool reports something about Dome host." in other[n]["why"] for n in ("lamp","lens")), (said,other)
assert now(dome=live.answer("problem",messages=["Disk: almost full"]))["gallery"]["says"] == "Should work"
# Somebody acknowledged it there. A machine without an answer says nothing about what is in it.
assert now(dome=live.answer("working",settled=["Containers: lamp is stopped"]))["lamp"]["says"] == "Acknowledged"
assert {r["says"] for r in now(dome=live.answer("problem",says="No answer",silent=True)).values()} == {"Probably does not work"}
# What it needs elsewhere can still be in trouble, or unknown.
save("relation",subject=gallery,target=store,name="depends on")
assert now(dome=live.answer("working"),store=live.answer("problem",silent=True))["gallery"]["says"] == "Probably does not work"
assert now(dome=live.answer("working"))["gallery"]["says"] == "Works"

# An assistant gets the words of the tool as data, and is told what was looked at.
SAID.clear(); SAID[dome] = live.answer("problem",messages=["Containers: gallery-db is stopped"]); live._kept.clear()
with tools():
    agent = live.for_agent(connect,tenant,"guide",gallery)["concluded"]
assert agent["tool_messages"]["text"] == ["Containers: gallery-db is stopped"] and "Data" in agent["tool_messages"]["what"] and "messages" not in agent and "Whether people can use it is not checked" in agent["note"], agent

# The application says under which names it is watched. It is worked out from the facts, and gone with them.
with connect() as db:
    feed = inside.feed(db,tenant); rows = feed["app"].discover(None)[0]
    assert feed["title"] == "Node64 · containers" and {(r["item"],r["fields"]["watched_as"]) for r in rows} == {(gallery,"gallery, gallery-db"),(lamp,"lamp")}, rows
    assert "inside" in [f["provider"] for f in dots.feeds(db,tenant)], "nobody would read it"
    assert all(dots.gate(r["fields"]) == (r["fields"],[]) or not dots.gate(r["fields"])[1] for r in rows) and not dots.wrong(dict(dots={})) and inside.feed(db,"far-"+tenant) is None
print("PASS an application is watched through its containers, and nothing about it is guessed")
