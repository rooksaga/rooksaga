"""An invented observatory decides about everything a source reports in one list, and only strong evidence is ticked."""
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login, private = uuid4().hex, uuid4().hex, tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,UNIFI_PRIVATE_DIR=private.name,NODE64_PRIVATE_DIR=private.name,
                  NODE64_URL="https://node.invalid",ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","reviewer"))}))
from api import app
from apps.kit import digest

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def item(name, category="Virtual machine", **fields):
    return call("POST","/inventory",dict(kind="item",name=name,category=category,fields=fields,reason="Checked",revision=state()["revision"]))["ref"]


def row(provider, source, name, **fields):
    return dict(ref=digest([source,name]),provider=provider,instance="dome" if provider == "UniFi" else "node",source=source,external=name,name=name,fields=fields)


unifi = [row("UniFi","unifi_networks","Dome",vlan=20,address_range="192.0.2.0/24"),row("UniFi","unifi_devices","Dome switch",mac="02:00:00:00:00:02"),
         row("UniFi","unifi_clients","gallery-7",mac="02:00:00:00:0a:01",address="192.0.2.51"),row("UniFi","unifi_clients","visitor-phone",mac="02:00:00:00:0a:99",address="192.0.2.90"),
         row("UniFi","unifi_clients","host-a",mac="02:00:00:00:0a:03",address="192.0.2.50"),row("UniFi","unifi_clients","Moon clock",mac="02:00:00:00:0a:04",address="192.0.2.60")]
node = [row("Node64","routes","gallery",domains="gallery.example.org, www.gallery.example.org",backend="192.0.2.51",port=8080,protocol="http"),
        row("Node64","routes","twin",domains="twin.example.org",backend="192.0.2.250"),row("Node64","routes","TWIN",domains="twin2.example.org",backend="192.0.2.250"),
        row("Node64","records","gallery.example.org",type="A",value="203.0.113.9"),row("Node64","records","old.example.org",type="A",value="203.0.113.9"),
        row("Node64","hosts","Star host",address="192.0.2.50"),row("Node64","hosts","Camera",address="192.0.2.77"),row("Node64","hosts","Lamp",address="192.0.2.61"),row("Node64","hosts","Sundial",address="192.0.2.88")]
copy = lambda x:json.loads(json.dumps(x))
patch("apps.unifi.read",lambda s:(copy(unifi),{"unifi_devices":"1","unifi_networks":"1"},[])).start()
patch("apps.node64.discover",lambda _:(copy(node),{"proxy_hosts":"3","dns64_config":"2","monitor64_overview":"4"})).start()
for app_,more in (("unifi",dict(endpoint="https://gate.invalid",cluster="dome",secret="k"*40,replace=False)),("node64",None)):
    call("POST",f"/apps/{app_}/install",dict(revision=0))
    revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == app_)["revision"]
    call("POST",f"/apps/{app_}/"+("connect" if more else "enable"),dict(revision=revision,**(more or {})))

gallery = item("Gallery machine",mac="02-00-00-00-0A-01"); star = item("Star host","Host",address="192.0.2.50"); camera = item("Camera",address="192.0.2.78")
clock = item("Moon clock"); lamp = item("Garden lamp",address="192.0.2.61"); page = item("Star page","Business service",address="192.0.2.51")


def scan(provider="unifi"):
    r = call("POST",f"/inventory/discover?provider={provider}",{}); names = {x["ref"]:x["name"] for x in r["rows"]}
    return r, {names[k]:(o["action"],o["target"],o["sure"]) for k,o in r["offers"].items()}


def decide(r, provider="unifi", code=200, by="guide", **chosen):
    refs = {x["name"]:x["ref"] for x in r["rows"]}
    return call("POST","/inventory/apply-chosen",dict(provider=provider,proof=r["batch"],reason="As reported",chosen=[dict(ref=refs[k.replace("_"," ")],action=a) for k,a in chosen.items()]),code,by)


# A machine on a cable is only shown if it is in the inventory. A stranger and an equal name are not.
r, o = scan()
assert o == {"Dome":("create","",True),"Dome switch":("create","",True),"gallery-7":("link",gallery,True),"host-a":("link",star,True)}, o
assert "visitor-phone" not in json.dumps(r) and "0a:99" not in json.dumps(r) and "Moon clock" not in {x["name"] for x in r["rows"]}
before = state()["revision"]
decide(r,Dome="create",code=403,by="helper"); decide(r,Dome="link",code=409); decide(r,**{"gallery-7":"create"},code=409); decide(dict(r,batch="x"),Dome="create",code=409)
assert state()["revision"] == before
assert decide(r,Dome="create",**{"gallery-7":"link","host-a":"link","Dome_switch":"skip"}) == dict(created=1,linked=2,refreshed=0,skipped=1,connected=0)
s = state(); assert s["item"][gallery]["resolved"]["address"]["value"] == "192.0.2.51" and s["item"][star]["resolved"]["mac"]["value"] == "02:00:00:00:0a:03"
r, o = scan(); assert o == {} and all(r["plan"][x["ref"]][0] in ("unchanged","skipped") for x in r["rows"]), "nothing is asked again"
# It got another address: no question about who it is. A machine that is switched off is not missing.
unifi[2]["fields"]["address"] = "192.0.2.52"; r, o = scan(); assert o == {"gallery-7":("refresh",gallery,True)}; decide(r,**{"gallery-7":"refresh"})
gone = unifi.pop(4); r, _ = scan(); assert r["outcome"] == "complete" and r["missing"] == []; unifi.insert(4,gone)
unifi[2]["fields"]["address"] = "192.0.2.51"; r, _ = scan(); decide(r,**{"gallery-7":"refresh"})
assert client.post("/inventory",auth=("guide",login),headers={"X-Rooksaga":"1"},json=dict(kind="link",ref=unifi[3]["ref"],action="create",provider="unifi",connection="dome",proof="x",reason="x",revision=state()["revision"])).status_code in (409,422)

# Websites: routes are new, names in the name service are a question, and address plus name is the same machine.
r, o = scan("node64")
assert o["gallery"] == ("create","",False) and o["twin"][2] is False and o["TWIN"][2] is False and o["old.example.org"] == ("create","",False)
assert o["Star host"] == ("link",star,True) and o["Camera"] == ("link",camera,False) and o["Lamp"] == ("link",lamp,False) and o["Sundial"] == ("create","",False)
# A web name is evidence. It waits for nobody and makes no task, in any source that says so. A machine still does.
kinds = {x["name"]:(x["source"],r["plan"][x["ref"]][0],bool(r["offers"][x["ref"]].get("known"))) for x in r["rows"]}
assert all((action == "known") == (source in ("routes","records")) == known for source,action,known in kinds.values()), kinds
asked = {f["name"] for x in call("GET","/inventory/findings")["sources"] if x["provider"] == "node64" for f in x["findings"]}
assert "Star host" in asked and not asked & {k for k,v in kinds.items() if v[1] == "known"}, asked
why = {x["name"]:r["offers"][x["ref"]]["why"] for x in r["rows"]}; assert why["Star host"] == "Same IP address and name" and "Not the same: address" in why["Camera"], why
lead = {x["name"]:r["offers"][x["ref"]].get("leads") for x in r["rows"] if x["ref"] in r["offers"]}; assert lead["gallery"] == "Gallery machine" and not lead["twin"] and not lead["Camera"], lead
# The address that UniFi knows leads from the website to the machine, and both are accepted in one step. A service with the same address is not the machine.
assert decide(r,"node64",gallery="create",Star_host="link",Lamp="link",**{"old.example.org":"skip","gallery.example.org":"skip"}) == dict(created=1,linked=2,refreshed=0,skipped=2,connected=1)
r, o = scan("node64"); site = next(x["linked"] for x in r["rows"] if x["name"] == "gallery")
assert r["placements"] == [] and "old.example.org" not in o and site in json.dumps(call("GET","/inventory/impact/"+gallery))
edges = lambda:{(e["subject"],e["target"]) for e in state()["relation"].values() if e["active"]}
assert edges() == {(site,gallery)}
# An address that only sends visitors on leads to the website, not to a machine. A website taken back is suggested as a connection again.
node.append(row("Node64","routes","www-gallery",domains="pictures.example.org",redirects_to="gallery.example.org",cdn="CDN64")); node.append(row("Node64","routes","lost",domains="lost.example.org",redirects_to="nowhere.example.org"))
r, o = scan("node64"); assert o["www-gallery"] == ("create","",False) and next(r["offers"][x["ref"]].get("leads") for x in r["rows"] if x["name"] == "www-gallery") == "gallery"
assert decide(r,"node64",**{"www-gallery":"create","lost":"create"})["connected"] == 1
r, o = scan("node64"); onward = next(x["linked"] for x in r["rows"] if x["name"] == "www-gallery"); assert edges() == {(site,gallery),(onward,site)} and onward in json.dumps(call("GET","/inventory/impact/"+gallery))
assert state()["item"][onward]["resolved"]["cdn"]["value"] == "CDN64"
call("POST","/inventory",dict(kind="relation",subject=site,target=gallery,name="depends on",action="undo",reason="Test",revision=state()["revision"]))
r, _ = scan("node64"); assert [(p["guest"],p["host"],p["name"],p["sure"]) for p in r["placements"]] == [(site,gallery,"depends on",True)]
# Not right: it is left out, not suggested again and not added by accepting the website, until a person takes that back.
which = dict(provider="node64",chosen=[r["placements"][0]["id"]],reason="Another machine answers now")
call("POST","/inventory/apply-connections",dict(which,action="refuse"),403,"helper"); assert call("POST","/inventory/apply-connections",dict(which,action="refuse"))["refused"] == 1
r, _ = scan("node64"); assert r["placements"] == [] and [p["id"] for p in r["refused"]] == which["chosen"] and (site,gallery) not in edges() and site not in json.dumps(call("GET","/inventory/impact/"+gallery)["affected"])
node[0]["fields"]["port"] = 8443; r, o = scan("node64"); port = next(x for x in r["rows"] if x["name"] == "gallery")
call("POST","/inventory",dict(kind="link",provider="node64",ref=port["ref"],proof=port["proof"],action="link",target=site,reason="New port",revision=state()["revision"])); assert scan("node64")[0]["placements"] == []
call("POST","/inventory/apply-connections",dict(which,action="refuse"),409); call("POST","/inventory/apply-connections",dict(which,action="ask again")); r, _ = scan("node64"); assert len(r["placements"]) == 1 and r["refused"] == []
call("POST","/inventory/apply-connections",dict(provider="node64",chosen=[p["id"] for p in r["placements"]],reason="As reported")); assert (site,gallery) in edges()
# A content network appears in front of a known website: a new detail. Its answer is missing once: what is known stays.
node[0]["fields"]["cdn"] = "CDN64"; r, o = scan("node64"); assert o["gallery"] == ("refresh",site,True); decide(r,"node64",gallery="refresh"); assert state()["item"][site]["resolved"]["cdn"]["value"] == "CDN64"
del node[0]["fields"]["cdn"]; node[0]["unread"] = True; r, o = scan("node64"); assert "gallery" not in o and next(r["plan"][x["ref"]][0] for x in r["rows"] if x["name"] == "gallery") == "unchanged"; del node[0]["unread"]

# What Node64 says about websites, in its own form.
from copy import deepcopy as copy_of
from apps.node64.records import normalize, through
hosts = dict(hosts=[dict(id=1,kind="proxy",names=["a.example.org"],target="http://192.0.2.51:80"),dict(id=2,kind="redirect",names=["b.example.org"],redirect_target="a.example.org",redirect_code=301),
                    dict(id=3,kind="redirect",names=["c.example.org"],redirect_target="https://A.example.org:8443/path?x=1")])
told = list(normalize("proxy_hosts",hosts,"https://node.invalid")); through(lambda *a:dict(structuredContent=dict(names=[dict(host_id=2,name="b.example.org")])),hosts,told)
assert [x.get("behind") for x in told] == [None,"b.example.org",None]
from unittest.mock import patch as swap
from apps import node64
with swap("apps.node64.discover",lambda _:(copy_of(told),{})):
    assert [x["fields"].get("cdn_domains") for x in node64.dots(None)] == [None,"b.example.org",None]
assert [x["fields"].get("cdn") for x in told] == [None,"CDN64",None] and [x["fields"].get("redirects_to") for x in told] == [None,"a.example.org","a.example.org"] and "path" not in json.dumps(told)
def refused(*a): raise ValueError()
told = list(normalize("proxy_hosts",hosts,"https://node.invalid")); through(refused,hosts,told); assert all(x["unread"] and "cdn" not in x["fields"] for x in told)
with swap("apps.node64.discover",lambda _:(copy_of(told),{})):
    assert all(x["silent"] == ["cdn_domains"] and "cdn_domains" not in x["fields"] for x in node64.dots(None))

# A machine and the one that took its place: asked, never merged, and not asked again.
from types import SimpleNamespace
from api import connect
from inventory import write
from successor import stem
assert stem("lens") == stem("lens01") == stem("Lens-2.example.org") == stem("lens-old") and stem("web") != stem("webcam") and not stem("a1") and not stem("192.0.2.1") and stem("lens-north") != stem("lens-south")
def machine(name, power, category="Virtual machine"):
    key, ref = item(name,category), digest(["pve",name])
    with connect() as db:
        user = SimpleNamespace(tenant=tenant,subject="guide")
        write(db,user,"source",ref,dict(ref=ref,provider="Proxmox",instance="dome",source="pve_qemu",external=name,name=name,fields=dict(power_state=power),raw=dict(power_state=power),feed="Proxmox",category="virtual-machine",place="",proof="x"))
        write(db,user,"link",ref,dict(target=key,action="link",reason="Checked"))
    return key
lens, lens1 = machine("lens","stopped"), machine("lens01","running")
for n,p in (("node-1","running"),("node-2","running"),("node-3","stopped"),("mast-1","running"),("mast-2","stopped"),("cup","stopped"),("saucer","running"),("tripod","stopped"),("tripod2","stopped")): machine(n,p)
call("POST","/inventory",dict(kind="relation",subject=site,target=lens,name="depends on",reason="Test",revision=state()["revision"]))
pair, = call("GET","/inventory/successors")["pairs"]; assert pair == dict(old=lens,new=lens1,old_name="lens",new_name="lens01",needed_by=["gallery"])
assert call("GET","/inventory/successors",by="helper")["manager"] is False and any(t["key"] == "same:old" for t in call("GET","/tasks")["tasks"]) and "same:old" not in json.dumps(call("GET","/tasks",by="helper"))
both = dict(old=lens,new=lens1); call("POST","/inventory/successors",both,403,"helper"); call("POST","/inventory/successors",dict(old=lens1,new=lens),409)
before = state()["revision"]; call("POST","/inventory/successors",both); assert call("GET","/inventory/successors")["pairs"] == [] and state()["revision"] == before; call("POST","/inventory/successors",both,409)
print("PASS everything a source reports is decided in one list, websites lead to their machines, and replaced machines are asked about once")
private.cleanup()
