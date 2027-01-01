"""Three tools of an invented observatory club report the same address. An administrator puts them in an order, leaves one out, and makes exceptions."""
import json
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("reader","reader"))}))
from api import app, connect
from core.inventory import write

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


state = lambda by="guide":call("GET","/inventory",by=by)
def save(kind="item", code=200, **body):
    return call("POST","/inventory",dict(dict(reason="Checked"),**body,kind=kind,revision=state()["revision"]),code).get("ref")
rev = lambda:state()["revision"]
def order(category, *names, out=(), field="address", code=200, by="guide"):
    return call("POST","/inventory/sources/order",dict(revision=rev(),category=category,field=field,order=list(names),out=list(out)),code,by)
def own(item, way, code=200, by="guide", field="address", **more):
    return call("POST","/inventory/sources/exception",dict(dict(revision=rev(),item=item,field=field,way=way,reason="It has two network cards"),**more),code,by)
value = lambda key,field="address":state()["item"][key]["resolved"][field]
rows = lambda by="guide":call("GET","/inventory/sources/order",by=by)["fields"]


def said(target, **by_feed):
    """What the tools report about one CI, saved the way a review saves it."""
    with connect() as db:
        user = SimpleNamespace(subject="guide",tenant=tenant)
        for source,(feed,fields) in by_feed.items():
            ref = target+source
            write(db,user,"source",ref,dict(ref=ref,provider="x",instance="dome",external=ref,source=source,feed=feed,name="vega",fields=fields,raw=fields,category="Host"))
            write(db,user,"link",ref,dict(target=target))
        db.commit()


call("GET","/auth/me")
north, south, box = (save(name=n,category=c) for n,c in (("north01","Virtual machine"),("south01","Virtual machine"),("shed01","Host")))
WATCH, GATE, PLAN = "Node64 / Monitor64", "UniFi", "Ansible"
two = lambda n:dict(hosts=(WATCH,dict(address=f"192.0.2.{n}")),unifi_devices=(GATE,dict(address=f"192.0.2.{n+100}")),ansible_hosts=(PLAN,dict(address=f"192.0.2.{n}")))
said(north,**two(1)); said(box,**two(3)); said(south,hosts=(WATCH,dict(address="192.0.2.2")))

# Without an order everything is as before: they differ, nothing is chosen, and one source alone counts.
v = value(north); assert v["conflict"] and v["value"] is None and v["provisional"] and not v["decided"] and len(v["facts"]) == 3, v
assert value(south)["value"] == "192.0.2.2"
first = rows()[0]; assert first["field"] == "address" and first["differ"] == 1 and set(first["sources"]) == {WATCH,GATE,PLAN} and first["rule"] == "", first
assert not any(r["category"] == "x" for r in rows()) and rows("reader") == rows()

# All attributes of a class: who can fill them, also if no CI has a value and if the app is not connected.
allof = lambda c,code=200,by="guide":call("GET","/inventory/sources/order?category="+c,code=code,by=by)
def switch(app, on):
    with connect() as db:
        db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,%s,'guide','enable',true,%s,'{}')",(tenant,app,on)); db.commit()
f = {r["field"]:r for r in allof("Virtual machine")["fields"]}
assert f["memory_bytes"]["off"] == ["Proxmox"] and "Proxmox" not in f["memory_bytes"]["order"] and f["memory_bytes"]["cis"] == 0 and not f["memory_bytes"]["by_hand"], f["memory_bytes"]
assert f["address"]["sources"] == first["sources"] | {WATCH:2} and f["address"]["cis"] == 2 and f["address"]["meaning"], f["address"]
switch("proxmox",True); f = {r["field"]:r for r in allof("Virtual machine")["fields"]}
assert f["memory_bytes"]["off"] == [] and "Proxmox" in f["memory_bytes"]["order"] and "unit byte" in f["memory_bytes"]["written"][0]
assert f["memory_bytes"]["best"] == "Proxmox" and f["address"]["best"] == "" and f["address"]["against"] == {WATCH:1,GATE:1,PLAN:1}, f["address"]
assert f["power_state"]["reading"] and f["width_mm"]["by_hand"] and f["width_mm"]["order"] == ["Manual"] and "storage_id" not in f and "vlan" in f and f["vlan"]["by_hand"]
assert "02:00:00:00:00:01" in f["mac"]["written"][0] and "UniFi" in f["mac"]["off"]
# A detail that an administrator skips is not filled by this source.
save("mapping",ref="pve_qemu",category="Virtual machine",fields={"memory_bytes":"Skip","cpu_count":"processor"})
f = {r["field"]:r for r in allof("Virtual machine")["fields"]}; assert f["memory_bytes"]["by_hand"] and "Proxmox" in f["processor"]["order"] and f["cpu_count"]["by_hand"], (f["memory_bytes"],f["processor"])
# Each source says how it finds its CI. One that only adds details never creates a CI.
m = {r["name"]:r for r in allof("Virtual machine")["matching"]}; clients = next(r for n,r in m.items() if "Machines on a cable" in n); assert clients["only"] and clients["by"] == ["MAC address","IP address"] and not clients["on"], clients
guests = next(r for n,r in m.items() if "Virtual machines" in n); assert not guests["only"] and guests["on"] and guests["by"] == ["MAC address","hardware ID","name"] and guests["known"] == "its machine number" and "Power" not in guests["adds"], guests
# Assets have no order. The maker has a list, the model an app that knows the names.
a = allof("assets"); g = {r["field"]:r for r in a["fields"]}; assert "agreed name for each maker" in g["maker"]["written"][0] and "SNMP" in g["maker"]["off"]+g["maker"]["offers"] and "order" not in g["maker"] and g["amount"]["offers"] == []
assert [(h["name"],h["on"]) for h in a["helpers"]["model"]] == [("Device catalogue",False)]; switch("devicecatalogue",True); assert allof("assets")["helpers"]["model"][0]["on"]
before = rev(); assert allof("Virtual machine",by="reader")["fields"] and not allof("Virtual machine",by="reader")["manager"] and rev() == before; allof("Nothing",404)

# An order counts for every CI of the class and for no other class. The next source fills a gap and overwrites nothing.
order("Virtual machine",GATE,WATCH,PLAN)
v = value(north); assert v["value"] == "192.0.2.101" and v["priority"] == GATE and v["decided"] and v["conflict"] and not v["provisional"], v
v = value(south); assert v["value"] == "192.0.2.2" and v["priority"] == WATCH and v["leads"] == GATE and not v["provisional"], v
assert value(box)["value"] is None
# A class above passes its order down, until the class has its own.
order("Compute",WATCH,GATE); assert value(box)["value"] == "192.0.2.3" and value(north)["value"] == "192.0.2.101"

# A source that is left out keeps what it said, but it is not used and no reason for a conflict.
order("Virtual machine",WATCH,PLAN,out=[GATE])
v = value(north); assert v["value"] == "192.0.2.1" and not v["conflict"] and [f["value"] for f in v["unused"]] == ["192.0.2.101"] and len(v["facts"]) == 2, v
assert next(r for r in rows() if r["category"] == "Virtual machine")["out"] == [GATE]

# One CI is an exception. The order of the class changes, the exception stays, and it says why.
own(north,"source",source=GATE); own(south,"locked",reason="The provider changes it at night")
v = value(north); assert v["value"] == "192.0.2.101" and v["own"]["way"] == "source" and v["own"]["reason"] == "It has two network cards", v
said(south,hosts=(WATCH,dict(address="192.0.2.99"))); order("Virtual machine",PLAN,WATCH,GATE)
v = value(south); assert v["value"] == "192.0.2.2" and v["own"]["way"] == "locked" and v["facts"][0]["value"] == "192.0.2.99", v
assert value(north)["value"] == "192.0.2.101"
assert [(x["name"],x["way"]) for x in next(r for r in rows() if r["category"] == "Virtual machine")["exceptions"]] == [("north01","source"),("south01","locked")]
# Editing something else keeps the exception.
save(name="north01",category="Virtual machine",ref=north,reason="Watches the sky"); assert value(north)["own"]["source"] == GATE
own(north,"usual"); own(south,"usual"); assert value(north)["value"] == "192.0.2.1" and value(south)["value"] == "192.0.2.99" and "own" not in value(north)
own(north,"usual",422)

# Back to the usual order. Everything that was said is still there.
order("Virtual machine"); order("Compute"); order("Compute",code=422)
v = value(north); assert v["value"] is None and len(v["facts"]) == 3 and v["rule"] == "", v

# Only administrators change it, and what makes no sense is refused.
order("Virtual machine",GATE,code=403,by="reader"); own(north,"locked",403,by="reader")
for names,out in (((GATE,GATE),()),((GATE,),(GATE,)),(("Telescope",),()),((GATE,),("Manual",)),((),(GATE,))): order("Virtual machine",*names,out=out,code=422)
order("Nothing",GATE,code=422); order("Virtual machine",GATE,field="never-used",code=422)
own(north,"source",422,source="Proxmox"); own(north,"source",422,source=GATE,reason=" "); own(north,"locked",422); own("nobody","locked",422)
call("POST","/inventory/sources/order",dict(revision=0,category="Host",field="address",order=[GATE],out=[]),409)
# An assistant reads the exception too.
own(north,"source",source=GATE)
from agent_read import item
with connect() as db:
    fact = next(f for f in item(db,tenant,north)["facts"] if f["name"] == "address")
assert fact["value"] == "192.0.2.101" and "another source" in fact["exception"] and fact["shown_from"] == GATE, fact
own(north,"usual")
# The first in the order says two different things itself: nothing is chosen, and it is an open question.
said(north,names=(GATE,dict(address="192.0.2.150"))); order("Virtual machine",GATE,WATCH)
v = value(north); assert v["value"] is None and v["conflict"] and not v["decided"], v
# A class got another name. What was stored under the earlier one counts as before: the CI, its order of sources, and the class of a rule.
from core.inventory import digest
old = uuid4().hex
with connect() as db:
    user = SimpleNamespace(subject="guide",tenant=tenant)
    write(db,user,"item",old,dict(name="Sky album",category="Software instance",place="",reason="Shows pictures",fields={}))
    write(db,user,"policy",digest(["Software instance","version"]),dict(category="Software instance",name="version",target=GATE,order=[GATE,WATCH],out=[],reason=""))
    db.commit()
now = state(); assert now["item"][old]["category"] == "Application instance" and "Software instance" not in now["class"] and "Software instance" not in json.dumps(now)
assert next(f for f in allof("Application instance")["fields"] if f["field"] == "version")["order"][:2] == [GATE,WATCH]
order("Application instance",WATCH,GATE,field="version")
assert next(f for f in allof("Application instance")["fields"] if f["field"] == "version")["order"][:2] == [WATCH,GATE], "the newer order counts"
print("PASS ranks")
