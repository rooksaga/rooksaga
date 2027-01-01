"""An invented observatory gives names at home with Pi-hole. The answers are those of the real program, version 6.7, with invented names.
A small server gives them back and notes what it was asked."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
import time
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,PIHOLE_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from api import app, connect
from apps import pihole
from core import dots

client = TestClient(app)
key, asked, open_now = "app-"+uuid4().hex, [], set()
holds = {"dns/hosts":["192.0.2.40 dome.example.org","192.0.2.41 archive.example.org old-archive.example.org","2001:db8::7 star.example.org","192.0.2.40 dome # the big one","nonsense"],
         "dns/cnameRecords":["map.example.org,dome.example.org","a.example.org,b.example.org,dome.example.org,300"],
         "dhcp/hosts":["02:00:00:00:00:07,192.0.2.47,camera","02:00:00:00:00:08,192.0.2.48,lamp,24h","02:00:00:00:00:09,infinite,192.0.2.49","id:01,192.0.2.50"]}
now = dict(password=key,status=0,odd=None,busy=False)


class Hole(BaseHTTPRequestHandler):
    def answer(self, status, body=None):
        self.send_response(status); self.send_header("content-type","application/json"); self.end_headers()
        self.wfile.write(b"" if body is None else body if isinstance(body,bytes) else json.dumps(body).encode())

    def handle_one(self):
        size = int(self.headers.get("content-length") or 0); sent = self.rfile.read(size); asked.append((self.command,self.path)); sid = self.headers.get("x-ftl-sid")
        if now["status"]: return self.answer(now["status"],{"error":{"key":"rate_limiting"}})
        if now["odd"] is not None: return self.answer(200,now["odd"])
        if (self.command,self.path) == ("POST","/api/auth"):
            if not now["password"]: return self.answer(200,{"session":{"valid":True,"totp":False,"sid":None,"validity":-1,"message":"no password set"}})
            if json.loads(sent)["password"] != now["password"]: return self.answer(401,{"session":{"valid":False,"totp":False,"sid":None,"validity":-1,"message":"password incorrect"}})
            sid = uuid4().hex; open_now.add(sid)
            return self.answer(200,{"session":{"valid":True,"totp":False,"sid":sid,"csrf":"x","validity":1800,"message":"password correct"}})
        if now["password"] and sid not in open_now: return self.answer(401,{"error":{"key":"unauthorized"}})
        if (self.command,self.path) == ("DELETE","/api/auth"): open_now.discard(sid); return self.answer(204)
        part = self.path.removeprefix("/api/config/")
        if self.command == "GET" and part in holds: a,b = part.split("/"); return self.answer(200,{"config":{a:{b:holds[part]}},"took":0.00002})
        return self.answer(404,{"error":{"key":"not_found"}})
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = handle_one

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Hole); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def store(path, code=200, **body):
    return call("POST","/apps/pihole/"+path,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "pihole")["revision"],**body),code)


def join(code=200, **v):
    return store("connect",code,**(dict(endpoint=address+"/admin/login",cluster="dome",secret=key,open=True)|v))


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def look(): return call("POST","/inventory/discover?provider=pihole",{})


def names(ref):
    dots.refresh(connect,tenant)
    return sorted(f["value"] for f in call("GET","/inventory/dots/"+ref)["facts"] if f["source"].startswith("Pi-hole") and f["attribute"] == "local_names")


store("install"); assert "no encryption" in join(409,open=False)["detail"] and not asked
for change,words in ((dict(secret="wrong"),"does not accept this sign-in"),(dict(status=429),"asked too often"),(dict(status=404),"not as Pi-hole does"),(dict(odd=b"<html>"),"not as Pi-hole does"),
                     (dict(odd={"session":[]}),"not as Pi-hole 6 does"),(dict(odd={"session":{"valid":False,"totp":True}}),"app password"),(dict(odd={"session":{"valid":True,"sid":None}}),"Could not")):
    now.update({k:v for k,v in change.items() if k in now}); said = join(502,**{k:v for k,v in change.items() if k not in now})["detail"]; now.update(status=0,odd=None)
    assert words in said and key not in said and "127.0.0.1" not in said, said
gone = ThreadingHTTPServer(("127.0.0.1",0),Hole); gone.server_close(); assert "Cannot reach" in join(502,endpoint=f"http://127.0.0.1:{gone.server_port}")["detail"]
assert pihole.connections() == {} and not open_now, "every session was ended"
told = join()["message"]; assert "8 names and 3 fixed addresses" in told, told
assert next(a for a in call("GET","/apps")["apps"] if a["id"] == "pihole")["connections"][0]["endpoint"] == address, "the page behind the address is cut off"
assert key not in "".join(open(os.path.join(private.name,f),"rb").read().decode("latin-1") for f in os.listdir(private.name))

# A name belongs to the machine that has its address, also over an alias. A fixed address belongs to the machine with the MAC address. None of it is a new CI or a task.
dome, attic, camera, other = (save(name=n,category="Host",fields=f) for n,f in (("north",dict(address="192.0.2.40")),("attic",dict(address="192.0.2.41")),("eye",dict(mac="02:00:00:00:00:07")),("lonely",dict(address="192.0.2.90"))))
tasks = len([t for t in call("GET","/tasks")["tasks"] if t["kind"] not in ("source","repairs")]); found = look(); rows = {r["external"]:r for r in found["rows"]}; items = len(call("GET","/inventory")["item"])
assert rows["star.example.org AAAA"]["fields"] == dict(type="AAAA",value="2001:db8::7") and rows["b.example.org CNAME"]["fields"] == dict(type="CNAME",value="dome.example.org") and "nonsense" not in str(rows)
assert {e for e in rows if e.startswith("02:")} == {"02:00:00:00:00:07"}, "a fixed address of an unknown device is not offered"
direct = {r["external"]:r["name"] for r in pihole.discover(pihole.config("dome"))[0]}; assert direct["02:00:00:00:00:08"] == "lamp" and direct["02:00:00:00:00:09"] == "192.0.2.49", direct
assert not any(o["sure"] for o in found["offers"].values()) or {r["ref"] for r in rows.values() if found["offers"].get(r["ref"],{}).get("sure")} <= {rows["02:00:00:00:00:07"]["ref"]}
more = [t for t in call("GET","/tasks")["tasks"] if t["kind"] != "repairs"]; assert not tasks and [t["title"] for t in more] == ["Is “camera” your “eye”?"], "a name is no question, only the device with the same MAC address is"
assert names(dome) == sorted(["dome.example.org","dome","map.example.org","a.example.org","b.example.org"]), names(dome)
assert names(attic) == ["archive.example.org","old-archive.example.org"] and names(other) == names(camera) == []
with connect() as db: assert {f["value"] for f in dots.stored(db,tenant)[camera] if f["attribute"] == "address"} == {"192.0.2.47"}

# A name with another address, and a device with another name, stay the same records.
holds["dns/hosts"][0] = "192.0.2.41 dome.example.org"; holds["dhcp/hosts"][0] = "02:00:00:00:00:07,192.0.2.47,sky-camera"; again = {r["external"]:r for r in look()["rows"]}
assert again["dome.example.org A"]["ref"] == rows["dome.example.org A"]["ref"] and again["02:00:00:00:00:07"]["ref"] == rows["02:00:00:00:00:07"]["ref"] and again["02:00:00:00:00:07"]["name"] == "sky-camera"
for _ in range(30):
    # Another reading may still be on its way.
    if "dome.example.org" in names(attic): break
    time.sleep(.3)
assert "dome.example.org" in names(attic) and "dome.example.org" not in names(dome)

# A Pi-hole without a password needs none. Too many lines, or lines that make no sense, do no harm.
now["password"] = ""; assert "8 names" in join(endpoint=address,replace=True,secret="")["message"]; now["password"] = key; assert "does not accept" in join(502,replace=True,secret="")["detail"]
holds["dns/hosts"][:] = ["",5,"192.0.2.40","# only words","192.0.2.40 *.example.org","x"*400+" y"]; holds["dns/cnameRecords"][:] = [",,","a","a,a b"]; holds["dhcp/hosts"][:] = [",",None]
now["password"] = ""; assert [r["name"] for r in look()["rows"]] == ["*.example.org"]
assert not open_now and {m for m,_ in asked} == {"POST","GET","DELETE"} and {p for m,p in asked if m != "GET"} == {"/api/auth"} and {p for m,p in asked if m == "GET"} == {"/api/config/"+p for p in holds}, "only three lists, never lookups or visitors"
assert len(call("GET","/inventory")["item"]) == items; assert "removed" in store("connection",cluster="dome",action="disconnect")["message"]
print("PASS Pi-hole: names and fixed addresses belong to the right machine, and nothing else is asked")
