"""An invented observatory copies its machines to a Proxmox Backup Server. The answers have the form that its documentation
describes. A small server gives them back and notes every request."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,PROXMOXBACKUP_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import copied
from api import app, connect

client = TestClient(app)
secret, asked, up = uuid4().hex, [], dict(on=True,status=200)
now = datetime.now(timezone.utc).replace(microsecond=0)
night = lambda n:int((now-timedelta(days=n,hours=3)).timestamp())
STORES = [dict(store="vault"),dict(store="attic")]
COPIES = {("vault",""):[],("vault","north"):[],("attic",""):[]}


def made(kind, number, name, days, check=None, where=("vault","")):
    COPIES[where] += [{"backup-type":kind,"backup-id":str(number),"backup-time":night(d),"comment":name,"protected":False,"size":1000,"files":[],**({"verification":dict(state=check[d],upid="UPID:x")} if d in (check or {}) else {})} for d in days]


class Server(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path); asked.append((self.command,url.path)); parts = url.path.split("/")
        right = self.headers.get("authorization") == f"PBSAPIToken=reader@pbs!inventory:{secret}"
        self.send_response(up["status"] if right else 401); self.end_headers()
        if not right or up["status"] != 200: return
        said = STORES if parts[-1] == "datastore" else [dict(ns=n) for s,n in COPIES if s == parts[5]] if parts[-1] == "namespace" else COPIES[parts[5],parse_qs(url.query).get("ns",[""])[0]]
        self.wfile.write(json.dumps(dict(data=said)).encode())
    do_POST = do_PUT = do_DELETE = do_PATCH = do_GET

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Server); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**values)).get("ref")


def guest(name, number, host, kind="qemu", **more):
    ref = save("item",name=name,category="Virtual machine",fields=dict(vmid=number,guest_type=kind,guest_name=name,**more)); save("relation",subject=ref,name="runs-on",target=host); return ref


def store(path, code=200, by="guide", **body):
    revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "proxmoxbackup")["revision"]
    return call("POST","/apps/proxmoxbackup/"+path,dict(revision=revision,**body),code,by)


look = lambda:(copied.refresh(connect,tenant,force=True),call("GET","/backups"))[1]
page = lambda ref,by="guide":call("GET","/backups/item/"+ref,by=by)
texts = lambda ref:[s["text"] for s in page(ref)["said"]]
status = lambda ref:page(ref)["status"]
mine = lambda:[t for t in call("GET","/tasks")["tasks"] if t["kind"] == "copied"]
north, south, keeper = (save("item",name=n,category="Host") for n in ("north","south","keeper"))
gallery, archive, twin, other = guest("gallery",100,north), guest("archive",101,north), guest("star-map",100,south), guest("chart-room",102,south)
notes = guest("notes",103,north,"lxc")

# A program is saved with its machine. It is no line of its own, and the page offers to connect a server before anybody types.
diary, sky = (save("item",name=n,category="Application instance") for n in ("diary","sky pictures")); save("relation",subject=diary,name="runs-on",target=notes); save("relation",subject=sky,name="runs-on",target=gallery)
d = call("GET","/backups"); listed = {i["item"] for i in d["items"] if i["status"] == "gap"}; assert {notes,gallery} <= listed and not {diary,sky} & {i["item"] for i in d["items"]}
assert dict(id="proxmoxbackup",name="Proxmox Backup Server") in d["offers"] and call("GET","/backups",by="visitor")["offers"] == [] and texts(diary) == ["It is saved together with notes, and no backup of notes is known."]

# Somebody once said "I do not need it" about a device. Such an answer has no CI and no record, and must not stop a page.
with connect() as db:
    db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES (%s,'link',%s,%s,'guide')",(tenant,uuid4().hex,json.dumps(dict(target="",action="skip",reason="Not ours"))))

# The connection: only the administrator, only the right token, and no key comes back.
store("install"); entry = dict(endpoint=address,cluster="dome",token="reader@pbs!inventory",secret=secret,open=True)
store("connect",403,"visitor",**entry); store("connect",422,**dict(entry,token="reader")); store("connect",422,**dict(entry,token="reader@pbs!inventory:x"))
assert "does not accept this sign-in" in store("connect",502,**dict(entry,secret="wrong"))["detail"]
STORES[:], keep = [], list(STORES); assert "role Audit" in store("connect",502,**entry)["detail"]; STORES[:] = keep
made("vm",100,"gallery",range(14,-1,-1),{6:"ok"}); made("vm",100,"star-map",range(14,-1,-1),where=("vault","north")); made("vm",101,"archive",range(14,-1,-1),where=("attic",""))
made("vm",900,"old-hall",[40,41,42]); made("host","south","",[0,7,14,21]); made("vm",102,"moon-room",range(9,-1,-1))
assert "copies of 6 machines" in store("connect",**dict(entry,token='"reader@pbs!inventory',secret=f' "{secret}"'))["message"] and secret not in json.dumps(call("GET","/apps"))

# Nobody said which CI the server is, because it is reached by an address that none has.
d = call("GET","/backups"); assert [(s["title"],s["item"],s["count"]) for s in d["servers"]] == [("Proxmox Backup Server · dome",None,6)], d["servers"]
where = dict(source="proxmoxbackup",connection="dome"); call("POST","/backups/belongs",dict(where,item=keeper),403,"visitor"); call("POST","/backups/belongs",dict(where,item="nothing"),422)
call("POST","/backups/belongs",dict(where,item=keeper)); assert call("GET","/backups")["servers"][0]["item"] == keeper

# Two machines have the number 100. Each gets its own copy, and the last check is named.
a, b = page(gallery), page(twin); assert (a["real"]["count"],b["real"]["count"]) == (15,15) and a["real"]["checked"]["worked"] and not a["real"]["checked"]["newest"] and b["real"]["checked"] is None, (a,b)
assert a["status"] == "ok" and a["real"]["server"] == "Proxmox Backup Server · dome" and page(gallery,"visitor")["real"]["at"] == a["real"]["at"]
assert page(south)["real"]["count"] == 4 and status(notes) == "gap" and texts(notes) == ["No backup of this is known, and it should have one."]
# The program is inside the copy of its machine, and says so.
assert status(sky) == "ok" and page(sky)["real"]["at"] == a["real"]["at"] and texts(sky) == ["It is saved together with gallery."] and status(diary) == "gap" and call("GET","/backups")["offers"] == []
lines = {i["item"] for i in call("GET","/backups")["items"]}; assert {gallery,notes} <= lines and not {sky,diary} & lines
# The same number under another name is a question, never an answer.
d = call("GET","/backups"); found = {u["name"]:u for u in d["unknown"]}; assert set(found) == {"old-hall","moon-room"} and found["moon-room"]["maybe"] == other and found["old-hall"]["maybe"] is None and page(other)["real"] is None
assert call("GET","/backups",by="visitor")["unknown"] == []
call("POST","/backups/belongs",dict(where,copy="invented",item=other),409); call("POST","/backups/belongs",dict(where,copy=found["moon-room"]["copy"],item=other)); call("POST","/backups/belongs",dict(where,copy=found["old-hall"]["copy"]))
assert call("GET","/backups")["unknown"] == [] and page(other)["real"]["count"] == 10

# A copy is late by its own rhythm, and one is damaged. There is one task, not one for each machine.
assert mine() == []; COPIES["attic",""][:] = [c for c in COPIES["attic",""] if c["backup-time"] <= night(5)]; COPIES["vault","north"][-1]["verification"] = dict(state="failed",upid="UPID:x"); new = guest("telescope",104,south)
look(); assert status(archive) == "late" and "It should be made every day." in texts(archive)[0] and status(twin) == "weak" and "damaged" in texts(twin)[0] and status(new) == "gap", (texts(archive),texts(twin),texts(new))
t, = mine(); assert t["title"] == "Backups need a look" and "is too old for archive" in t["ask"] and "is damaged for star-map" in t["ask"] and t["page"] == "Backups", t
# A machine that keeps running with an old backup is not broken, so nothing here says so.
assert call("GET","/live/now")["sources"] == []
# A place on the server is closed for a while. Its copies are not gone.
STORES[1]["maintenance"] = "type=offline"; before = page(archive)["real"]["at"]; look(); assert page(archive)["real"]["at"] == before; del STORES[1]["maintenance"]

# The server rests. Its last answer stays with its time, and nothing becomes late because of that.
COPIES["attic",""][:] = []; made("vm",101,"archive",[0,1,2,3],where=("attic","")); COPIES["vault","north"][-1]["verification"]["state"] = "ok"; made("vm",104,"telescope",[0]); look(); assert mine() == []
up["status"] = 503; at = page(gallery)["real"]["read_at"]; d = look(); assert d["servers"][0]["problem"] and page(gallery)["real"]["read_at"] == at and page(gallery)["real"]["problem"] and mine() == [] and status(gallery) == "ok"
with connect() as db:
    db.execute("UPDATE copy_seen SET read_at=now()-interval '3 days' WHERE tenant=%s",(tenant,))
t, = mine(); assert t["title"] == "Nobody knows about new backups" and "did not answer since" in t["ask"] and status(gallery) == "ok", t
up["status"] = 200; look(); assert mine() == []

# It asks once an hour, and only while the connection is not paused.
n = len(asked); assert copied.refresh(connect,tenant) == 0 and len(asked) == n; store("connection",cluster="dome",action="pause"); assert copied.refresh(connect,tenant,force=True) == 0 and call("GET","/backups")["servers"][0]["paused"]
# Nothing but reading ever left, and only three kinds of paths.
assert {m for m,_ in asked} == {"GET"} and all(p == "/api2/json/admin/datastore" or p.split("/")[-1] in ("snapshots","namespace") for _,p in asked), asked
from apps import proxmoxbackup
with proxmoxbackup.web.opened(dict(endpoint=address)) as ask:
    for path in ("/api2/json/admin/datastore/vault/gc","/api2/json/admin/prune","/api2/json/admin/datastore/vault/../x","/api2/json/admin/datastore/vault/download"):
        try: ask(path); raise AssertionError(path)
        except ValueError: pass
    try: ask("/api2/json/admin/datastore",post={}); raise AssertionError("post")
    except ValueError: pass
print("ok")
