"""An invented observatory makes backup a service: one question, two offerings, three steps of proof, and what is left if the dome is lost."""
from datetime import date, datetime, timedelta, timezone
import json
import os
import tempfile
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,PROXMOXBACKUP_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("Mira","editor"),("Robin","reviewer"),("visitor","reader"))}))
from api import app, connect
import agent_read
import backups
from apps import proxmoxbackup
from core.inventory import resolve, snapshot
from offerings import Kept

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**values)).get("ref")


def link(a, name, b):
    save("relation",subject=a,name=name,target=b)


land = save("place",name="Skyland",category="Country"); dome = save("place",name="Dome",category="Site",parent=land); harbour = save("place",name="Harbour house",category="Site",parent=land); cellar = save("place",name="Cellar",category="Room",parent=dome)
host = save("item",name="Dome host",category="Host",place=dome); store = save("item",name="Dome store",category="Storage system",place=cellar); far = save("item",name="Harbour store",category="Storage system",place=harbour)
gallery, archive, lab = (save("item",name=n,category="Virtual machine") for n in ("Gallery","Archive","Lab"))
for m in (gallery,archive,lab): link(m,"runs on",host)
backup, mail = save("item",name="Backup",category="Technical service"), save("item",name="Night mail",category="Business service")
left = lambda service="",by="guide":call("GET","/backups/left"+(f"?service={service}" if service else ""),by=by)
of = lambda name,d=None:next(r for r in (d or left())["lines"] if any(i["name"] == name for i in r["items"]))
status = lambda name,kind:next((p["status"] for p in of(name)["promises"] if p["kind"] == kind),None)
fate = lambda name,case:of(name)["fates"][case]["kind"]
answer = lambda item,said,**more:call("POST","/backups/answer",dict(items=[item],answer=said,**more))

# Nobody said which service keeps copies. The page shows what it would say with the suggestion, and nobody gets a task.
d = left(); assert d["suggested"] and [o["name"] for o in d["offers"]] == ["Survives a broken device","Survives fire or theft"] and call("GET","/backups/keeps")["services"] == []
assert [({x["name"] for x in i["items"]},i["name"]) for i in d["open"]] == [({"Gallery","Archive","Lab","Dome store","Harbour store"},"5 machines without a service")] and not d["spare"]
assert d["counts"] == dict(all=5,promised=0,kept=0,seen=0,copies=0,tasks=0) and all(r["status"] == "open" and r["offering"] is None and not r["promises"] for r in d["lines"]), d["counts"]
work = lambda:[t for t in call("GET","/tasks")["tasks"] if t["key"].startswith("copied:promise:")]
assert not work()
# The switch works on any service, and only a service has it.
call("POST","/backups/keeps",dict(service=backup,on=True),code=403,by="visitor"); call("POST","/backups/keeps",dict(service=host,on=True),code=422); call("POST","/backups/keeps",dict(service=backup,on=True))
d = left(); standard, away = d["offers"]; assert not d["suggested"] and standard["service"] == backup and call("GET","/backups/keeps",by="visitor") == dict(manager=False,services=[dict(item=backup,name="Backup")])
assert len(standard["words"]) == 2 and len(away["words"]) == 4 and away["restored"] is None
# An editor keeps the records, but what a service promises stays with administrators, and no button says otherwise.
assert not left(by="Mira")["manager"] and not call("GET","/backups",by="Mira")["manager"] and not call("GET","/backups/promises/"+gallery,by="Mira")["manager"] and left(by="Mira")["can_look"]
call("POST","/backups/keeps",dict(service=backup,on=False),code=403,by="Mira")
print("switch ok")

# A pool is recorded in one step and is a part of its device. The same one twice is refused.
fast = call("POST","/backups/pool",dict(device=store,name="Fast pool",may_fail=0,monitored_as="/fast"))["item"]; big = call("POST","/backups/pool",dict(device=store,name="Big pool",may_fail=1))["item"]
call("POST","/backups/pool",dict(device=store,name="Other name",monitored_as="/fast"),code=409); call("POST","/backups/pool",dict(device=backup,name="No device"),code=422); call("POST","/backups/pool",dict(device=store,name="Third"),code=403,by="visitor")
photos = save("item",name="Star photos",category="Data set"); link(photos,"stored on",fast)
inv = call("GET","/inventory"); assert inv["item"][photos]["place"] == cellar and inv["item"][fast]["fields"]["disks_may_fail"] == 0
pools = {p["name"]:p for p in left()["pools"]}; assert pools["Fast pool"]["may_fail"] == 0 and pools["Big pool"]["on_name"] == "Dome store" and pools["Fast pool"]["seen"] == "/fast"

# The photos can never be replaced. A copy on another pool of the same device is no copy on another device.
answer(photos,"never")
call("POST","/backups/answer",dict(items=[photos],answer="never"),code=403,by="visitor")
assert of("Star photos")["offering"] == away["record"] and status("Star photos","device") == "broken"
copy = lambda target,to,**more:call("POST","/backups/copy",dict(dict(target=target,store=to,hours=24),**more))["record"]
near = copy(fast,big); assert status("Star photos","device") == "broken" and "falls together" in next(p["says"] for p in of("Star photos")["promises"] if p["kind"] == "device")
assert of("Star photos")["way"]["near"]["together"] and of("Star photos")["way"]["far_missing"] and fate("Star photos","own") == "lost" and fate("Star photos","file") == "maybe"
assert not any(i["name"] == "Fast pool" for r in left()["lines"] for i in r["items"])     # the data on it stands there, not the pool
# Another copy goes to the harbour. Somebody wrote it down, so nothing says "kept" before somebody looked.
there = copy(photos,far,versions="yes"); assert [status("Star photos",k) for k in ("device","place","hours")] == ["unknown"]*3 and fate("Star photos","place") == "maybe"
call("POST","/backups/looked",dict(record=there,revision=1,looked_on=str(date.today())),code=403,by="visitor"); call("POST","/backups/looked",dict(record=there,revision=1,looked_on=str(date.today()+timedelta(days=2))),code=422)
call("POST","/backups/looked",dict(record=there,revision=1,looked_on=str(date.today())),by="Robin"); assert [status("Star photos",k) for k in ("device","place","hours")] == ["kept"]*3 and [fate("Star photos",c) for c in ("file","own","shared","place")] == ["back"]*4
# Changing how often keeps the day, another place does not. After the promised time nobody can say again.
call("POST","/backups/copy",dict(record=there,revision=2,target=photos,store=far,hours=168,versions="no")); assert status("Star photos","place") == "kept" and fate("Star photos","file") == "maybe"
call("POST","/backups/looked",dict(record=there,revision=3,looked_on=str(date.today()-timedelta(days=4)))); assert [status("Star photos",k) for k in ("device","place","hours")] == ["unknown"]*3
print("photos ok")

# A backup server holds copies of the machines. It runs on the store in the dome.
proxmoxbackup.save_key(dict(cluster="dome",endpoint="https://192.0.2.50:8007",token="reader@pbs!inventory",secret=uuid4().hex,ca=""))
now = datetime.now(timezone.utc)


def held(server, age=2, asked=0, first=40, names=("Gallery","Archive","Lab"), checked=True, sound=True):
    at = lambda hours:(now-timedelta(hours=hours)).isoformat()
    rows = [dict(copy=n,store="vault",guest_type="qemu",number="",name=n,last=at(age),first=at(first*24),count=5,every=24,checked=dict(worked=sound,copy=at(age if checked is True else checked)) if checked else None) for n in names]
    with connect() as db:
        db.execute("INSERT INTO copy_seen(tenant,source,connection,copies,read_at,asked_at) VALUES (%s,'proxmoxbackup','dome',%s,%s,now()) ON CONFLICT (tenant,source,connection) DO UPDATE SET copies=EXCLUDED.copies,read_at=EXCLUDED.read_at",(tenant,Jsonb(rows),now-timedelta(hours=asked)))
        db.execute("INSERT INTO copy_choice(tenant,source,connection,copy,item,actor) VALUES (%s,'proxmoxbackup','dome','',%s,'basic:guide')",(tenant,server))


with connect() as db:
    db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings,connection) VALUES (%s,'proxmoxbackup','basic:guide','connect',true,true,'{}','dome')",(tenant,))
# Nobody answered, so nothing is promised, whatever a tool holds. Nothing says "kept", and nobody gets a task.
held(store,checked=None); line, card = of("Gallery"), call("GET","/backups/promises/"+gallery)
assert line["status"] == "open" and line["name"] == "3 machines" and not card["offering"] and not card["answered"] and card["promises"] == [] and not [t for t in work() if "Gallery" in t["ask"]]
# The card answers first: what the copy survives, and that everything is in the dome.
assert [v["text"] for v in card["verdict"]] == ["Should be safe if this machine breaks","Not safe from fire or theft"] and card["verdict"][1]["why"] == "Every copy is in the same place." and card["notes"] == [], card["verdict"]
assert [(x["id"],x["done"]) for x in card["steps"]] == [("seen",True),("checked",False),("restored",False)]
# Seen is not kept. Checked is, for a while. A damaged copy keeps nothing.
for m in (gallery,archive,lab): answer(m,"work")
assert of("Gallery")["status"] == "seen" and status("Gallery","device") == status("Gallery","hours") == "seen"; o = left()["offers"][0]; assert (o["count"],o["kept"],o["seen"]) == (3,0,3)
held(store,checked=24*60); assert status("Gallery","device") == "seen"
held(store,sound=False); assert status("Gallery","device") == "broken" and call("GET","/backups/promises/"+gallery)["verdict"][0]["kind"] == "bad" and not [t for t in work() if t["key"].endswith(":device")]
held(store,checked=24*8); assert status("Gallery","device") == "kept" and call("GET","/backups/promises/"+gallery)["verdict"][0]["text"] == "Safe if this machine breaks"
held(store)
line = of("Gallery"); assert line["name"] == "3 machines" and line["status"] == "kept" and {p["kind"]:p["who"] for p in line["promises"]} == dict(device="A tool",hours="A tool")
# One question decides: accepted for the one, against the promise for the other.
call("POST","/backups/looked",dict(record=there,revision=4,looked_on=str(date.today())))
head = lambda:next(c["headline"] for c in left()["cases"] if c["id"] == "place"); assert "only what may be lost is lost" in head(), head()
answer(archive,"never"); assert fate("Gallery","place") == "fair" and fate("Archive","place") == "lost" and fate("Archive","own") == "back"
assert head().startswith("If Dome is lost, Archive is lost, against the promise") or "Archive and" in head(), head()
# The most important thing on a machine decides for the machine.
book = save("item",name="Night book",category="Application instance"); link(book,"runs on",lab); answer(book,"never"); assert call("GET","/backups/promises/"+lab)["heard"]["more"] and of("Lab")["offering"] == standard["record"]; answer(lab,""); d = left(); assert next(i for i in of("Lab",d)["items"] if i["name"] == "Lab")["because"] == "Night book" and of("Lab",d)["offering"] == away["record"]
card = call("GET","/backups/promises/"+book,by="visitor"); assert card["inside"]["name"] == "Lab" and not card["manager"]
answer(book,"work"); answer(lab,"again",reason="It is built again in ten minutes"); assert not [v for v in call("GET","/backups/promises/"+lab)["verdict"] if v["kind"]]; d = left(); assert any(s["name"] == "Lab" and "ten minutes" in s["says"] for s in d["spare"]) or of("Lab",d)["offering"] == standard["record"]
# The tool was not asked for days: nobody can say. It was asked and holds only an old copy: not kept.
held(store,age=24*20,asked=24*19); assert status("Gallery","hours") == "unknown"
held(store,age=24*20); assert status("Gallery","hours") == "broken" and fate("Gallery","own") == "back"
held(store); print("machines ok")

# The service says itself how it is. If no backup works, it does not work, and the machines go on.
now_ = lambda ref:call("GET","/inventory/live/"+ref)["work"]
assert now_(backup)["state"] == "working" and now_(gallery) is None and now_(mail) is None and call("GET","/live/states")["states"][backup]["state"] == "working"
held(store,age=24*20); assert now_(backup)["says"] == "Does not work" and call("GET","/inventory/concluded/"+backup)["state"] == "problem" and call("GET","/live/states")["states"].get(gallery,{}).get("state") != "problem"
held(store,asked=24*19); assert now_(backup)["state"] == "unknown"
held(store); note = call("GET",f"/inventory/layers/{backup}?way=affects")["note"]; assert note.startswith("If it stops, nothing else stops working.") and "no new copies" in note, note
assert "No confirmed link" in call("GET",f"/inventory/layers/{mail}?way=affects")["note"]
print("service ok")

# How long old versions stay, and an offering that promises nothing.
body = lambda o,**more:dict({k:o[k] for k in ("record","revision","service","name","suits","hours","device","place","days","months")},**more)
call("POST","/backups/offering",body(standard,days=30)); assert status("Gallery","days") == "kept"
held(store,first=3); assert status("Gallery","days") == "waiting" and of("Gallery")["status"] == "kept"; held(store)
call("POST","/backups/offering",body(standard,days=30),code=409); standard = left()["offers"][0]
call("POST","/backups/offering",body(standard,hours=None,device=False,days=None),code=422); call("POST","/backups/offering",body(standard),code=403,by="visitor")
call("POST","/backups/offering",body(standard,device=False,days=None)); standard = left()["offers"][0]; assert status("Gallery","device") is None and len(standard["words"]) == 1
call("POST","/backups/offering",body(standard,device=True)); call("POST","/backups/offering",body(standard,record=None,revision=0),code=409)

# Three machines with the same broken promise are one task. What was accepted makes none.
for m in (gallery,archive,lab): answer(m,"never")
mine = [t for t in work() if t["key"].endswith(":place")]; assert len(mine) == 1 and all(n in mine[0]["ask"] for n in ("Gallery","Archive","Lab")) and "Star photos" not in mine[0]["ask"], mine
assert [t["title"] for t in work() if t["key"].endswith(":months")] == ["Try to bring something back"]
call("POST","/backups/accept",dict(items=[gallery,archive],promise="place",reason="A second store costs too much"),code=403,by="visitor")
call("POST","/backups/accept",dict(items=[gallery,archive],promise="place",reason="A second store costs too much")); assert status("Gallery","place") == "accepted" and of("Gallery")["status"] == "kept" and fate("Gallery","place") == "fair"
mine = [t for t in work() if t["key"].endswith(":place")]; assert len(mine) == 1 and "Gallery" not in mine[0]["ask"] and "Lab" in mine[0]["ask"]
call("POST","/backups/accept",dict(items=[lab],promise="place",reason="Too much work")); assert not [t for t in work() if t["key"].endswith(":place")]
call("POST","/backups/accept",dict(items=[gallery],promise="place")); assert status("Gallery","place") == "broken"
call("POST","/backups/tested",dict(item=gallery,tested_on=str(date.today()),worked=True,minutes=12)); assert not work()[1:] and left()["offers"][1]["restored"]["status"] == "kept"
print("tasks ok")

# A second service keeps copies too. Each page shows its own, and an offering can be chosen by hand.
call("POST","/backups/keeps",dict(service=mail,on=True)); d = left(mail); assert d["lines"] == [] and len(d["offers"]) == 2 and not d["main"] and left(backup)["main"]
call("POST","/backups/choose",dict(item=gallery,offering=d["offers"][0]["record"])); assert [i["name"] for r in left(mail)["lines"] for i in r["items"]] == ["Gallery"] and call("GET","/backups/promises/"+gallery)["chosen"]
call("POST","/backups/choose",dict(item=gallery,offering=str(uuid4())),code=422); call("POST","/backups/choose",dict(item=gallery)); assert left(mail)["lines"] == []
# Off puts the offerings away, on brings them back as they were.
call("POST","/backups/keeps",dict(service=mail,on=False)); call("POST","/backups/keeps",dict(service=backup,on=False)); d = left(); assert d["suggested"] and not work() and d["counts"]["promised"] and d["counts"]["tasks"] == len([1 for o in d["offers"] for r in d["lines"] if r["offering"] == o["record"] and any(p["kind"] == "place" and p["status"] == "broken" for p in r["promises"])][:1]), d["counts"]
call("POST","/backups/keeps",dict(service=backup,on=True)); d = left(); assert [o["name"] for o in d["offers"]] == ["Survives a broken device","Survives fire or theft"] and d["offers"][0]["record"] == standard["record"]
# A name that somebody gave stays, also after the switch.
call("POST","/backups/offering",body(d["offers"][0],name="Standard")); call("POST","/backups/keeps",dict(service=backup,on=False)); call("POST","/backups/keeps",dict(service=backup,on=True)); d = left(); assert "Standard" in [o["name"] for o in d["offers"]]
call("POST","/backups/offering",body(next(o for o in d["offers"] if o["name"] == "Standard"),name="Survives a broken device")); d = left()
# The last offering stays as long as the switch is on.
call("POST","/backups/offering",body(d["offers"][1],active=False)); call("POST","/backups/offering",body(d["offers"][0],active=False),code=422)

# Two providers outside are not known to be apart, and a store without a location says nothing.
with connect() as db:
    state = snapshot(db,tenant); resolve(state); k = Kept(db,tenant,backups.Backups(db,tenant,state))
    assert k.site(photos) == dome and k.same_place(photos,store) is True and k.same_place(photos,far) is False
    said = agent_read.offerings.for_agent(db,tenant,state,gallery) if hasattr(agent_read,"offerings") else __import__("offerings").for_agent(db,tenant,state,gallery)
    assert said["protected_by"]["offering"] == "Survives a broken device" and said["if_gone_for_good"] == "It can never be replaced" and {p["status"] for p in said["promises"]} == {"kept"} and [x["done"] for x in said["how_far_the_proof_goes"]] == [True,True,True]
# What has a copy does not depend on the service: nothing stops with it.
assert call("GET","/inventory/impact/"+backup)["affected"] == [] and photos in {a["item"] for a in call("GET","/inventory/impact/"+fast)["affected"]}
# One answer for a service counts for the machines and the data behind it. It ends at the next service and before the host.
pictures, sign = save("item",name="Picture gallery",category="Business service"), save("item",name="Night sign-in",category="Technical service")
album, base, door = (save("item",name=n,category="Application instance") for n in ("Sky Album","Sky base","Night door"))
shown, rows, lock = (save("item",name=n,category="Virtual machine") for n in ("Album box","Base box","Lock box")); nights = save("item",name="Night pictures",category="Data set")
for m in (shown,rows,lock): link(m,"runs on",host)
for x,name,y in ((pictures,"depends on",album),(album,"runs on",shown),(album,"depends on",base),(base,"runs on",rows),(album,"depends on",nights),(nights,"stored on",store),(pictures,"depends on",sign),(sign,"depends on",door),(door,"runs on",lock)): link(x,name,y)
card, asks = lambda ref,by="guide":call("GET","/backups/promises/"+ref,by=by), lambda:{x["name"]:q["covers"] for q in left()["open"] for x in q["items"]}
assert asks()["Picture gallery"] == ["Album box","Base box","Night pictures"] and asks()["Night sign-in"] == ["Lock box"] and not {"Album box","Base box","Lock box","Night pictures","Dome host"} & set(asks()), asks()
assert {b["name"] for b in card(pictures)["behind"]} == {"Album box","Base box","Night pictures","Sky Album","Sky base"} and card(pictures)["ask"] and not card(pictures)["offering"]
call("POST","/backups/answer",dict(items=[pictures],answer="never"),code=403,by="visitor"); answer(pictures,"never")
if not any(o["suits"] == "never" for o in left()["offers"]): call("POST","/backups/offering",dict(record=None,revision=0,service=backup,name="Survives fire or theft",suits="never",hours=24,device=True,place=True,days=None,months=12))
for ref in (shown,rows,nights): c = card(ref,"visitor"); assert c["because"] == "Picture gallery" and c["level"] == "never" and c["answer"] == "" and c["offering"]["name"] == "Survives fire or theft", c
d = left(); assert not [r for r in d["lines"] for i in r["items"] if i["name"] == "Picture gallery"] and "Picture gallery" not in {x["name"] for x in d["spare"]} and "copy" not in {g["what"] for g in call("GET","/inventory/missing/"+pictures)}
assert not card(host)["answered"] and not card(sign)["answered"] and not card(lock)["offering"] and "Picture gallery" not in asks() and asks()["Night sign-in"] == ["Lock box"]
# An answer on the machine comes first, says what is more important, and can be taken back.
answer(shown,"work"); c = card(shown); assert c["level"] == "work" and c["because"] == "" and c["heard"] == dict(answer="never",item=pictures,name="Picture gallery",more=True) and [b["own"] for b in card(pictures)["behind"] if b["name"] == "Album box"] == ["work"]
call("POST","/backups/answer",dict(items=[shown],answer=""),code=403,by="visitor"); answer(shown,""); c = card(shown); assert c["level"] == "never" and c["because"] == "Picture gallery" and c["heard"] is None
# "I can get it again" needs an answer of everything on the machine. One that is missing leaves it open.
answer(pictures,"again"); assert card(rows)["level"] == "again" and "Base box" in {x["name"] for x in left()["spare"]} and call("GET","/backups/item/"+rows)["status"] in ("on purpose","not needed")
plan = save("item",name="Night plan",category="Business service"); link(plan,"depends on",base); c = card(rows); assert not c["answered"] and not c["offering"] and "Base box" not in {x["name"] for x in left()["spare"]} and asks()["Night plan"] == ["Base box"]
answer(plan,"work"); assert card(rows)["because"] == "Night plan" and card(rows)["level"] == "work" and card(shown)["level"] == "again"
with connect() as db:
    state = snapshot(db,tenant); resolve(state); assert __import__("offerings").for_agent(db,tenant,state,rows)["answer_comes_from"]["name"] == "Night plan"
# Machines without a service are one question, and one press answers for those that are ticked. One wrong CI and nothing is saved.
spare = [save("item",name=f"Trial {n}",category="Virtual machine") for n in "ABC"]; q = next(q for q in left()["open"] if len(q["items"]) > 1); assert {"Trial A","Trial B","Trial C"} <= {x["name"] for x in q["items"]} and q["name"].endswith("machines without a service")
call("POST","/backups/answer",dict(items=[*spare[:2],"nothing"],answer="again"),code=422); assert not card(spare[0])["answered"]
call("POST","/backups/answer",dict(items=spare[:2],answer="again")); assert card(spare[0])["level"] == card(spare[1])["level"] == "again" and not card(spare[2])["answered"]
print("services ok")
print("offerings ok")
