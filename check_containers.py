"""An invented club runs nine containers on three machines. Its log server knows their names. That gives a few suggestions,
each between a service and its machine, and nothing is saved before a person says yes."""
from datetime import datetime, timedelta, timezone
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
folder = tempfile.TemporaryDirectory()
os.environ.update(LOKI_PRIVATE_DIR=folder.name,AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("reader","reader"))}))
import containers
import dots
import starter
from api import app, connect

# How names belong together, without a database.
G = containers.grouped
assert G(["album_server","album_postgres","album_redis"]) == {"album":["album_postgres","album_redis","album_server"]}
assert G(["club-app-1"]) == {"club":["club-app-1"]} and G(["mini-map","radio"]) == {"mini-map":["mini-map"],"radio":["radio"]} and G(["star-web"]) == {"star":["star-web"]}
assert G(["mini-map","mini-chess"]) == {"mini":["mini-chess","mini-map"]} and G(["mini-map","mini-chess"],{"mini"}) == {"mini-map":["mini-map"],"mini-chess":["mini-chess"]}
assert G(["---"]) == {"---":["---"]} and containers.spelled("radio") == "Radio" and containers.spelled("mini-map") == "mini-map" and containers.spelled("homeassistant") == "Home Assistant"

client, real, seen, down = TestClient(app), httpx.Client, [], set()
NOW = datetime.now(timezone.utc)
# (machine, container) to the days ago on which it wrote something.
WROTE = {("north","immich_server"):range(9),("north","immich_postgres"):range(9),("north","immich_redis"):range(9),("north","jellyfin"):range(9),
         ("south","mini-map"):range(9),("south","mini-chess"):[3],("hut","forgejo-app-1"):range(9),("hut","forgejo-db-1"):range(9),("nowhere","radio"):range(9)}


def handle(q):
    seen.append((q.method,q.url.path,dict(q.url.params)))
    if down:
        raise httpx.ConnectError("secret address")
    if q.url.path.endswith("/values"):
        return httpx.Response(200,json=dict(status="success",data=["north","south"]))
    assert q.url.path.endswith("/series"), q.url.path
    start, end = (datetime.fromtimestamp(int(q.url.params[k])/10**9,timezone.utc) for k in ("start","end"))
    rows = [dict(host=h,container=c,job="docker") for (h,c),days in WROTE.items() if any(start < NOW-timedelta(days=d,minutes=5) <= end for d in days)]
    return httpx.Response(200,json=dict(status="success",data=rows+[dict(host="north",container="bad\nname")]))


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def edges():
    inv = call("GET","/inventory")
    names = {k:i["name"] for k,i in inv["item"].items()}
    return {(names[e["subject"]],e["name"],names[e["target"]]) for e in inv["relation"].values() if e["active"]}


store = lambda:next(a for a in call("GET","/apps")["apps"] if a["id"] == "loki")
show = lambda:call("GET","/inventory/applications")
found = lambda:{(a["software"],a["machine_name"]):a for a in show()["applications"]}
series = lambda:[p for _,u,p in seen if u.endswith("/series")]
tick = lambda on,code=200,by="guide":call("POST","/apps/loki/containers",dict(on=on,revision=store()["revision"]),code,by)
one = lambda a,**v:dict(machine=a["machine"],software=a["software"],services=[s["item"] for s in a["services"] if s["chosen"]]) | v

with patch("httpx.Client",side_effect=lambda **k:real(transport=httpx.MockTransport(handle),**{x:v for x,v in k.items() if x != "verify"})), patch.object(dots,"later",lambda *a:None), patch.object(containers,"DAYS",1):
    north, south, hut = (save(name=n,category="Host") for n in ("north","south","hut"))
    photos, films, chess = (save(name=n,category="Business service") for n in ("Photos","Films and music","Chess evening"))
    code = save(name="Source code",category="Technical service")
    for s,t in ((photos,north),(films,north),(chess,south),(code,hut)): save("relation",subject=s,target=t,name="depends on")
    call("POST","/apps/loki/install",dict(revision=0)); tick(True,409)
    call("POST","/apps/loki/connect",dict(endpoint="http://10.0.0.60:3100",revision=store()["revision"]))
    # Off at first: nothing is asked and nothing appears.
    seen.clear(); assert containers.tick(connect) == 0 and not seen and show()["applications"] == [] and show()["containers"] == "off"
    tick(True,403,"reader"); assert not seen
    said = tick(True)["message"]; assert said.startswith("Found 9 containers on 4 machines."), said
    # Only names are asked for, a week back at first, and once a day after that.
    assert len(series()) == 7 == len(seen) and {p["match[]"] for p in series()} == {'{container=~".+",host=~".+"}'} and all(m == "GET" for m,*_ in seen)
    seen.clear(); assert containers.tick(connect) == 0 and not seen
    got = found(); assert set(got) == {("Immich","north"),("Jellyfin","north"),("mini","south"),("Forgejo","hut")} or set(got) == {("Immich","north"),("Jellyfin","north"),("Mini","south"),("Forgejo","hut")}, set(got)
    assert show()["unknown"] == ["nowhere"] and show()["containers"] == ""
    album, screen, mini, git = got["Immich","north"], got["Jellyfin","north"], got["Mini","south"], got["Forgejo","hut"]
    assert album["containers"] == ["immich_postgres","immich_redis","immich_server"] and not album["quiet"] and album["source"] == "Loki logs" and album["installed_by"] is None
    # The service a product is known for is ticked. An unknown one on a machine is no reason to guess.
    ticked = lambda a:[s["name"] for s in a["services"] if s["chosen"]]
    assert (ticked(album),ticked(screen),ticked(git)) == (["Photos"],["Films and music"],["Source code"]) and album["clear"] and album["purpose"] == "Provides Photos"
    [job] = [t for t in call("GET","/tasks")["tasks"] if t.get("page") == "Applications"]; assert "Immich on north" in job["title"]
    assert call("GET","/inventory/applications",by="reader")["applications"] == []

    # A group that is wrong is taken apart, and can be put together again.
    split = lambda word,apart,code=200,by="guide",at=south:call("POST","/inventory/applications/split",dict(machine=at,word=word,apart=apart),code,by)
    split("mini",True,403,"reader"); split("other",True,409); split("mini",True); split("mini",True,409)
    got = found(); assert {k for k in got if k[1] == "south"} == {("mini-map","south"),("mini-chess","south")}
    assert got["mini-chess","south"]["quiet"] and not got["mini-map","south"]["quiet"] and (NOW-datetime.fromisoformat(got["mini-chess","south"]["heard"])).days in (2,3), "last heard three days ago"
    # Two applications on one machine: a single service says nothing about which one it uses.
    assert not ticked(got["mini-chess","south"]) and not got["mini-chess","south"]["clear"]
    split("mini",False); assert ("Mini","south") in found(); split("mini",True)

    # One yes for the list. All of it or nothing, and only what was shown.
    several = lambda rows,code=200,by="guide":call("POST","/inventory/applications/several",dict(applications=rows),code,by)
    before = len(call("GET","/inventory")["item"])
    several([one(album)],403,"reader"); several([one(album),one(screen,services=[photos])],409); several([one(album),one(album)],422); several([one(got["mini-map","south"])],409); several([one(album),one(screen,articles=["x"])],409)
    assert len(call("GET","/inventory")["item"]) == before and ("Photos","depends-on","north") in edges()
    all_ = several([one(album),one(screen),one(git)]); assert all_["saved"] == len(set(all_["answers"])) == 3
    now = edges(); assert {("Photos","depends-on","Immich"),("Immich","runs-on","north"),("Films and music","depends-on","Jellyfin"),("Jellyfin","runs-on","north"),("Source code","depends-on","Forgejo"),("Forgejo","runs-on","hut")} <= now
    assert not {(s,t) for s,n,t in now if n == "depends-on"} & {("Photos","north"),("Films and music","north"),("Source code","hut")}, "the way leads through the application"
    ids = {i["name"]:k for k,i in call("GET","/inventory")["item"].items()}
    hit = lambda name:{x["name"] for x in call("GET","/inventory/impact/"+ids[name])["affected"]}
    assert hit("Jellyfin") == {"Films and music"} and {"Photos","Films and music","Immich","Jellyfin"} <= hit("north"), (hit("Jellyfin"),hit("north"))
    assert {k[1] for k in found()} == {"south"}, "decided ones are not asked again"
    # One with a question goes through its own form. The other application on the machine is still offered the same service.
    a = found()["mini-chess","south"]; call("POST","/inventory/applications",dict(machine=south,software="mini-chess",name="Chess board",purpose="Plays chess",services=[chess]))
    assert ("Chess evening","depends-on","Chess board") in edges() and [s["name"] for s in found()["mini-map","south"]["services"]] == ["Chess evening"] and not ticked(found()["mini-map","south"])

    # No duplicates. The same application under another name is pointed out, an equal name is refused, and another list knows the CI too.
    assert found()["mini-map","south"]["beside"] == ["Chess board"]
    call("POST","/inventory/applications",dict(machine=south,software="mini-map",name="immich",purpose="x"),409)
    call("POST","/inventory/applications",dict(machine=north,software="Immich",name="Immich two",purpose="x"),409)
    old = save(name="Board of radio",category="Application instance"); save("relation",subject=old,target=south,name="runs on")
    r = found()["mini-map","south"]; assert [k["name"] for k in r["known"]] == ["Board of radio"] and not r["clear"], "a program without a known software may be this one"

    # What the automation says stands beside it, and an answer behind a proxy is the same application, not a second one.
    with connect() as db:
        reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,Jsonb({"Automation":1}))).fetchone()["id"]
        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'automation_roles',%s,'Automation','same name','seen',%s)",(tenant,south,Jsonb("base, mini-map"),reading))
    assert found()["mini-map","south"]["installed_by"] == "mini-map"
    WROTE.update({("hut","nextcloud-app-1"):range(9),("hut","grafana"):range(9)})
    import public_names, applications
    from apps import appversions
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "appversions"); call("POST","/apps/appversions/install",dict(revision=key["revision"]))
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "appversions"); call("POST","/apps/appversions/enable",dict(revision=key["revision"]))
    with connect() as db:
        db.execute("INSERT INTO app_answer(tenant,name,software,version) VALUES (%s,'files.example.org','Nextcloud','35.0.3')",(tenant,))
        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'domains',%s,'Gate','leads to the IP address','seen',%s)",(tenant,hut,Jsonb("files.example.org"),reading))
    seen.clear(); from apps import loki; assert containers.refresh(connect,tenant,"loki",loki,force=True) == 1 and len(seen) == 1, "later looks ask for one day"
    # One application can stand behind one wide service or behind several small ones.
    some = dict(item={k:dict(name=n) for k,n in (("c","Collaboration"),("f","Shared files"),("d","Club calendar"),("p","Photos"))})
    assert applications.provides(some,"Nextcloud",list(some["item"]),{}) == {"c","f","d"} and applications.provides(some,"Seafile",list(some["item"]),{}) == {"f"}
    r = found()["Nextcloud","hut"]; assert (r["names"],r["versions"],r["containers"]) == (["files.example.org"],["35.0.3"],["nextcloud-app-1"]) and ("Grafana","hut") in found()

    # No answer keeps what was known, says so on the page, and is tried again later.
    down.add(1); containers.refresh(connect,tenant,"loki",loki,force=True); assert show()["containers"] == "failed" and ("Grafana","hut") in found(); down.clear()
    assert "secret address" not in json.dumps(show())
    # The usual service of a program is proposed, and what is here already comes first.
    WROTE.update({("south","onlyoffice"):range(9),("hut","collabora"):range(9),("north","starbook"):range(9),("south","hut-helper"):range(9),("hut","node64"):range(9)}); containers.refresh(connect,tenant,"loki",loki,force=True)
    shed = save(name="File shed",category="Business service"); count = lambda:len(call("GET","/inventory")["item"]); had = count(); by = lambda:{r["software"].casefold():r for r in show()["applications"]}
    usual = by()["onlyoffice"]["typical"]
    assert usual == dict(key="collaboration",name="Collaboration",purpose=starter.SET["collaboration"]["purpose"],kind="Business service",item="",here="",near=[dict(item=shed,name="File shed")]), usual
    # One program can do the work of two services. The main one is proposed, or the one that is here.
    assert [by()["node64"]["typical"][k] for k in ("key","item","near")] == ["web-access","",[]]
    names_ = save(name="Name service",category="Technical service"); assert by()["node64"]["typical"]["item"] == names_; had = count()
    # Whoever calls it something else types the name once. The next program of the same kind is offered that one.
    new = dict(name="Club cloud",purpose=usual["purpose"],kind=usual["kind"],typical="collaboration")
    office = dict(machine=south,software=by()["onlyoffice"]["software"],name="Office of the club",purpose="Letters")
    call("POST","/inventory/applications",dict(office,new_service=dict(new,typical="spaceships")),422); assert count() == had
    call("POST","/inventory/applications",dict(office,new_service=new)); assert ("Club cloud","depends-on","Office of the club") in edges()
    usual = by()["collabora"]["typical"]; assert (usual["here"],[n["name"] for n in usual["near"]]) == ("Club cloud",["File shed"]), usual
    assert usual["item"] == next(k for k,i in call("GET","/inventory")["item"].items() if i["name"] == "Club cloud")

    # A program that is not on the list: a person can ask the model. It gets the name of the program and nothing about this place.
    ask, book = lambda r,code=200,by="guide":call("POST","/inventory/applications/typical",dict(machine=r["machine"],software=r["software"]),code,by), by()["starbook"]
    assert book["typical"] is None and not book["private"] and show()["ai"] is None and "No language model" in ask(book,409)["detail"]
    import textmodel
    from apps import openrouter
    sent, script, current = [], [], textmodel.current
    def model(settings, prompt, limit, meter):
        sent.append(prompt); answer = script.pop(0)
        if isinstance(answer,Exception):
            raise answer
        return answer if isinstance(answer,str) else json.dumps(dict(words=[dict(dict(word=book["software"],product=True,name="StarBook"),**answer)]))
    with patch.object(textmodel,"current",lambda db,t,k:dict(enabled=True,revision=3,settings=dict(model="club/owl"))), patch.object(openrouter,"ready",return_value=True), patch.object(openrouter,"generate",side_effect=model):
        had = count(); assert show()["ai"]["model"] == "club/owl" and not sent, "looking asks nobody"
        ask(book,403,"reader"); hidden = by()["hut-helper"]; assert hidden["private"]; assert "not sent" in ask(hidden,422)["detail"] and not sent
        script.append(dict(service="collaboration")); assert ask(book)["typical"]["here"] == "Club cloud"
        assert "- "+book["software"] in sent[0] and not [w for w in ("north","south","hut","Club cloud","File shed","Immich",tenant) if w in sent[0].split("List:")[0]], sent[0]
        script.append(dict(service="",new="Observation diary",purpose="Members write down what they saw")); r = ask(book)["typical"]; assert (r["name"],r["item"],r["near"],r["kind"]) == ("Observation diary","",[],"Business service")
        script.append(dict(service="",new="file shed",purpose="x")); assert ask(book)["typical"]["item"] == shed, "a service with this name is here already"
        script.append(dict(product=False)); assert ask(book)["typical"] is None
        for wrong in ("no idea",httpx.ReadTimeout("secret")):
            script.append(wrong); assert "secret" not in ask(book,502)["detail"]
        assert count() == had, "asking saves nothing"

    # Somebody recorded it elsewhere, such as in a talk with an assistant. Only its machine is missing: one line with a tick, and no second CI.
    WROTE.update({("hut","star-log"):range(9),("hut","twin"):range(9),("north","twin"):range(9)}); containers.refresh(connect,tenant,"loki",loki,force=True)
    log_ = save(name="Star-Log",category="Application instance"); twin = save(name="Twin",category="Application instance"); had = count()
    r = found()["star-log","hut"]; assert (r["joins"],r["clear"],r["name"]) == (log_,True,"Star-Log"), r
    assert found()["Twin","hut"]["joins"] == found()["Twin","north"]["joins"] == "", "found on two machines: a person says which one"
    several([one(r)]); assert count() == had and ("Star-Log","runs-on","hut") in edges() and ("star-log","hut") not in found()
    save("relation",subject=twin,target=north,name="runs on"); assert ("Twin","north") not in found() and not found()["Twin","hut"]["joins"], "the name is enough on its own machine"
    # An assistant suggests such a program. What Rooksaga knows about its machine is on the suggestion, so one yes leaves no task.
    import proposals, together
    WROTE.update({("hut","tide-table"):range(9)}); containers.refresh(connect,tenant,"loki",loki,force=True); assert ("tide-table","hut") in found()
    kind = next(k for k,c in call("GET","/inventory")["class"].items() if c["name"] == "Application instance")
    with connect() as db: me = db.execute("SELECT actor FROM inventory_revision WHERE tenant=%s ORDER BY revision LIMIT 1",(tenant,)).fetchone()["actor"]
    tell = lambda name:proposals.propose_together(connect,tenant,me,"helper","",0,together.NewCI(name=name,class_id=kind,purpose="Shows the tides"),None,[],None,"Asked for","Said in the talk")
    seen_ = lambda made:call("GET","/waiting/"+str(made["proposal"]))
    told = tell("Tide-Table"); assert told["what"] == "New: Tide-Table, with CI and 1 relationship" and ["Relationship","Tide-Table runs on hut"] in seen_(told)["rows"], told
    call("POST","/waiting/"+str(told["proposal"]),dict(outcome="accepted",seen=seen_(told)["seen"])); assert ("Tide-Table","runs-on","hut") in edges() and ("tide-table","hut") not in found()
    WROTE.update({("hut","moon-log"):range(9),("north","moon-log"):range(9)}); containers.refresh(connect,tenant,"loki",loki,force=True)
    assert not any(r[0] == "Relationship" for r in seen_(tell("moon-log"))["rows"]), "two machines: a person says which one"
    # A machine that was renamed reports under both names for a while. It is one machine, and what it says now counts.
    item = call("GET","/inventory")["item"][north]; save(ref=north,name="northern",category=item["category"],fields=item["fields"])
    WROTE.update({("northern","moon-map"):range(9),("north","moon-map"):[4]}); containers.refresh(connect,tenant,"loki",loki,force=True)
    assert "north" not in show()["unknown"] and not found()["moon-map","northern"]["quiet"], (show()["unknown"],set(found()))
    item = call("GET","/inventory")["item"][north]; save(ref=north,name="north",category=item["category"],fields=item["fields"])

    # Two installations of one product have names of their own, and a helper with another image stands beside one of them.
    with connect() as db:
        db.execute("INSERT INTO container_reading(tenant,source,heard,heard_at,problem) VALUES (%s,'loki',%s,now(),'')",(tenant,containers.Jsonb({"hut":{"booth-01":["screen","3.2"],"booth-02":["screen","v3.3"],"booth-01-tunnel":["tunnel","9.9"],"lantern":["lantern","1.0"]}})))
    assert found()["Screen","hut"]["containers"] == ["booth-01","booth-01-tunnel","booth-02"], set(found())
    booth = save(name="booth-01",category="Application instance",fields={"domains":"booth-01.example.org"}); save("relation",subject=booth,target=hut,name="runs on"); assert ("Screen","hut") in found(), "the other one has no CI yet"
    second = save(name="booth-02",category="Application instance",fields={"also_called":"Quiet corner"}); save("relation",subject=second,target=hut,name="runs on"); assert ("Screen","hut") not in found()
    # One that is alone keeps what it says itself and the name under which it answers, even if its CI is called like its container.
    lantern = save(name="Lantern",category="Application instance"); save("relation",subject=lantern,target=hut,name="runs on")
    import applications
    with connect() as db:
        db.execute("INSERT INTO app_answer(tenant,name,software,version) VALUES (%s,'lamp.example.org','Lantern','1.0.2')",(tenant,))
        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'domains',%s,'Gate','leads to the IP address','seen',%s)",(tenant,hut,containers.Jsonb("lamp.example.org"),db.execute("SELECT max(id) AS id FROM fact_reading WHERE tenant=%s",(tenant,)).fetchone()["id"]))
    with connect() as db:
        alone = {k:v for r in applications.feed(db,tenant)["app"].discover(None)[0] if r["item"] == lantern for k,v in r["fields"].items()}; assert alone == dict(software="Lantern",version="1.0.2",web_addresses="lamp.example.org"), alone
        told = {r["item"]:(r["fields"],r["how"]) for r in applications.feed(db,tenant)["app"].discover(None)[0] if r["item"] in (booth,second)}
        assert {k:v[0] for k,v in told.items()} == {booth:dict(software="Screen",version="3.2"),second:dict(software="Screen",version="3.3")}, told
        reading = db.execute("SELECT max(id) AS id FROM fact_reading WHERE tenant=%s",(tenant,)).fetchone()["id"]
        for k in (booth,second):
            db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'software',%s,'Applications',%s,'seen',%s)",(tenant,k,containers.Jsonb("Screen"),told[k][1],reading))
        assert db.execute("SELECT body FROM inventory_revision WHERE tenant=%s AND ref=%s ORDER BY revision DESC LIMIT 1",(tenant,booth)).fetchone()["body"]["fields"] == {"domains":"booth-01.example.org"}, "nothing stored is rewritten"
    # The product stands beside the own name, the domains of an application are its address, and another name is found.
    inv = call("GET","/inventory",by="reader"); assert inv["products"][booth] == inv["products"][second] == "Screen" and inv["item"][booth]["fields"] == {"web_addresses":"booth-01.example.org"}, inv["products"]
    box = {r["item"]:r for l in call("GET","/inventory/landscape")["layers"] for r in l["rows"]}; assert (box[booth]["product"],box[booth]["opens"],box[second]["called"],box[hut]["product"]) == ("Screen",["booth-01.example.org"],"Quiet corner","")
    hits = lambda text:{r["id"] for r in call("GET","/find?text="+text)["items"]["rows"]}; assert hits("quiet") == {second} and {booth,second} <= hits("screen")

    # What was only tried out is no question, and neither is what is gone. Both are named on the page, and no task speaks of them.
    WROTE.update({("hut","one-evening"):[0],("hut","old-lamp"):range(9),("hut","new-chart"):range(9)}); containers.refresh(connect,tenant,"loki",loki,force=True)
    with connect() as db:
        for back in (1,2):
            db.execute("INSERT INTO container_reading(tenant,source,heard,heard_at,problem) VALUES (%s,'loki',%s,now()-%s,'')",(tenant,containers.Jsonb({"hut":{"new-chart":["",""]}}),timedelta(days=back)))
        for back in (9,10,11):
            db.execute("INSERT INTO container_reading(tenant,source,heard,heard_at,problem) VALUES (%s,'loki',%s,now()-%s,'')",(tenant,containers.Jsonb({"hut":{"ice-box":["",""]},"former":{"one-evening":["",""]}}),timedelta(days=back)))
    with patch.object(containers,"DAYS",3):
        apart = {b["software"].casefold() for b in show()["brief"]}; asked = {k[0].casefold() for k in found()}
        assert {"one-evening","ice-box"} <= apart and "new-chart" in asked and not apart & asked, (apart,asked)
        assert not any("one-evening" in json.dumps(t).casefold() for t in call("GET","/tasks")["tasks"]) and call("GET","/inventory/applications",by="reader")["brief"] == []
        # The machine had another name before. Then its programs are as old as they were.
        item = call("GET","/inventory")["item"][hut]; save(ref=hut,name="former",category=item["category"],fields=item["fields"]); save(ref=hut,name="hut",category=item["category"],fields=item["fields"])
        assert "one-evening" in {k[0].casefold() for k in found()}

    # Not needed is remembered. Without the checkmark nothing is asked, and nothing is suggested. What was saved stays.
    call("POST","/inventory/applications/leave",dict(machine=hut,software="Grafana",left_out=True)); assert ("Grafana","hut") not in found()
    tick(False); seen.clear(); assert containers.tick(connect) == 0 and not seen and {k for k in found()} == {("Nextcloud","hut")} and ("Photos","depends-on","Immich") in edges()
    # The checkmark survives a backup of the settings.
    tick(True); call("POST","/apps/loki/backup",dict(revision=store()["revision"])); tick(False)
    call("POST","/apps/loki/restore",dict(revision=store()["revision"],backup_id=store()["backups"][0]["id"])); assert store()["settings"]["containers"] is True
for file in ("containers.py","applications.py","applications.js"):
    text = open(file).read().casefold(); assert not [w for w in ("loki","immich","jellyfin","docker") if w in text.replace("'loki'","")], file+" names a product"
print("PASS containers become a few applications between their services and machines, after one yes")
