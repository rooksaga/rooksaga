"""An invented club runs a picture album and a star map behind its gate. Each tells its version to everybody.
What answers is suggested as a CI with its machine and services, and nothing is saved before a person decides."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("reader","reader"))}))
import agent_read
import applications
import dots
import lessons
import mcp_server
from api import app, connect
from apps import appversions

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def store(action):
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "appversions")
    call("POST","/apps/appversions/"+action,dict(revision=key["revision"]))


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def tell(item, name, state="seen"):
    with connect() as db:
        reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,Jsonb({"Gate":1}))).fetchone()["id"]
        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'domains',%s,'Gate','leads to the IP address',%s,%s)",(tenant,item,Jsonb(name),state,reading))


rules = {"Sky Album":dict(software="Sky Album",path="/version",**{"is":{"product":"Sky Album"}},version=["release"]),"Star Map":dict(software="Star Map",path="/api/v",**{"is":{}},version=["major","minor"])}
PAGES = {("album.example.org","/version"):dict(product="Sky Album",release="2.1.0"),("map.example.org","/api/v"):dict(major=7,minor=2),("odd.example.org","/version"):dict(product="Another album",release="9"),
         ("odd.example.org","/api/v"):dict(major="7",minor=True)}
asked, down = [], set()


def fetch(name, path):
    asked.append((name,path))
    if name in down:
        raise httpx.ConnectError("secret address")
    return PAGES.get((name,path))


box, desk, hut = (save(name=n,category="Host") for n in ("north/box","north/desk","north/hut"))
photos, films, maps = (save(name=n,category="Business service") for n in ("Photos","Films","Star maps"))
for s,t in ((photos,box),(films,box),(maps,desk)): save("relation",subject=s,target=t,name="depends on")
for item,name in ((box,"album.example.org"),(desk,"map.example.org"),(hut,"odd.example.org"),(hut,"gone.example.org")): tell(item,name)
tell(hut,"gone.example.org","gone")
call("GET","/auth/me")
people = {e["name"]:k for k,e in call("GET","/knowledge/articles")["directory"].items()}


def write(title, text, **v):
    return call("POST","/knowledge/articles",dict(title=title,markdown=text,revision=0,status="published",steward=people["guide"],cadence=30,links=[]) | v)["article"]


guide, story, other = write("How Sky Album keeps pictures","Read this first."), write("The club room","The sky album stands on the big table."), write("Sky watching","An album is nice.")
draft = write("Sky Album, new","Later.",status="draft")
show = lambda:call("GET","/inventory/applications")
quick = lambda:{k:v for k,v in show().items() if k != "services"}
jobs = lambda:[t for t in call("GET","/tasks")["tasks"] if t.get("page") == "Applications"]

with patch.object(appversions,"KNOWN",rules), patch.object(appversions,"fetch",fetch), patch.object(dots,"later",lambda c,t:dots.refresh(c,t)), patch.object(dots,"changes",dots.changes):
    # Off at first: nothing is asked, and the page says so.
    applications.tick(connect); assert not asked and quick() == dict(ai=None,on=False,nowhere=[],containers="off",unknown=[],brief=[],applications=[],left_out=[],uses=dict(production="Production",test="Test",development="Development"),manager=True) and not jobs()
    store("install"); store("enable")
    # Reading the tools again would take away the facts of the invented gate, so here only the applications are a source.
    real = dots.feeds
    from types import SimpleNamespace
    gate = lambda:dict(provider="gate",connection="",title="Gate",app=SimpleNamespace(manifest={"dots":{"routes":"is"}},discover=lambda _:([dict(ref="r:"+n,item=i,how="leads to the IP address",provider="Gate",source="routes",external=n,name=n,fields=dict(domains=n)) for i,n in ROUTES],{})))
    ROUTES = [(box,"album.example.org"),(desk,"map.example.org"),(hut,"odd.example.org")]
    with patch.object(dots,"feeds",lambda db,t:[gate(),*real(db,t)]):
        applications.tick(connect); assert {n for n,_ in asked} == {"album.example.org","map.example.org","odd.example.org"}, "only names that a tool still answers for"
        got = {r["software"]:r for r in show()["applications"]}; assert set(got) == {"Sky Album","Star Map"}, got
        album, stars = got["Sky Album"], got["Star Map"]
        assert (album["machine_name"],album["versions"],album["names"],album["source"]) == ("north/box",["2.1.0"],["album.example.org"],"Gate") and stars["versions"] == ["7.2"]
        # Articles that name it are offered too. A draft is not, and two words far apart are no name.
        assert [(a["title"],a["why"]) for a in album["articles"]] == [("How Sky Album keeps pictures","named in the title"),("The club room","named once in the text")] and not stars["articles"]
        # With several services a person ticks the right ones. A single one is chosen already.
        assert [(s["name"],s["chosen"]) for s in album["services"]] == [("Films",False),("Photos",False)] and [(s["name"],s["chosen"]) for s in stars["services"]] == [("Star maps",True)]
        [job] = jobs(); assert job["title"] == "Sky Album on north/box, Star Map on north/desk" and job["mine"]
        assert len(call("GET","/inventory")["item"]) == 6 and show()["manager"] and call("GET","/inventory/applications",by="reader")["applications"] == []
        # Once a day is enough, and what answers nothing known only once a week.
        asked.clear(); applications.tick(connect); assert not asked, (asked,applications.own())

        pick = lambda r,**v:dict(machine=r["machine"],software=r["software"],name=r["software"],purpose="Keeps the pictures",services=[]) | v
        call("POST","/inventory/applications",pick(album),403,"reader"); call("POST","/inventory/applications",pick(album,services=[box]),409); assert {s["name"] for s in show()["services"]} >= {"Films","Photos","Star maps"} and box not in {s["item"] for s in show()["services"]}; call("POST","/inventory/applications",pick(album,software="Moon Map"),409)
        call("POST","/inventory/applications",pick(album,item=hut),422); call("POST","/inventory/applications",pick(album,name="north/box"),409); call("POST","/inventory/applications",pick(album,purpose=""),422); call("POST","/inventory/applications",pick(album,articles=[other]),409)
        assert len(call("GET","/inventory")["item"]) == 6
        # Saved by mistake: one click takes back the CI, its relationships and the link in the article. Then it is asked again.
        links = lambda:next(a for a in call("GET","/knowledge/articles")["published"] if a["article"] == guide)["links"]
        wrong = call("POST","/inventory/applications",pick(album,services=[photos],articles=[guide],new_service=dict(name="Slide shows",purpose="Evenings",kind="Business service"))); assert links() and not any(r["software"] == "Sky Album" for r in show()["applications"])
        assert call("GET","/tasks")["lately"][0]["said"] == "Sky Album runs on north/box · saved."
        call("POST","/tasks/undo",dict(answers=wrong["answers"])); inv = call("GET","/inventory"); assert not links() and inv["item"][wrong["item"]]["life"]["state"] == "retired"
        assert not any(e["active"] for e in inv["relation"].values() if wrong["item"] in (e["subject"],e["target"])) and any(r["software"] == "Sky Album" for r in show()["applications"])
        made = call("POST","/inventory/applications",pick(album,services=[photos],articles=[guide])); key = made["item"]; inv = call("GET","/inventory")
        assert inv["class"][inv["item"][key]["category"]]["name"] == "Application instance" and {(e["subject"],e["name"],e["target"]) for e in inv["relation"].values() if key in (e["subject"],e["target"])} == {(key,"runs-on",box),(photos,"depends-on",key)}
        # Only the link is new in the article. A person approved the text before, and has to look at it again on the same day as before.
        with connect() as db:
            one, two = db.execute("SELECT * FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision",(tenant,guide)).fetchall()[-2:]
            assert two["links"] == [dict(kind="item",ref=key,inherit=False,origin="name")] and {k for k in one if one[k] != two[k]} == {"revision","links","note","recorded_at"}, two
            assert db.execute("SELECT count(*) AS n FROM knowledge_revision WHERE tenant=%s AND article=%s",(tenant,story)).fetchone()["n"] == 1
        # The machine reaches the service through the application now, and the version stands on the CI.
        assert {"Sky Album","Photos"} <= {x["name"] for x in call("GET","/inventory/impact/"+box)["affected"]}
        facts = lambda:{f["attribute"]:(f["value"],f["source"],f["how"]) for f in call("GET","/inventory/dots/"+key)["facts"] if not f["recorded"]}
        assert facts()["version"] == ("2.1.0","Find applications","told by the application"), facts()
        # Where people open it stands on the application, not only on its machine, and the search finds it.
        assert facts()["web_addresses"][0] == "album.example.org" and key in [r["id"] for r in call("GET","/find?text=album.example.org")["items"]["rows"]]
        # A new version comes by itself. No answer changes nothing, and its reason stays in the log.
        PAGES["album.example.org","/version"]["release"] = "2.2.0"; asked.clear(); applications.refresh(connect,tenant,force=True); assert facts()["version"][0] == "2.2.0" and ("album.example.org","/api/v") not in asked, "asks first what answered the last time"
        down.add("album.example.org"); applications.refresh(connect,tenant,force=True); assert facts()["version"][0] == "2.2.0"; down.clear()
        # Something is there already: it gets the machine and the software, and keeps its name and purpose.
        old = save(name="Our star map",category="Application instance"); r = next(r for r in show()["applications"]); assert r["known"] == [dict(item=old,name="Our star map")]
        call("POST","/inventory/applications",pick(stars,item=old,services=[maps,films])); inv = call("GET","/inventory"); assert (inv["item"][old]["name"],inv["item"][old]["reason"],inv["item"][old]["fields"]) == ("Our star map","Checked",dict(software="Star Map")) and not show()["applications"] and not jobs()
        # Not needed is remembered, and can be asked again.
        ROUTES.append((hut,"map2.example.org")); PAGES["map2.example.org","/api/v"] = dict(major=7,minor=1); dots.refresh(connect,tenant); applications.tick(connect); [r] = show()["applications"]; assert r["machine_name"] == "north/hut" and not r["services"]
        out = dict(machine=hut,software="Star Map"); call("POST","/inventory/applications/leave",out|dict(left_out=True)); assert not show()["applications"] and show()["left_out"] == [dict(out,machine_name="north/hut")]
        call("POST","/inventory/applications/leave",out|dict(left_out=True),409); call("POST","/inventory/applications/leave",out|dict(left_out=False)); assert len(show()["applications"]) == 1
        # An application that says nothing about itself gets the names of its machine, if it is the only one there. With two, nobody guesses.
        cabin = save(name="north/cabin",category="Host"); mill = save(name="Paper mill",category="Application instance"); save("relation",name="runs-on",subject=mill,target=cabin)
        ROUTES.append((cabin,"paper.example.org")); again = lambda ref:(dots.refresh(connect,tenant),dots.refresh(connect,tenant),[(f["value"],f["how"]) for f in call("GET","/inventory/dots/"+ref)["facts"] if f["attribute"] == "web_addresses"])[2]
        assert again(mill) == [("paper.example.org","the only application on this machine")], again(mill)
        press_ = save(name="Printing press",category="Application instance"); save("relation",name="runs-on",subject=press_,target=cabin); assert again(mill) == [] == again(press_)
        ROUTES.pop()
        # Rooksaga knows its own address and version. It asks nobody, and a new version shows with the next look.
        with patch.object(mcp_server,"origin",lambda:"https://dev.club.example.org"), patch.dict(os.environ,BUILD_VERSION="0.0.7"):
            ROUTES.append((desk,"dev.club.example.org")); dots.refresh(connect,tenant); asked.clear(); applications.tick(connect); assert not asked, (asked,applications.own())
            r = next(r for r in show()["applications"] if r["software"] == "Rooksaga"); assert (r["machine_name"],r["versions"],r["use"]) == ("north/desk",["0.0.7"],"development")
            call("POST","/inventory/applications",pick(r,use="holiday"),422); before = len(call("GET","/inventory")["item"])
            # A service that nobody wrote down yet begins in the same step. If it cannot be saved, nothing is.
            overview = dict(name="IT overview",purpose="People find out what depends on what",kind="Business service"); new = lambda **v:pick(r,name="Rooksaga development",use="development",new_service=overview | v)
            call("POST","/inventory/applications",new(kind="Host"),422); call("POST","/inventory/applications",new(name="photos"),409); call("POST","/inventory/applications",new(purpose=" "),422); call("POST","/inventory/applications",new(name="Rooksaga development"),409)
            assert len(call("GET","/inventory")["item"]) == before
            made = call("POST","/inventory/applications",new()); key = made["item"]; inv = call("GET","/inventory"); assert made["services"] == 1 and len(inv["item"]) == before+2
            begun = next(k for k,i in inv["item"].items() if i["name"] == "IT overview"); assert inv["class"][inv["item"][begun]["category"]]["name"] == "Business service" and any((e["subject"],e["name"],e["target"]) == (begun,"depends-on",key) for e in inv["relation"].values())
            assert call("GET","/inventory")["item"][key]["care"]["use"] == "development" and facts()["version"][0] == "0.0.7"
            # Its CI has the library that comes with Rooksaga, without a link. No other CI has it, and an assistant is told.
            assert call("GET","/knowledge")["about"] == [key]
            with connect() as db:
                got = agent_read.item(db,tenant,key); assert len(got["comes_with_it"]) == len(lessons.LESSONS) and "No published article covers it" not in got["unknown"]
                assert "comes_with_it" not in agent_read.item(db,tenant,old)
            os.environ["BUILD_VERSION"] = "0.0.8"; applications.tick(connect); assert facts()["version"][0] == "0.0.8" and not asked
            # That needs no app. Everything else does.
            store("disable"); os.environ["BUILD_VERSION"] = "0.0.9"; applications.tick(connect); assert facts()["version"][0] == "0.0.9" and not asked and not show()["on"]
            assert "Star Map" not in {r["software"] for r in show()["applications"]}
        asked.clear(); applications.refresh(connect,tenant,force=True); assert not asked and not show()["applications"]

# The real request: one page over an encrypted connection, no key, no way to another address, and only what fits.
seen = []


def handle(self, request):
    seen.append((request.method,str(request.url),{k for k in request.headers if k.lower() in ("authorization","cookie")}))
    where = request.url.path
    return httpx.Response(302,headers={"location":"https://thief.example/"},request=request) if where == "/move" else httpx.Response(200,content=b"x"*60_000 if where == "/long" else b"<html>" if where == "/page" else b'["list"]' if where == "/list" else b'{"a":1}',request=request)


with patch.object(httpx.HTTPTransport,"handle_request",handle):
    assert appversions.fetch("album.example.org","/ok") == dict(a=1) and [appversions.fetch("album.example.org",p) for p in ("/move","/long","/page","/list")] == [None]*4
    assert all(u.startswith("https://album.example.org/") and m == "GET" and not h for m,u,h in seen) and len(seen) == 5, seen
    for bad in ("a b.example.org","album.example.org/x","album.example.org:22","-","user@album.example.org"):
        try: appversions.fetch(bad,"/ok"); raise SystemExit("asked "+bad)
        except ValueError: pass
real = json.load(open("apps/appversions/known.json")); assert all(set(k) == {"software","path","is","version"} and k["path"].startswith("/") and k["version"] for k in real) and len({k["software"] for k in real}) == len(real)
for said in (None,{},dict(major=1,minor=2),dict(major=1,minor=2,patch="3"),dict(major=True,minor=2,patch=3)):
    assert not appversions.fits(dict(version=["major","minor","patch"],**{"is":{}}),said), said
assert not appversions.fits(dict(version=["v"],**{"is":{}}),dict(v="<b>1</b>")) and appversions.fits(dict(version=["v"],**{"is":{}}),dict(v="35.0.3")) == "35.0.3"
for name in ("applications.py","applications.js"):
    text = open(name).read().casefold(); assert not [k["software"] for k in real if k["software"].casefold() in text], name+" names a product"
print("PASS which applications run where, with their version, and what depends on them")
