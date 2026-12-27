"""An invented observatory has a cluster with backup jobs. Rooksaga reads them, a person confirms them, and a changed job is noticed.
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
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import copied
from api import app, connect
from apps import proxmox, proxmoxbackup

client = TestClient(app)
secret, asked, may = uuid4().hex, [], dict(jobs=False,up=True)
GUESTS = [dict(type="qemu",vmid=n,name=name,node="sky",status="running") for n,name in ((100,"gallery"),(101,"archive"),(102,"test-room"))]
JOB = {"id":"backup-1","type":"vzdump","enabled":1,"all":1,"exclude":"102","schedule":"18:00","storage":"vault","mode":"snapshot","prune-backups":{"keep-daily":"7"}}
JOBS = [JOB]


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path; asked.append((self.command,path)); right = self.headers.get("authorization") == f"PVEAPIToken=reader@pve!inventory={secret}"
        status = 401 if not right else 503 if not may["up"] else 403 if path.endswith("/cluster/backup") and not may["jobs"] else 200
        self.send_response(status); self.end_headers()
        if status == 200:
            said = {"/api2/json/cluster/resources":[dict(type="node",node="sky",status="online"),*GUESTS],"/api2/json/cluster/backup":JOBS,"/api2/json/storage":[]}.get(path,{})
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
    from discovery import digest
    known = call("GET","/inventory")
    with connect() as db:
        from inventory import snapshot
        body = snapshot(db,tenant)
        for g in GUESTS:
            if g["name"] in ref: continue
            ref[g["name"]] = save("item",name=g["name"],category="Virtual machine",fields=dict(vmid=g["vmid"],guest_type="qemu",guest_name=g["name"])); save("relation",subject=ref[g["name"]],name="runs-on",target=home)
    links.update({digest(["Proxmox","dome","pve_qemu",str(g["vmid"])]):ref[g["name"]] for g in GUESTS})


# Discovery itself is checked in check_proxmox.py. Here the reviewed links are given.
links = {}
import backups, copy_jobs, inventory, tasks
real = inventory.snapshot


def linked(db, who, *more, **named):
    state = real(db,who,*more,**named)
    for key,item in links.items():
        state["link"].setdefault(key,dict(target=item,action="link")); state["source"].setdefault(key,dict(ref=key,provider="Proxmox",instance="dome",source="pve_qemu",external="0",name=state["item"][item]["name"],feed="Proxmox · dome",fields={}))
    return state


for m in (backups,copy_jobs,tasks,inventory):
    if hasattr(m,"snapshot"): m.snapshot = linked
review()


def held(**days):
    """The backup server holds these copies: the newest is so many days old."""
    now = datetime.now(timezone.utc); iso = lambda d:(now-timedelta(days=d,hours=2)).isoformat()
    rows = [dict(copy=f"vault//vm/{g['vmid']}/{g['name']}",store="vault",guest_type="qemu",number=str(g["vmid"]),name=g["name"],last=iso(days[g["name"].replace("-","_")]),count=5,every=24,checked=None) for g in GUESTS if g["name"].replace("-","_") in days]
    with connect() as db:
        db.execute("INSERT INTO copy_seen(tenant,source,connection,copies,read_at,asked_at) VALUES (%s,'proxmoxbackup','dome',%s,now(),now()) ON CONFLICT (tenant,source,connection) DO UPDATE SET copies=EXCLUDED.copies,read_at=now(),asked_at=now()",(tenant,Jsonb(rows)))
        db.execute("INSERT INTO copy_choice(tenant,source,connection,copy,item,actor) VALUES (%s,'proxmoxbackup','dome','',%s,'basic:guide')",(tenant,vault))


look = lambda:(copied.refresh(connect,tenant,force=True,what=copied.JOBS),call("GET","/backups"))[1]
page = lambda name:call("GET","/backups/item/"+ref[name])
mine = lambda:[t for t in call("GET","/tasks")["tasks"] if t["kind"] == "copied"]
right = lambda j,code=200,by="guide",**more:call("POST","/backups/job",dict(source=j["source"],connection=j["connection"],id=j["id"],seen=j["seen"],**more),code,by)
held(gallery=0,archive=0,test_room=64)

# Without the right the page shows the commands. Nothing secret is in them, and discovery still reads the cluster.
d = look(); assert d["jobs"] == [] and d["closed"][0]["commands"] == "pveum acl modify / -user 'reader@pve' -role PVEAuditor -propagate 0\npveum acl modify / -token 'reader@pve!inventory' -role PVEAuditor -propagate 0\n", d["closed"]
assert d["suggested"] and len(proxmox.discover(proxmox.connections()["dome"])[0]) == 4
assert call("GET","/backups",by="visitor")["closed"] == []

# The job as a sentence, with nothing to type. No plan is suggested beside it, also not for the machine that it leaves out.
may["jobs"] = True; d = look(); j, = d["jobs"]
assert (j["when"],j["count"],j["without"],j["store"],j["hours"],j["changed"]) == ("Every day at 18:00",2,["test-room"],vault,24,[]) and d["suggested"] == [] and d["closed"] == [], j
assert mine() and "test-room" in mine()[0]["ask"]
right(j,403,"visitor"); right(dict(j,seen="x"*32),409); assert call("GET","/backups",by="visitor")["jobs"] == []
right(j); d = look(); p, = d["plans"]
assert d["jobs"] == [] and p["members"] == 2 and set(p["items"]) == {ref["gallery"],ref["archive"]} and p["hours"] == 24 and p["job"]["when"] == "Every day at 18:00" and p["title"] == "Backup job on dome → vault" and p["target"] == home, p
right(j,409)
# What it leaves out goes without on purpose, and its old copy is no news any more.
t = page("test-room"); assert t["status"] == "on purpose" and "Backup job on dome leaves it out." in t["said"][0]["text"] and mine() == [], (t,mine())
assert page("gallery")["status"] == "planned"

# The copies are compared with the job.
with connect() as db:
    db.execute("INSERT INTO backup_revision(tenant,record,revision,body,reason,actor,recorded_at) SELECT tenant,record,2,body,reason,actor,now()-interval '30 days' FROM backup_revision WHERE tenant=%s AND record=%s",(tenant,p["record"]))
held(gallery=0,archive=9,test_room=64); assert page("archive")["status"] == "weak" and "The plan says every day." in page("archive")["said"][0]["text"] and len(mine()) == 1
held(gallery=0,archive=0,test_room=64); assert mine() == []

# A new machine belongs to it without a press. A deleted one is no change of the job.
GUESTS.append(dict(type="qemu",vmid=103,name="telescope",node="sky")); review(); held(gallery=0,archive=0,test_room=64,telescope=0); d = look(); assert d["jobs"] == [] and ref["telescope"] in d["plans"][0]["items"] and mine() == []
gone = GUESTS.pop(0); d = look(); assert d["jobs"] == [], d["jobs"]; GUESTS.insert(0,gone)

# Every change is one task that names it. The agreement counts until somebody confirms again.
for change,says in ((dict(exclude="102,101"),"archive is not in the job any more."),(dict(exclude=""),"test-room is in the job now."),(dict(schedule="sat 02:00"),"It runs “Saturday at 02:00” now, before “Every day at 18:00”."),
                    (dict(storage="attic"),"It copies to attic now, before to vault."),(dict(enabled=0),"The job is switched off.")):
    JOBS[:] = [dict(JOB,**change)]; j, = look()["jobs"]; assert j["changed"] == [says] and j["record"] == p["record"], (says,j["changed"])
    t, = mine(); assert t["title"] == "A backup job was changed" and says in t["ask"] and t["page"] == "Backups" and page("archive")["status"] == "planned", t
JOBS[:] = [dict(JOB,all=0,exclude="",vmid="100,103")]; j, = look()["jobs"]; assert j["changed"] == ["archive is not in the job any more."] and j["count"] == 2, j["changed"]
JOBS[:] = []; j, = look()["jobs"]; assert j["gone"] and j["changed"] == ["The job is not there any more."]
JOBS[:] = [JOB]; assert look()["jobs"] == [] and mine() == []

# Confirmed again, the difference is the agreement. An unknown place is asked once.
JOBS[:] = [dict(JOB,exclude="102,101",storage="attic")]; j, = look()["jobs"]; assert j["store"] is None; right(j,422)
right(j,store=vault); d = look(); assert d["jobs"] == [] and d["plans"][0]["revision"] == 3 and page("archive")["status"] == "on purpose" and mine() == [], d["jobs"]
# What the job does not know is added by hand. What it says itself cannot be changed here.
p, = d["plans"]; call("POST","/backups",dict(record=p["record"],revision=3,reason="Agreed",target=ref["gallery"],group=False,what="files",store=home,hours=5,keep_days=14,test_months=6))
p, = look()["plans"]; assert (p["target"],p["what"],p["store"],p["hours"],p["keep_days"],p["test_months"]) == (home,"machine",vault,24,14,6) and p["job"] and p["members"] == 2, p
call("POST","/backups/tested",dict(record=p["record"],item=ref["gallery"],tested_on=datetime.now(timezone.utc).date().isoformat(),worked=True)); assert page("gallery")["status"] == "proven"
# One more right shows the address of the place. That alone is no change.
with connect() as db:
    db.execute("UPDATE copy_job_seen SET jobs=jsonb_set(jobs,'{0,place,host}','\"192.0.2.50\"') WHERE tenant=%s",(tenant,))
assert call("GET","/backups")["jobs"] == []

# The cluster rests. Its last answer stays, and only after days somebody is asked to look.
may["up"] = False; d = look(); assert d["jobs"] == [] and d["closed"][0]["commands"] == "" and d["plans"][0]["members"] == 2 and mine() == []
with connect() as db:
    db.execute("UPDATE copy_job_seen SET read_at=now()-interval '3 days' WHERE tenant=%s",(tenant,))
t, = mine(); assert t["title"] == "Nobody knows about changed backup jobs"; may["up"] = True
# A job that is gone ends its plan after one press. A job that was off from the start is only named.
JOBS[:] = []; j, = look()["jobs"]; right(j); assert look()["plans"] == []
JOBS[:] = [dict(JOB,enabled=0)]; j, = look()["jobs"]; assert not j["on"] and not j["record"]; right(j,422)

# A plan that was written by hand for the same machines becomes the job, with the restores that were tried.
JOBS[:] = [JOB]; hand = call("POST","/backups",dict(target=home,group=True,what="machine",store=vault,hours=24,test_months=12,reason="By hand",exceptions=[dict(item=ref["test-room"],reason="Only for trying")]))["record"]
j, = look()["jobs"]; right(j); p, = look()["plans"]; assert p["record"] == hand and p["job"] and p["test_months"] == 12, p
# A pool that the token may not see, and a rhythm that cannot be told.
JOBS[:] = [JOB,dict(id="b2",type="vzdump",enabled=1,pool="stars",schedule="*-*-1..7 02:00",storage="vault")]; j, = look()["jobs"]; assert "pool" in j["note"] and j["hours"] is None; right(j,422)

assert {m for m,_ in asked} == {"GET"} and {p for _,p in asked} <= {"/api2/json/cluster/resources","/api2/json/cluster/backup","/api2/json/storage"} | {p for _,p in asked if p.startswith("/api2/json/nodes/")}, set(asked)
say = proxmox.rhythm
assert [say(x) for x in ("mon..fri 18:00","*/2:00","2,14:30","monthly","sat..mon 01:00","whenever")] == [("Monday to Friday at 18:00",72),("Every 2 hours",2),("Every day at 02:30 and 14:30",12),("On day 1 of every month at 00:00",744),("Monday, Saturday, Sunday at 01:00",120),("whenever",None)]
print("ok")
