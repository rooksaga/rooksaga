"""An invented club has a proxy, name records inside and four machines. Together they say how each name reaches its machine,
and so what routes to what. Nothing is related before a person accepts it."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import dots
import integrations
import public_names
from api import app, connect

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def row(source, external, name, **fields):
    return dict(ref=f"{source}:{external}",provider="Tool",instance="club",source=source,external=external,name=name,fields=fields)


class Tool:
    def __init__(self, *rows):
        self.manifest, self.rows = dict(name="Front desk",dots=dict(routes="leads_to",records="leads_to"),discovery={}), list(rows)

    def discover(self, settings):
        return [dict(r,fields=dict(r["fields"])) for r in self.rows], {}


HERE = "gate.example.org"
route = lambda n,names,to:row("routes",n,names.split(",")[0],domains=names,backend=to,arrives_at=HERE)
record = lambda n,name,to:row("records",n,name,type="A",value=to,local_names=name)
gate, album, music, plans = (save("item",name=n,category="Host",fields=dict(address=a)) for n,a in (("north/gate","192.0.2.1"),("north/album","192.0.2.2"),("north/music","192.0.2.3"),("north/plans","192.0.2.4")))
many = "club.example.org, stars.example.org, moon.example.org, sun.example.org, xn--gallry-dua.example.org"
desk = Tool(route("1",many,"192.0.2.2"),route("2","music.example.org","192.0.2.3"),route("3","plans.example.org","192.0.2.4"),route("4",HERE,"192.0.2.1"),
            record("1",HERE,"192.0.2.1"),record("2","club.example.org","192.0.2.1"),record("3","attic.example.org","192.0.2.4"))
waiting = lambda:{(c["subject_name"],c["label"],c["target_name"]):c for c in call("GET","/inventory/connections")["connections"]}
names = lambda:{n["name"]:n for n in call("GET","/inventory/names")["names"]}

with patch.object(integrations,"REGISTRY",dict(desk=desk)), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)):
    again = lambda:dots.refresh(connect,tenant)
    again(); got = waiting()
    # One suggestion for each machine behind the proxy, none for the proxy itself, and the names are the evidence.
    assert set(got) == {("north/gate","routes to",n) for n in ("north/album","north/music","north/plans")}, got
    first = got["north/gate","routes to","north/album"]; assert first["why"].startswith("club.example.org, ") and first["why"].endswith(" and 2 more") and "xn--" not in first["why"] and first["source"] == "Front desk" and not first["instead_of"], first
    assert got["north/gate","routes to","north/music"]["why"] == "music.example.org" == got["north/gate","routes to","north/music"]["names"]
    assert not [e for e in call("GET","/inventory")["relation"].values() if e["active"]], "nothing is related before somebody accepts it"
    # The way of each name, inside and outside. Without an answer from outside it says so.
    told = names(); assert told["club.example.org"]["inside"] == ["north/gate"] and told["music.example.org"]["inside"] == [] and told["club.example.org"]["item_name"] == "north/album" and {n["to"] for n in told.values()} == {None}
    with connect() as db:
        asked = set(public_names.known(db,tenant,public_names.snapshot(db,tenant)))
    assert "attic.example.org" not in asked and "attic.example.org" not in told and "club.example.org" in asked, "a name that is recorded only inside stays inside"
    facts = {(f["attribute"],f["value"]) for f in call("GET","/inventory/dots/"+plans,by="visitor")["facts"]}; assert {("local_names","attic.example.org"),("arrives_at",HERE)} <= facts, facts

    # One task for all of them, for whoever decides, and its page accepts them at once.
    job = lambda:[t for t in call("GET","/tasks")["tasks"] if t["kind"] == "connection"]
    [one] = job(); assert one["title"] == "3 suggested relationships" and one["page"] == "Connections" and one["mine"] and "Front desk reports" in one["ask"], one
    # Names inside that nobody recorded a machine for, with what another tool calls it. Only when asked, and nothing is kept.
    club_desk = desk.rows; desk.manifest["dots"]["seen"] = "is"
    desk.rows = [*club_desk,record("9","shelf.example.org","192.0.2.44"),row("seen","s1","Shelf 69:1a",address="192.0.2.44"),record("10","moon-base.example.org","192.0.2.45")]
    lost = call("GET","/inventory/names/loose"); assert [(n["name"],n["to"],[(m["name"],m["decided"]) for m in n["machines"]]) for n in lost["names"]] == [("moon-base.example.org",["192.0.2.45"],[]),("shelf.example.org",["192.0.2.44"],[("Shelf 69:1a",False)])] and not lost["silent"], lost
    call("GET","/inventory/names/loose",code=403,by="visitor"); assert "shelf.example.org" not in {n["name"] for n in call("GET","/inventory/names")["inside"]}
    desk.rows = club_desk; del desk.manifest["dots"]["seen"]; assert {n["name"]:[i["name"] for i in n["items"]] for n in call("GET","/inventory/names")["inside"]} == {HERE:["north/gate"],"club.example.org":["north/gate"],"attic.example.org":["north/plans"]}

    pair = lambda c:{k:c[k] for k in ("subject","target","name")}
    call("POST","/inventory/connections",dict(pairs=[pair(first)],accept=True),403,"visitor")
    call("POST","/inventory/connections",dict(pairs=[pair(first),pair(got["north/gate","routes to","north/music"])],accept=True)); call("POST","/inventory/connections",dict(pairs=[pair(got["north/gate","routes to","north/plans"])],accept=False))
    again(); assert not waiting() and not job(), "a decision is not asked for again"
    [edge] = [e for e in call("GET","/inventory")["relation"].values() if e["active"] and e["target"] == album]; assert (edge["subject"],edge["name"]) == (gate,"routes-to")
    # The machines behind the proxy still run when it fails, so a person has to check them.
    fails = call("GET","/inventory/impact/"+gate); assert {x["name"] for x in fails["unclear"]} == {"north/album","north/music"} and not fails["affected"]
    # A name that leads somewhere else now is gone from the evidence. What was accepted stays.
    desk.rows[1] = route("2","music.example.org","192.0.2.4"); again()
    assert not [f for f in call("GET","/inventory/dots/"+music)["facts"] if f["attribute"] in ("domains","arrives_at")] and names()["music.example.org"]["item_name"] == "north/plans"
    assert len([e for e in call("GET","/inventory")["relation"].values() if e["active"]]) == 2

    # Two CIs with the address of the proxy, or none at all: nobody knows which one, so nothing is suggested.
    hut = save("item",name="north/hut",category="Host",fields=dict(address="192.0.2.5")); desk.rows.append(route("5","hut.example.org","192.0.2.5")); again()
    assert set(waiting()) == {("north/gate","routes to","north/hut")}
    twin = save("item",name="north/gate again",category="Host",fields=dict(address="192.0.2.1")); again(); assert not waiting(), waiting()
    save("item",action="life",ref=twin,name="north/gate again",life="retired",anyway=True); again(); assert set(waiting()) == {("north/gate","routes to","north/hut")}
    desk.rows = [r for r in desk.rows if r["external"] != "4" and r["source"] == "routes"]; again(); assert not waiting()

# What the app says about its own server, in its own form.
from apps import node64
found = [row("routes","1","a.example.org",domains="a.example.org",backend="192.0.2.2"),row("routes","2","b.example.org",domains="b.example.org",redirects_to="a.example.org"),row("records","1","a.example.org",type="A",value="192.0.2.1")]
with patch("discovery.discover",lambda:(found,{})), patch.object(node64,"origin",lambda:"https://gate.example.org:8443"):
    one, two, three = (r["fields"] for r in node64.dots(None)); assert one["arrives_at"] == HERE and "arrives_at" not in two and three["local_names"] == "a.example.org" and "arrives_at" not in three
print("PASS how each name reaches its machine, and what routes to what after a person accepted it")
