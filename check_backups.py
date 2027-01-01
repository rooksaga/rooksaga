"""An invented observatory asks three questions about its backups. A cluster and a backup server answer most of them.
A small server gives the answers in the form that the documentation of the cluster describes, and notes every request."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,PROXMOX_PRIVATE_DIR=private.name,PROXMOXBACKUP_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("Robin","reviewer"),("visitor","reader"))}))
import copied
from api import app, connect
from apps import proxmox, proxmoxbackup

client = TestClient(app)
secret, asked, may, RUNS = uuid4().hex, [], dict(jobs=False,up=True), []
GUESTS = [dict(type="qemu",vmid=n,name=name,node="sky",status="running") for n,name in ((100,"gallery"),(101,"archive"),(102,"test-room"))]
JOB = {"id":"backup-1","type":"vzdump","enabled":1,"all":1,"exclude":"102","schedule":"18:00","storage":"vault","mode":"snapshot","prune-backups":{"keep-daily":"7"}}
JOBS = [JOB]


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path; asked.append((self.command,path)); right = self.headers.get("authorization") == f"PVEAPIToken=reader@pve!inventory={secret}"
        status = 401 if not right else 503 if not may["up"] else 403 if path.endswith("/cluster/backup") and not may["jobs"] else 200
        self.send_response(status); self.end_headers()
        if status == 200:
            said = {"/api2/json/cluster/resources":[dict(type="node",node="sky",status="online"),*GUESTS],"/api2/json/cluster/backup":JOBS,"/api2/json/storage":[],"/api2/json/nodes/sky/tasks":[r["task"] for r in reversed(RUNS)],**{f"/api2/json/nodes/sky/tasks/{r['task']['upid']}/log":[dict(n=n,t=t) for n,t in enumerate(r["log"])] for r in RUNS}}.get(path,{})
            self.wfile.write(json.dumps(dict(data=said)).encode())
    do_POST = do_PUT = do_DELETE = do_PATCH = do_GET

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Server); threading.Thread(target=server.serve_forever,daemon=True).start()


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:400])
    assert secret not in r.text
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**values)).get("ref")


# The cluster and the backup server are connected. Their addresses are local here, so the settings are written directly.
proxmox.save_key(dict(cluster="dome",endpoint=f"http://127.0.0.1:{server.server_port}",token_id="reader@pve!inventory",secret=secret,ca=""))
proxmoxbackup.save_key(dict(cluster="dome",endpoint="https://192.0.2.50:8007",token="reader@pbs!inventory",secret=secret,ca=""))
with connect() as db:
    for key in ("proxmox","proxmoxbackup"):
        db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings,connection) VALUES (%s,%s,'basic:guide','connect',true,true,'{}','dome')",(tenant,key))
home = save("item",name="Dome server",category="Host",fields={}); vault = save("item",name="vault",category="Host",fields={})
ref = {}


def review():
    """A person links every record of the cluster to a CI of its own."""
    from apps.kit import digest
    known = call("GET","/inventory")
    with connect() as db:
        from core.inventory import snapshot
        body = snapshot(db,tenant)
        for g in GUESTS:
            if g["name"] in ref: continue
            ref[g["name"]] = save("item",name=g["name"],category="Virtual machine",fields=dict(vmid=g["vmid"],guest_type="qemu",guest_name=g["name"])); save("relation",subject=ref[g["name"]],name="runs-on",target=home)
    links.update({digest(["Proxmox","dome","pve_qemu",str(g["vmid"])]):ref[g["name"]] for g in GUESTS})


# Discovery itself is checked in check_proxmox.py. Here the reviewed links are given.
links = {}
import agent_read, backups
from core import inventory, tasks
real = inventory.snapshot


def linked(db, who, *more, **named):
    state = real(db,who,*more,**named)
    for key,item in links.items():
        state["link"].setdefault(key,dict(target=item,action="link")); state["source"].setdefault(key,dict(ref=key,provider="Proxmox",instance="dome",source="pve_qemu",external="0",name=state["item"][item]["name"],feed="Proxmox · dome",fields={}))
    return state


for m in (agent_read,backups,tasks,inventory):
    if hasattr(m,"snapshot"): m.snapshot = linked
review()


def held(**days):
    """The backup server holds these copies: the newest is so many days old."""
    now = datetime.now(timezone.utc); iso = lambda d:(now-timedelta(days=d,hours=2)).isoformat()
    rows = [dict(copy=f"vault//vm/{g['vmid']}/{g['name']}",store="vault",guest_type="qemu",number=str(g["vmid"]),name=g["name"],last=iso(days[g["name"].replace("-","_")]),count=5,every=24,checked=None) for g in GUESTS if g["name"].replace("-","_") in days]
    with connect() as db:
        db.execute("INSERT INTO copy_seen(tenant,source,connection,copies,read_at,asked_at) VALUES (%s,'proxmoxbackup','dome',%s,now(),now()) ON CONFLICT (tenant,source,connection) DO UPDATE SET copies=EXCLUDED.copies,read_at=now(),asked_at=now()",(tenant,Jsonb(rows)))
        db.execute("INSERT INTO copy_choice(tenant,source,connection,copy,item,actor) VALUES (%s,'proxmoxbackup','dome','',%s,'basic:guide')",(tenant,vault))


def ran(days, failed=(), status=None):
    """One night: what the cluster writes into its log. status without a machine: the run never came to one."""
    at = int((datetime.now(timezone.utc)-timedelta(days=days,hours=2)).timestamp()); log = []
    if status is None:
        for g in GUESTS:
            why = dict(failed).get(g["name"]); n = g["vmid"]
            if g["name"] == "test-room": continue
            log += [f"INFO: Starting Backup of VM {n} (qemu)",*([f"ERROR: Backup of VM {n} failed - {why}"] if why else [f"INFO: Finished Backup of VM {n} (00:00:03)"])]
    RUNS.append(dict(log=log,task=dict(upid=f"UPID:sky:0000{len(RUNS):04}:001:{at:X}:vzdump::root@pam:",starttime=at,endtime=at+60,status=status or ("job errors" if failed else "OK"))))


def look():
    for what in (copied.JOBS,copied.RUNS): copied.refresh(connect,tenant,force=True,what=what)
    return call("GET","/backups")


page = lambda name,by="guide":call("GET","/backups/item/"+ref.get(name,name),by=by)
says = lambda name:" ".join(s["text"] for s in page(name)["said"])
status = lambda name:page(name)["status"]
listed = lambda *kinds:{i["name"] for i in call("GET","/backups")["items"] if i["status"] in kinds}
mine = lambda:[t for t in call("GET","/tasks")["tasks"] if t["kind"] == "copied"]

# Without the right the page shows the commands. Nothing secret is in them.
held(gallery=0,archive=0,test_room=64); d = look()
assert d["jobs"] == [] and d["closed"][0]["commands"] == "pveum acl modify / -user 'reader@pve' -role PVEAuditor -propagate 0\npveum acl modify / -token 'reader@pve!inventory' -role PVEAuditor -propagate 0\n", d["closed"]
assert call("GET","/backups",by="visitor")["closed"] == [] and len(proxmox.discover(proxmox.connections()["dome"])[0]) == 4

# The job answers who is backed up. Nobody confirms anything, and what it leaves out is one question.
may["jobs"] = True; ran(1); d = look(); j, = d["jobs"]
assert (j["when"],j["count"],j["everything"],j["without"],j["place"]) == ("Every day at 18:00",2,True,["test-room"],"vault") and d["closed"] == [], j
assert listed("ok") == {"gallery","archive"} and listed("left out") == {"test-room"} and "Is that on purpose?" in says("test-room") and "vault" not in {i["name"] for i in d["items"]}, d["items"]
t, = mine(); assert t["title"] == "Backups need a look" and "leaves out test-room" in t["ask"] and t["page"] == "Backups", t
# One answer, and it is quiet. The old copy of it is no news any more.
purpose = lambda name,why:save("item",action="care",ref=ref.get(name,name),name="",category="",care=dict(use="",unique=False,exceptions=dict(backup=dict(value="no",reason=why))))
purpose("test-room","Only for trying"); assert status("test-room") == "on purpose" and "Only for trying" in says("test-room") and mine() == []

# A backup that failed says why, in words for a person. The log is read, and what nobody can translate stays as the tool said it.
held(gallery=0,archive=2,test_room=64); ran(0,failed=[("archive","PCI device '0000:03:00.0' already in use by VMID '100'")]); look()
assert status("archive") == "failed" and says("archive") == "The last backup failed. It cannot start for the backup, because gallery uses its hardware." and status("gallery") == "ok", says("archive")
t, = mine(); assert "failed for archive" in t["ask"], t
ran(0,failed=[("archive","something odd")]); look(); assert "The last 2 backups failed. The tool says: something odd" in says("archive"), says("archive")
# The second question to the same run is not asked: its log does not change.
n = sum(p.endswith("/log") for _,p in asked); look(); assert sum(p.endswith("/log") for _,p in asked) == n
ran(0); held(gallery=0,archive=0,test_room=64); look(); assert status("archive") == "ok" and mine() == []

# Nothing works at all: that is one trouble with its reason, not one for each machine.
RUNS.clear(); ran(5)
for day in (3,2,1): ran(day,status="could not activate storage 'vault': can't connect to 192.0.2.50:8007 (No route to host)")
held(gallery=5,archive=5,test_room=64); d = look(); down, = d["down"]; assert down["text"] == "The last 3 backup runs on sky did not work. The place for the backups could not be reached." and not down["more"], down
t, = mine(); assert t["title"] == "The backups do not work" and "could not be reached" in t["ask"] and status("gallery") == "late" and "5 days old. It should be made every day." in says("gallery"), (t,says("gallery"))
RUNS.clear(); ran(0); held(gallery=0,archive=0,test_room=64); assert look()["down"] == [] and mine() == []

# A new machine waits for the next run. If two runs pass it by, it has no backup.
GUESTS.append(dict(type="qemu",vmid=103,name="telescope",node="sky")); review(); d = look(); assert status("telescope") == "waiting" and "next run" in says("telescope")
RUNS.clear(); last = GUESTS.pop(); ran(1); ran(0); GUESTS.append(last); look(); assert status("telescope") == "gap" and "takes it, but no backup of it is known" in says("telescope"), says("telescope")
ran(0); look(); assert status("telescope") == "ok", "the run is enough, also while the backup server says nothing"
# Somebody takes a machine out of the job. Rooksaga asks once its last backup is too old.
JOBS[:] = [dict(JOB,exclude="102,101")]; held(gallery=0,archive=4,test_room=64); RUNS.clear(); look(); assert status("archive") == "left out" and "leaves out archive" in mine()[0]["ask"]
JOBS[:] = [dict(JOB,enabled=0)]; j, = look()["jobs"]; assert not j["on"]
JOBS[:] = [dict(id="b2",type="vzdump",enabled=1,pool="stars",schedule="*-*-1..7 02:00",storage="vault")]; j, = look()["jobs"]; assert "pool" in j["note"]
JOBS[:] = [JOB]; held(gallery=0,archive=0,test_room=64); ran(0); look(); assert mine() == []

# Where the backups lie, and what they stand on. A copy that no tool shows is written down by a person.
keeper, far = save("item",name="keeper",category="Storage system"), save("item",name="harbour box",category="Storage system"); save("relation",subject=vault,name="runs-on",target=keeper)
p, = call("GET","/backups")["places"]; assert (p["name"],p["count"],[o["name"] for o in p["on"]],p["second"],p["again"]) == ("vault",4,["keeper"],False,[]), p
# The page says who knows of the copies, and on which pool the backup server puts them.
assert p["seen"] and not p["told"] and p["pools"] == []
deep = save("item",name="Deep pool",category="Storage pool"); save("relation",subject=vault,name="stored on",target=deep); p, = call("GET","/backups")["places"]; assert p["pools"] == [deep] and p["count"] == 4
save("relation",subject=vault,name="stored on",target=deep,action="undo"); p, = call("GET","/backups")["places"]; assert p["pools"] == []
note = lambda code=200,by="guide",**v:call("POST","/backups/copy",dict(dict(hours=24),**v),code,by).get("record")
note(403,"Robin",target=vault,store=far); note(422,target=vault,store=vault); note(422,target=vault,store="none"); note(422,target=vault,store=far,hours=0)
second = note(target=vault,store=far,hours=168); note(409,target=vault,store=far); p, = call("GET","/backups")["places"]; assert p["second"] and p["again"][0]["every"] == "every 7 days" and p["again"][0]["apart"], p
assert [c["name"] for c in page("gallery")["copies"]] == ["vault","harbour box"] and page("gallery")["copies"][1]["again"] == "vault"
# On the same device it is no second copy.
save("relation",subject=far,name="part of",target=keeper); p, = call("GET","/backups")["places"]; assert not p["second"] and not p["again"][0]["apart"]; save("relation",subject=far,name="part of",target=keeper,action="undo")
note(409,record=second,target=vault,store=far); note(record=second,revision=1,target=vault,store=far,active=False); assert call("GET","/backups")["places"][0]["again"] == [] and call("GET","/backups")["noted"] == []
# Written down for a machine without any other backup, it counts, and says that no tool looks.
assert status(keeper) == "gap"; note(target=keeper,store=far); assert status(keeper) == "noted" and "No tool shows" in says(keeper)
sheds = [save("item",name=n,category="Virtual machine") for n in ("shed","attic")]
for s in sheds: save("relation",subject=s,name="runs-on",target=far)
note(target=sheds[0],store=sheds[1]); assert status(sheds[0]) == "weak" and "One failure takes everything" in says(sheds[0]) and "harbour box" in says(sheds[0])

# A program is saved with its machine. A device that holds nothing is not asked about.
album = save("item",name="album",category="Application instance"); save("relation",subject=album,name="runs-on",target=ref["gallery"]); lost = save("item",name="lost page",category="Application instance"); save("relation",subject=lost,name="runs-on",target=sheds[1]); switch = save("item",name="switch",category="Network device")
names = {i["item"] for i in call("GET","/backups")["items"]}; assert not names & {album,lost,switch} and status(album) == "ok" and "together with gallery" in says(album) and status(lost) == "gap" and "no backup of attic is known" in says(lost)

# A name on the internet cannot be backed up, also if its loss would hurt for good. Data on a machine can.
import questions
domain = save("item",name="club name",category="Technical service"); told, questions.told = questions.told, lambda *_:{(k,"loss"):dict(value="yes") for k in (domain,lost)}
names = {i["item"] for i in call("GET","/backups")["items"]}; assert domain not in names and status(domain) == "not needed" and status(lost) == "gap", status(domain); questions.told = told

# Only a restore proves something. Who tried it says how it went.
tried = lambda code=200,by="Robin",**v:call("POST","/backups/tested",dict(dict(item=ref["gallery"],tested_on=str(today),worked=True),**v),code,by)
today = datetime.now(timezone.utc).date(); assert call("GET","/backups")["tests"]["state"] == "never"
tried(403,"visitor"); tried(422,item="none"); tried(422,tested_on=str(today+timedelta(days=2))); tried(422,worked=False)
tried(tested_on=str(today-timedelta(days=400))); assert call("GET","/backups")["tests"]["state"] == "old"; tried(tested_on=str(today-timedelta(days=1)),worked=False,note="Disk was full"); assert call("GET","/backups")["tests"]["state"] == "failed"
tried(minutes=20); d = call("GET","/backups")["tests"]; assert d["state"] == "worked" and d["rows"][0]["minutes"] == 20 and len(d["rows"]) == 3 and page("gallery")["tried"]["worked"]

# An assistant reads the same. A machine that is wanted again is a question again.
with connect() as db:
    told = agent_read.item(db,tenant,album)["copies"]; assert told["saved_with"]["name"] == "gallery" and told["copies"][0]["stored_in"]["id"] == vault and told["copies"][0]["known_from"] == "a tool" and told["planned"] == "Every day at 18:00", told

# Plans of earlier versions lie in the same table. They are neither read nor lost.
with connect() as db:
    db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor) VALUES (%s,%s,1,%s,'Old','basic:guide')",(tenant,uuid4(),Jsonb(dict(target=ref["gallery"],store=vault,what="machine",hours=24,group=False,active=True))))
assert len(call("GET","/backups")["noted"]) == 2

# The cluster rests. Its last answer stays, and only after days somebody is asked to look.
may["up"] = False; d = look(); assert d["closed"][0]["commands"] == "" and d["jobs"][0]["count"] == 3 and mine() == []
with connect() as db:
    for table in ("copy_job_seen","copy_run_seen"): db.execute(f"UPDATE {table} SET read_at=now()-interval '3 days' WHERE tenant=%s",(tenant,))
t, = mine(); assert t["title"] == "Nobody knows about new backups"; may["up"] = True

assert {m for m,_ in asked} == {"GET"} and {p for _,p in asked} <= {"/api2/json/cluster/resources","/api2/json/cluster/backup","/api2/json/storage"} | {p for _,p in asked if p.startswith("/api2/json/nodes/sky/")}, set(asked)
say = proxmox.rhythm
assert [say(x) for x in ("mon..fri 18:00","*/2:00","2,14:30","monthly","sat..mon 01:00","whenever")] == [("Monday to Friday at 18:00",72),("Every 2 hours",2),("Every day at 02:30 and 14:30",12),("On day 1 of every month at 00:00",744),("Monday, Saturday, Sunday at 01:00",120),("whenever",None)]
print("PASS three questions about backups are answered from what the tools say")
