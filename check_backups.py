"""An invented observatory knows which copies exist, and which single failure would take all of them."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}))
import agent_read
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"
today = date.today()


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**values)).get("ref")


def item(name, category="Virtual machine", place=""):
    return save("item",name=name,category=category,place=place)


def link(a, name, b):
    save("relation",subject=a,name=name,target=b)


dome, harbour = save("place",name="Dome",parent=""), save("place",name="Harbour house",parent="")
club, box, away = item("Club server","Host",dome), item("Storage box","Storage system",dome), item("Harbour copy","Storage system",harbour)
controller, clock = item("Dome controller",place=dome), item("Star clock")
server, share = item("Backup server",place=dome), item("Club share",place=dome)
software = item("Dome software","Application instance")
for guest in (controller,clock):
    link(guest,"runs on",club)
link(software,"runs on",controller); link(server,"runs on",box); link(share,"runs on",box)
switch = item("Switch","Network device")
for x in (club,box,away):
    link(x,"depends on",switch)


def plan(code=200, by="chair", **v):
    return call("POST","/backups",dict(dict(what="machine",hours=24,reason="Set up by the club"),**v),code,by).get("record")


def look(ref, by="chair"):
    return call("GET","/backups/item/"+ref,by=by)


def says(ref):
    return " ".join(s["text"] for s in look(ref)["said"])


# Nothing is known yet, and the machines on one host are one decision.
page = call("GET","/backups",by="Altair"); assert not page["manager"] and page["plans"] == []
assert {controller,clock} == set(next(g["items"] for g in page["without"] if g["host"] == club)) and look(controller)["status"] == "gap"
assert look(switch)["copies"] == [] and look(switch)["status"] == "not needed" and switch not in {i["item"] for i in page["items"]}
plan(403,"Robin",target=controller,store=server); plan(422,target=controller,store="none"); plan(422,target=controller,store=controller); plan(422,target=club,group=True,store=server,exceptions=[dict(item=server,reason="x")])
plan(422,target=controller,store=server,article=str(uuid4())); plan(422,target=controller,store=server,hours=0); plan(422,target=controller,store=server,reason=" ")

# One plan for everything on the host. A new machine is covered by itself, an exception needs a reason.
plan(422,target=club,group=True,store=server,exceptions=[dict(item=clock,reason="")])
nightly = plan(target=club,group=True,store=server,exceptions=[dict(item=clock,reason="Made new in a minute")]); plan(409,target=club,group=True,store=server)
assert look(controller)["status"] == "planned" and look(clock)["status"] == "gap"
lamp = item("Lamp"); link(lamp,"runs on",club); assert look(lamp)["copies"][0]["name"] == "Backup server"
before = call("GET","/inventory")["revision"]

# The example of the story: three copies, and the storage box as the weak point.
export = plan(target=software,store=share,what="export"); weekly = plan(target=server,store=away,hours=168); files = plan(target=share,store=server,what="files",keep_days=30)
seen = look(software); assert {(c["what"],c["name"]) for c in seen["copies"]} >= {("Its own export","Club share"),("Whole machine","Backup server"),("Whole machine","Harbour copy")}
assert next(c for c in seen["copies"] if c["name"] == "Backup server" and c["what"] == "Whole machine")["inside"] == "Dome controller"
assert next(c for c in seen["copies"] if c["name"] == "Harbour copy" and c["what"] == "Whole machine")["old"] == "8 days", "a day plus a week"
assert "Storage box. If it fails, only Harbour copy is left." in says(software) and seen["independent"] == 2 and "same place" not in says(software)
# The share moves to a box of its own: the warning goes without touching a plan.
other = item("Second box","Storage system",dome); save("relation",subject=share,name="runs on",target=box,action="undo"); link(share,"runs on",other)
assert "If it fails, only" not in says(software) and look(software)["independent"] == 3 and call("GET","/inventory")["revision"] > before

# A copy on the same host never counts, and a circle is said.
local = plan(target=lamp,store=controller,what="files"); assert "One failure" not in says(lamp)
disk = item("Local disk"); link(disk,"runs on",club); only = item("Notebook"); link(only,"runs on",club)
call("POST","/backups",dict(record=nightly,revision=1,target=club,group=True,store=server,what="machine",hours=24,reason="Fewer",exceptions=[dict(item=i,reason="Not needed") for i in (clock,disk,only)]))
plan(target=only,store=disk,what="files"); assert look(only)["status"] == "weak" and "One failure takes everything" in says(only) and look(only)["independent"] == 0
a, b = item("Share A","Storage system"), item("Share B","Storage system"); plan(target=a,store=b,what="files"); plan(target=b,store=a,what="files"); assert "circle" in says(a) and len(look(a)["copies"]) == 1
short = item("Short share","Storage system"); plan(target=short,store=a,what="files",keep_days=1); call("POST","/backups",dict(record=next(p["record"] for p in call("GET","/backups")["plans"] if p["target"] == a),revision=1,target=a,store=b,what="files",hours=24*14,reason="Slower"))
assert "never taken along" in says(short)
assert "exists only on the CI itself" in (plan(target=clock,store=away,key="only here") and says(clock))

# One rule for many plans. Changing it changes what follows it, after a look at the plans, and it cannot vanish under them.
def rule(code=200, by="chair", **v):
    return call("POST","/backups/rules",dict(dict(name="Every night",hours=24,keep_days=30,test_months=0,reason="Agreed"),**v),code,by).get("record")
shed, attic = item("Shed box","Storage system"), item("Attic box","Storage system")
rule(403,"Robin"); rule(422,hours=0); rule(422,name=" "); night = rule(); rule(409,name="every NIGHT"); rule(409,record=night,revision=4); rule(409,record=weekly,revision=1)
plan(422,target=shed,store=away,rule=str(uuid4())); plan(422,target=shed,store=away,rule=weekly)
first, second = (plan(target=x,store=away,what="files",hours=1,rule=night) for x in (shed,attic))
at = lambda key:next(p for p in call("GET","/backups")["plans"] if p["record"] == key)
assert (at(first)["hours"],at(first)["keep_days"],at(first)["rule_name"]) == (24,30,"Every night") and "rule_name" not in at(files)
listed = next(r for r in call("GET","/backups")["rules"] if r["record"] == night); assert {p["record"] for p in listed["plans"]} == {first,second}
rule(409,record=night,revision=1,hours=168,seen=[first]); assert at(first)["hours"] == 24
rule(record=night,revision=1,name="Every week",hours=168,seen=[first,second]); assert at(second)["hours"] == 168 and look(shed)["copies"][0]["old"] == "7 days" and at(files)["hours"] == 24
rule(422,record=night,revision=2,active=False,seen=[first,second]); spare = rule(name="Spare"); rule(record=spare,revision=1,name="Spare",active=False)
assert [r["name"] for r in call("GET","/backups")["rules"]] == ["Every week"]; plan(422,target=shed,store=server,rule=spare)

# On purpose none needs a reason and looks different from a gap.
cache = item("Star cache"); assert look(cache)["status"] == "gap"
save("item",action="care",ref=cache,name="",category="",care=dict(use="",unique=False,exceptions=dict(backup=dict(value="no",reason="Filled again by itself"))))
assert look(cache)["status"] == "on purpose" and "Filled again" in says(cache) and cache not in {i for g in call("GET","/backups")["without"] for i in g["items"]}

# A plan proves nothing. A person who brought a copy back does, and a failed try is a weakness.
def tested(code=200, by="Robin", **v):
    return call("POST","/backups/tested",dict(dict(record=nightly,item=controller,tested_on=str(today),worked=True),**v),code,by)
assert "nobody has tried" in says(controller); tested(403,"Altair"); tested(422,item=clock); tested(422,tested_on=str(today+timedelta(days=1))); tested(422,worked=False)
tested(minutes=20); assert look(controller)["status"] == "proven" and look(controller)["last"]["minutes"] == 20
tested(worked=False,note="Disk was full"); assert look(controller)["status"] == "weak" and "failed" in says(controller); tested()
# The reminder is one task, and it is gone after a test.
call("POST","/backups",dict(record=weekly,revision=1,target=server,store=away,what="machine",hours=168,test_months=6,reason="Test it"))
def reminders():
    return [t for t in call("GET","/tasks")["tasks"] if t["kind"] == "restore"]
assert reminders() == []
with connect() as db:
    db.execute("""INSERT INTO backup_revision(tenant,record,revision,body,reason,actor,recorded_at) SELECT tenant,record,3,body,reason,actor,now()-interval '7 months' FROM backup_revision WHERE tenant=%s AND record=%s AND revision=2""",(tenant,weekly))
due, = reminders(); assert due["record"] == weekly and due["overdue"] and "Nobody has tried" in due["ask"]
tested(record=weekly,item=server); assert reminders() == []

# An agent reads the same, no record changed, and a plan can end.
with connect() as db:
    told = agent_read.item(db,tenant,software)["copies"]; assert told["should_have_one"] and {c["stored_in"]["id"] for c in told["copies"]} == {share,server,away} and "promise" in told["note"]
call("POST","/backups",dict(record=export,revision=1,target=software,store=share,what="export",hours=24,reason="Not made any more",active=False)); assert share not in {c["store"] for c in look(software)["copies"] if c["what"] == "Its own export"}
save("item",action="life",ref=away,life="retired",anyway=True,name="",category=""); assert away not in {c["store"] for c in look(software)["copies"]}
assert call("GET",f"/inventory/impact/{server}")["affected"] == [], "a backup never stops what it protects"
print("PASS copies are followed to their place, and one failure that takes all of them is named")
