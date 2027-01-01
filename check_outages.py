"""The monitoring of an invented club wrote down when machines were silent. Only what should have run counts, and each outage once."""
import json
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="administrator")}))
import agent_read
from core import extensions, live
from api import app, connect
from apps import node64
from features import outages

client = TestClient(app)
day = datetime.now(timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0)-timedelta(days=2)
at = lambda h,m=0:(day+timedelta(hours=h,minutes=m)).isoformat().replace("+00:00","Z")


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Invented club",revision=call("GET","/inventory")["revision"]))["ref"]


store = save("item",name="Picture store",category="Storage system",fields=dict(operating_times="Daily 07:00-23:00 (UTC)"))
gate = save("item",name="Gate",category="Host"); dome = save("item",name="Dome host",category="Host"); save("relation",subject=dome,name="depends on",target=gate)
game = save("item",name="Game corner",category="Virtual machine",fields=dict(operating_times="On demand")); lamp = save("item",name="Dome lamp",category="Host")
old = save("item",name="Old clock",category="Host"); unseen = save("item",name="Attic box",category="Host")
gallery = save("item",name="Gallery",category="Service"); save("relation",subject=gallery,name="depends on",target=dome)
call("GET","/auth/me"); guide = next(k for k,e in call("GET","/knowledge/articles")["directory"].items() if e["name"] == "guide")
call("POST","/inventory",dict(kind="item",action="life",ref=old,life="dormant",until=(datetime.now(timezone.utc)+timedelta(days=60)).date().isoformat(),party=guide,reason="Moved",revision=call("GET","/inventory")["revision"]))
p = lambda host,number,opened,closed,worst="unreachable":dict(id=number,host_id=host,host="x",opened=opened,closed=closed,state="ok",worst=worst)
HOSTS = [dict(id=str(n),name=name,state="ok",address=None) for n,name in enumerate(("Picture store","Gate","Dome host","Game corner","Dome lamp","Old clock"),1)]
OVER = [p("1","a",at(-1),at(9)),                  # Rest from 23:00 to 07:00, back two hours late.
        p("1","b",at(23),at(31)),                 # Only its rest.
        p("1","c",at(-25),at(-17,3)),             # Its hours began and it was still starting.
        p("1","d",at(22),at(33)),                 # One hour before the rest and two after it.
        p("2","e",at(10),at(12)),p("3","f",at(10,30),at(11,45)),
        p("3","g",at(13),at(13,4)),               # A restart.
        p("3","h",at(14),at(16),"crit"),          # A full disk.
        p("4","i",at(1),at(9)),p("6","j",at(1),at(9)),
        p("5","k",at(1),at(5)),p("9","l",at(1),at(5)),p("5","m",None,at(5))]
asked, broken = [], []


def session(http, token):
    def ask(method, params, number=None):
        asked.append(params["name"])
        if broken:
            raise ValueError("secret answer")
        return dict(structuredContent=dict(hosts=HOSTS) if params["name"] == "monitor64_overview" else dict(problems=OVER))
    return ask


def look(times=1):
    for _ in range(times):
        outages.look(connect,tenant)


rows = lambda ref,by="guide":[(r["name"],r["seconds"]//60) for r in call("GET","/outages/"+ref,by=by)["rows"]]
with patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p == "node64")), patch.object(node64,"ready",lambda:True), \
     patch.object(node64,"origin",lambda:"http://dome.invalid"), patch.object(node64.vault,"text",lambda path:"t"), patch.object(node64,"session",session):
    # Before the first look nobody claims that there was nothing.
    d = call("GET","/outages/"+store); assert not d["watched"] and not d["rows"] and d["since"] is None
    # A planned outage of the lamp takes a part of its silence away.
    with connect() as db:
        db.execute("INSERT INTO outage_window(tenant,record,revision,starts,ends,why,items,actor) VALUES (%s,%s,1,%s,%s,'New bulb',%s,'guide')",(tenant,uuid4(),at(1),at(4),[lamp]))
    broken.append(1); look(); assert not call("GET","/outages/"+store)["watched"]; broken.clear()
    # What the tool could not say then is there after the next look, once, however often it is asked.
    look(5)
    assert rows(store) == [("Picture store",180),("Picture store",120)], rows(store)
    late = call("GET","/outages/"+store)["rows"]; assert late[1]["starts"].startswith(at(7)[:16]) and late[1]["ends"].startswith(at(9)[:16]) and late[0]["tool"]
    assert rows(gate) == [("Gate",120)] and rows(dome) == [("Dome host",75)] and rows(lamp) == [("Dome lamp",60)], rows(lamp)
    assert [a["name"] for a in call("GET","/outages/"+dome)["rows"][0]["along"]] == ["Gate"] and call("GET","/outages/"+gate)["rows"][0]["along"] == []
    for quiet in (game,old):
        d = call("GET","/outages/"+quiet); assert d["watched"] and d["rows"] == [] and d["since"]
    d = call("GET","/outages/"+unseen); assert not d["watched"] and not d["rows"]
    # Nobody watches a service. It tells of the machines it needs, by name.
    d = call("GET","/outages/"+gallery); assert not d["own"] and d["watched"] and sorted(r["name"] for r in d["rows"]) == ["Dome host","Gate"]
    # Whoever may open the CI sees the same. Another organization sees nothing of it, and nobody can write one.
    assert rows(store,"visitor") == rows(store); call("GET","/outages/"+store,code=404,by="far"); call("POST","/outages/"+store,{},405)
    with connect() as db:
        said = agent_read.item(db,tenant,store)["earlier_outages"]; none = agent_read.item(db,tenant,unseen)["earlier_outages"]
        assert said["count"] == 2 and said["hours_in_all"] == 5 and [n["minutes"] for n in said["newest"]] == [180,120] and "count" not in none
        # One row for what is watched, not one for each look.
        assert db.execute("SELECT count(*) AS n FROM outage_watch WHERE tenant=%s",(tenant,)).fetchone()["n"] == 1
        assert not [t for t in call("GET","/tasks")["tasks"] if "outage" in t["kind"]]
    # A feature that fails is left out. The rest is shown, the log repeats nothing, and the connection works afterwards.
    def broke(db,*args):
        db.execute("SELECT 1 FROM nothing_of_this_name") if args[1:] else None
        raise ValueError("secret answer")
    with patch.object(outages,"for_assistant",broke), patch.object(outages,"counts",broke), patch.object(extensions.log,"warning") as warned:
        with connect() as db:
            shown = agent_read.item(db,tenant,store)
            assert shown["name"] == "Picture store" and "copies" in shown and "earlier_outages" not in shown
            assert db.execute("SELECT 1 AS n").fetchone()["n"] == 1
        boxes = [r for layer in call("GET","/inventory/landscape")["layers"] for r in layer["rows"]]
        assert boxes and not [r for r in boxes if "outages" in r]
    said = [c.args[0] % c.args[1:] for c in warned.call_args_list]
    assert said == ["Feature outages failed at assistant: UndefinedTable","Feature outages failed at map: ValueError"], said
    # A failure later leaves everything as it is.
    broken.append(1); look(); assert len(rows(store)) == 2
# Of two name servers one is enough. The page of the service still tells of both, also of the one that nobody missed.
names = save("item",name="Club names",category="Business service"); pair = [save("item",name=n,category="Virtual machine") for n in ("First name server","Second name server")]
for one in pair:
    save("relation",subject=names,name="depends on",target=one)
call("POST","/inventory/redundancy",dict(subject=names,members=pair,enough=1))
with connect() as db, db.cursor() as c:
    c.executemany("INSERT INTO outage(tenant,item,provider,connection,number,starts,ends,seconds) VALUES (%s,%s,'uptimekuma','watch','1',now()-interval '60 minutes',now()-interval '40 minutes',1200)",[(tenant,one) for one in pair])
assert {r["name"] for r in call("GET","/outages/"+names)["rows"]} == {"First name server","Second name server"}

# Rows go after the time that the administrator chose, and never before.
with connect() as db:
    db.execute("""INSERT INTO outage(tenant,provider,connection,number,item,starts,ends,seconds) VALUES (%s,'node64','','z',%s,now()-interval '40 days',now()-interval '39 days',600)""",(tenant,store))
assert len(rows(store)) == 3
from features import keeping
with connect() as db:
    assert "outage" not in keeping.would_go(db,tenant,90,None) and keeping.would_go(db,tenant,30,None)["outage"]["count"] == 1
call("POST","/settings/history",dict(logs=30,versions=None,revision=call("GET","/settings/history")["revision"]))
with connect() as db:
    db.execute("SELECT forget_history()")
assert len(rows(store)) == 2
print("PASS outages")
