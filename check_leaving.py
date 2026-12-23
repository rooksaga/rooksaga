"""An invented star club ends an old booking site, puts a camera computer to rest and finds what does not fit."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Altair="reader").items()}))
import agent_read
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"
soon = str(date.today()+timedelta(days=60))


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, code=200, **values):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**values),code).get("ref")


def item(name, category="Virtual machine", **fields):
    return save("item",name=name,category=category,fields=fields)


def link(a, name, b, **more):
    return save("relation",subject=a,name=name,target=b,**more)


def life(ref, state, code=200, **more):
    return save("item",code,action="life",ref=ref,life=state,**(dict(until=soon,party=vega) if state in ("phasing-out","dormant","archived") else {})|more)


def care(ref, use, **exceptions):
    save("item",action="care",ref=ref,care=dict(use=use,unique=False,exceptions=exceptions))


def seen(ref):
    return call("GET","/inventory")["item"][ref]


def leaving(ref):
    return call("GET","/inventory/leaving/"+ref,by="Altair")


def open_points(ref):
    return [p["text"] for p in leaving(ref)["points"]]


def warned(ref):
    return [w["text"] for w in seen(ref)["warnings"]]


vega = call("POST","/directory",dict(kind="user",name="Vega"))["id"]
dome, booking, old, trial = item("Dome host","Host",memory_bytes=16*2**30), item("Booking","Business service"), item("Old booking site",memory_bytes=8*2**30), item("Trial site")
check, route, store = item("Booking check","Technical service"), item("Booking address","Proxy route"), item("Harbour copy","Storage system")
runs = link(old,"runs on",dome); watch = link(check,"monitors",old); way = link(route,"routes to",old); needs = link(booking,"depends on",old)

# Phasing out keeps it running, with a day and a person.
save("item",422,action="life",ref=old,life="phasing-out",until="",party=vega); life(old,"phasing-out")
plan = {p["part"]:p["value"] for p in seen(old)["plan"]}; assert plan == dict(runs="yes",updates="security",monitored="yes",backup="yes")
assert any("will end" in w for w in warned(booking)) and list(call("GET","/inventory")["care"]["states"])[2] == "phasing-out"

# It cannot be retired while something still uses or watches it. Each point goes by itself.
assert open_points(old) == ["Booking still depends on it.","Booking address still routes to it.","Booking check still monitors it."]
life(old,"retired",422); before = seen(old)["revision"]
copy = call("POST","/backups",dict(target=old,store=store,what="machine",hours=24,reason="Set up"))["record"]; assert any("backup plan" in t for t in open_points(old))
for subject,name in ((booking,"depends on"),(route,"routes to")):
    link(subject,name,old,action="undo")
assert open_points(old)[0] == "Booking check still monitors it." and len(open_points(old)) == 2 and seen(old)["revision"] == before

# Archived needs a copy somewhere else that somebody brought back, and that stays long enough.
life(old,"archived",422); call("POST","/backups/tested",dict(record=copy,item=old,tested_on=str(date.today()),worked=True)); life(old,"archived")
assert {p["part"]:p["value"] for p in seen(old)["plan"]}["backup"] == "yes"
call("POST","/backups",dict(record=copy,revision=1,target=old,store=store,what="machine",hours=24,keep_days=30,reason="Shorter")); life(old,"archived",422,reason="Longer")
# On purpose is accepted, and what was open stays readable.
life(old,"retired",anyway=True,reason="The check is reused"); left = seen(old)["life"]["left"]; assert len(left) == 2 and "Booking check still monitors it." in left
assert leaving(old)["points"] == [] and open_points(trial) == []; life(trial,"retired"); assert "left" not in seen(trial)["life"]; life(trial,"active")

# At rest is no fault, but what needs it is told. Coming back is a short list of what is really wrong.
camera, album, lens = item("Star camera computer",address="192.0.2.7",memory_bytes=8*2**30), item("Photo archive",memory_bytes=12*2**30), item("Lens computer",address="192.0.2.7")
link(camera,"runs on",dome); link(album,"runs on",dome); link(booking,"depends on",camera); life(camera,"dormant"); assert warned(camera) == []
assert any("switched off on purpose" in w for w in warned(booking)); assert any(r["what"] == "care" and r["name"] == "Booking" for r in call("GET","/overview?view=everything")["attention"]["rows"])
back = " ".join(leaving(camera)["back"]); assert "rested since" in back and "Lens computer uses its address now." in back and "Dome host may not have enough memory" in back
from datetime import datetime, timedelta, timezone
hour = lambda n:(datetime.now(timezone.utc)+timedelta(hours=n)).isoformat()
work = call("POST","/planned",dict(starts=hour(-1),ends=hour(1),why="New fan",items=[dome])); assert any("Somebody works on Dome host" in w for w in warned(album)) and seen(dome).get("life",{}).get("state","active") == "active"
call("POST",f"/planned/{work['record']}/stop",dict(revision=1)); life(camera,"active"); assert warned(booking) == [] and leaving(camera)["back"] == []

# Production that relies on a trial is a mistake on one of the two sides. Without a stated use nobody is warned.
link(booking,"depends on",trial); care(trial,"development"); assert warned(booking) == []
care(booking,"production"); assert any("marked as development" in w for w in warned(booking)) and any("used in production and needs it" in w for w in warned(trial))
# No check is a gap for production only, and only where monitoring exists.
care(album,"production"); assert warned(album) == []; link(check,"monitors",lens)
assert warned(album) == ["It is used in production, but no monitoring watches it."] and not any("monitoring" in w for w in warned(trial)+warned(lens))
care(album,"production",monitored=dict(value="no",reason="Seen every evening")); assert warned(album) == []
with connect() as db:
    told = agent_read.item(db,tenant,booking); assert any("marked as development" in w for w in told["does_not_fit"])
call("GET","/inventory/leaving/none",code=404); life(old,"active"); assert "left" not in seen(old)["life"]

# Which machines one kind of source knows and another does not. Unknown everywhere says nothing.
import compared
def C(name,**v): return dict(dict(name=name,category="Host",place=None),**v)
state = dict(item=dict(a=C("Both"),b=C("Only machine",care=dict(use="development")),c=C("Only plan"),d=C("Gone",life=dict(state="retired")),e=dict(name="Booking",category="Service",place=None)),relation={},
             link={"1":dict(target="a"),"2":dict(target="a"),"3":dict(target="b"),"4":dict(target="c"),"5":dict(target="d"),"6":dict()},
             source={"1":dict(source="ansible_hosts"),"2":dict(source="pve_qemu"),"3":dict(source="pve_qemu"),"4":dict(source="ansible_hosts"),"5":dict(source="pve_qemu"),"6":dict(source="hosts")},
             **{"class":{"Compute":dict(name="Compute",parent=""),"Host":dict(name="Host",parent="Compute"),"Service":dict(name="Service",parent="")}})
found = {p["what"]:[r["name"] for r in p["rows"]] for p in compared.compare(state,True,[dict(name="New one",ref="r9")])}
assert found == dict(unmanaged=["Only machine"],only=["Only plan","New one"]), found
assert compared.compare(state,False) == [] and compared.compare(dict(state,link={}),True) == []
state["link"]["6"] = dict(target="a"); assert {p["what"]:[r["name"] for r in p["rows"]] for p in compared.compare(state,False)} == dict(unwatched=["Only plan","Only machine"])
call("GET","/inventory/compared",code=403,by="Altair"); assert call("GET","/inventory/compared")["parts"][0]["what"] == "unwatched"
print("PASS what is open stands against retiring, a copy has to be proven before archiving, and what does not fit is said")
