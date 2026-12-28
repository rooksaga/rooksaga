"""An invented observatory: a tool says on which host each machine runs. That is shown at once, and a person confirms it."""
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
from api import app, connect
from reconcile import steady

# A new detail on a linked record is no reason to doubt what it is. Another network card is, because a number can be given again.
known = dict(source={"r":dict(raw=dict(guest_name="gallery",vmid=7,mac="02:00:00:00:00:01"))}); row = lambda linked="x",unchanged=False,**raw:dict(ref="r",linked=linked,unchanged=unchanged,raw=raw)
same = dict(guest_name="gallery",vmid=7,mac="02:00:00:00:00:01")
assert steady(known,row(**same,cpu_count=4)) and steady(known,row(**same|dict(guest_name="new name"))) and steady(known,row(vmid=7)) and steady(known,row(unchanged=True))
assert not steady(known,row(**same|dict(mac="02:00:00:00:00:99"))) and not steady(known,row(linked=None,**same)) and steady(dict(source={}),row(**same))
first = dict(source={"r":dict(raw=dict(guest_name="gallery",vmid=7))}); assert steady(first,row(**same)), "a network address that is reported for the first time changes nothing"

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def mac(n):
    return f"02:00:00:00:00:{n:02x}"


def thing(n, **fields):
    return dict(ref="t:"+str(n),provider="T",instance="",source="things",external=str(n),name="x",fields=dict(mac=mac(n),**fields))


items = {n:save("item",name=name,category=kind,fields=dict(mac=mac(n))) for n,name,kind in ((1,"Dome host","Host"),(2,"Garden host","Host"),(3,"Gallery machine","Virtual machine"),(4,"Weather machine","Virtual machine"),(5,"Old machine","Virtual machine"))}
site = save("item",name="Star page address",category="Proxy route",fields=dict(backend="192.0.2.3"))


class Tool:
    manifest = dict(name="Cabinet",dots=dict(things="is"),discovery={})
    rows = [thing(1,node_name="dome",pve_cluster="a"),thing(2,node_name="garden",pve_cluster="a"),thing(3,virtualization_node="dome",pve_cluster="a",address="192.0.2.3"),
            thing(4,virtualization_node="dome",pve_cluster="a"),thing(5,virtualization_node="nowhere",pve_cluster="a")]
    def discover(self, settings):
        return [dict(r) for r in self.rows], {}


def waiting():
    return [(c["subject_name"],c["label"],c["target_name"],c["instead_of"]) for c in call("GET","/inventory/connections",by="visitor")["connections"]]


def pair(a, b, name="runs-on"):
    return dict(subject=a,target=b,name=name)


def decide(pairs, accept=True, code=200, by="guide"):
    return call("POST","/inventory/connections",dict(pairs=pairs,accept=accept),code,by)


tool = Tool()
with patch.object(integrations,"REGISTRY",dict(cabinet=tool)), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)):
    dots.refresh(connect,tenant)
    assert waiting() == [("Gallery machine","runs on","Dome host",[]),("Weather machine","runs on","Dome host",[]),("Star page address","depends on","Gallery machine",[])], waiting()
    # It stands on both sides, and it is no relationship yet: nothing is affected.
    d = call("GET","/inventory/dots/"+items[3]); assert [(c["name"],c["source"]) for c in d["connections"]] == [("runs-on","Cabinet"),("depends-on","Cabinet")] or len(d["connections"]) == 2
    assert len(call("GET","/inventory/dots/"+items[1])["connections"]) == 2 and call("GET","/inventory/impact/"+items[1])["affected"] == []
    # Only what is reported can be decided here, only by administrators, and all or nothing.
    decide([pair(items[3],items[1])],code=403,by="visitor"); decide([pair(items[3],items[1]),pair(items[3],items[2])],code=409); decide([pair(items[5],items[1])],code=409); assert len(waiting()) == 3
    decide([pair(items[3],items[1]),pair(site,items[3],"depends-on")]); assert waiting() == [("Weather machine","runs on","Dome host",[])]
    assert {a["name"] for a in call("GET","/inventory/impact/"+items[1])["affected"]} == {"Gallery machine","Star page address"}
    edge = next(e for e in call("GET","/inventory")["relation"].values() if e["subject"] == items[3]); assert edge["reason"] == "Reported by Cabinet: Runs on node · dome" and edge["active"]
    # A refusal stays, also when it is reported again.
    decide([pair(items[4],items[1])],accept=False); dots.refresh(connect,tenant); assert waiting() == []; decide([pair(items[4],items[1])],code=409)
    # The machine moves to another host. The page says what is recorded, and accepting ends the earlier one.
    tool.rows = [r if r["external"] != "3" else thing(3,virtualization_node="garden",pve_cluster="a",address="192.0.2.3") for r in tool.rows]; dots.refresh(connect,tenant)
    assert waiting() == [("Gallery machine","runs on","Garden host",["Dome host"])]; decide([pair(items[3],items[2])])
    hosts = [call("GET","/inventory")["item"][e["target"]]["name"] for e in call("GET","/inventory")["relation"].values() if e["active"] and e["subject"] == items[3]]; assert hosts == ["Garden host"] and waiting() == []
    # Two nodes with one name in two clusters: the cluster decides. Without it nobody guesses.
    third = save("item",name="Cellar host",category="Host",fields=dict(mac=mac(6))); tool.rows = tool.rows+[thing(6,node_name="garden",pve_cluster="b")]
    tool.rows = [r if r["external"] != "5" else thing(5,virtualization_node="garden",pve_cluster="b") for r in tool.rows]; dots.refresh(connect,tenant); assert waiting() == [("Old machine","runs on","Cellar host",[])]
    tool.rows = [r if r["external"] != "5" else thing(5,virtualization_node="garden") for r in tool.rows]; dots.refresh(connect,tenant); assert waiting() == []
    # People sign in to an application at an address. As long as no service stands on the access provider, the connection leads to the provider itself.
    door = save("item",name="Night door",category="Application instance",fields=dict(web_addresses="door.example.org"))
    shows = [save("item",name=name,category="Application instance",fields=dict(signs_in_at="door.example.org")) for name in ("Star atlas","Moon diary","Comet list","Visitor book")]
    gate = [pair(k,door,"depends-on") for k in shows]; full = lambda:{c["subject_name"]:c for c in call("GET","/inventory/connections")["connections"]}
    assert {(n,c["target_name"],bool(c["ask"])) for n,c in full().items()} == {(n,"Night door",True) for n in ("Star atlas","Moon diary","Comet list","Visitor book")}
    decide(gate[:2]); decide([gate[3]],accept=False)
    # A technical service stands on it now. What is recorded moves there with one yes, what is new leads there at once, and a no stays a no.
    service = save("item",name="Signing in",category="Technical service"); save("relation",subject=service,target=door,name="depends-on")
    found = full(); assert {n:(c["target_name"],c["instead_of"]) for n,c in found.items()} == {"Star atlas":("Signing in",["Night door"]),"Moon diary":("Signing in",["Night door"]),"Comet list":("Signing in",[])}, found
    assert "“Night door” is the application behind it" in found["Star atlas"]["ask"] and "only with this sign-in" in found["Comet list"]["ask"]
    decide(gate[:1],code=409); decide([pair(k,service,"depends-on") for k in shows[:3]]); assert waiting() == []
    lead = {(e["subject"],e["target"]) for e in call("GET","/inventory")["relation"].values() if e["active"] and e["name"] == "depends-on"}
    assert {(k,service) for k in shows[:3]} <= lead and not {(k,door) for k in shows} & lead
    assert {a["name"] for a in call("GET","/inventory/impact/"+door)["affected"]} == {"Signing in","Star atlas","Moon diary","Comet list"}, "the application is still needed by all, through the service"
    # With two services on one provider nobody guesses which one is meant.
    late = save("item",name="Planet song",category="Application instance",fields=dict(signs_in_at="door.example.org")); assert full()["Planet song"]["target"] == service
    second = save("item",name="Opening the dome",category="Technical service"); save("relation",subject=second,target=door,name="depends-on"); assert full()["Planet song"]["target"] == door
print("PASS what a tool reports as a connection is shown at once, and counts after a person confirmed it. What needs a sign-in leads to the technical service")
