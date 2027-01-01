"""An invented stargazing club gives names at home with AdGuard Home. The answers are those of the real program, version 1.0.3, with
invented names. A small server gives them back and notes what it was asked."""
import base64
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
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ADGUARD_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from api import app, connect
from apps import adguard
from core import dots

client = TestClient(app)
key, asked = uuid4().hex, []
line = lambda name,to,**more:dict(domain=name,answer=to,enabled=True)|more
FIRST = [line("Dome.example.org","192.0.2.40"),line("map.example.org","dome.example.org"),line("*.club.example.org","192.0.2.41"),line("star.example.org","2001:db8::7"),
         line("keep.example.org","A"),line("dome.example.org","192.0.2.42"),line("old.example.org","192.0.2.40",enabled=False)]
now = dict(status=200,body=FIRST)


class Guard(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append((self.command,self.path)); right = self.headers.get("authorization") == "Basic "+base64.b64encode(f"guide:{key}".encode()).decode()
        self.send_response(now["status"] if right else 401); self.end_headers()
        if right: self.wfile.write(now["body"] if isinstance(now["body"],bytes) else json.dumps(now["body"]).encode())
    do_POST = do_PUT = do_DELETE = do_GET

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Guard); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def store(path, code=200, **body):
    return call("POST","/apps/adguard/"+path,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "adguard")["revision"],**body),code)


def join(code=200, **v):
    return store("connect",code,**(dict(endpoint=address,cluster="club",user="guide",secret=key,open=True)|v))


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def names(ref):
    dots.refresh(connect,tenant)
    return sorted(f["value"] for f in call("GET","/inventory/dots/"+ref)["facts"] if f["attribute"] == "local_names")


def rows(): return {r["external"]:r for r in call("POST","/inventory/discover?provider=adguard",{})["rows"]}


store("install"); assert "no encryption" in join(409,open=False)["detail"] and not asked; join(422,user=""); join(422,secret="")
for change,words in ((dict(secret="wrong"),"does not accept this sign-in"),(dict(status=404),"not as AdGuard Home does"),(dict(body=b"<html>"),"not as AdGuard Home does"),(dict(body={"a":1}),"not as AdGuard Home does"),(dict(body=[1]),"not as AdGuard Home does")):
    now.update({k:v for k,v in change.items() if k in now}); said = join(502,**{k:v for k,v in change.items() if k not in now})["detail"]; now.update(status=200,body=FIRST)
    assert words in said and key not in said and "127.0.0.1" not in said, said
gone = ThreadingHTTPServer(("127.0.0.1",0),Guard); gone.server_close(); assert "Cannot reach" in join(502,endpoint=f"http://127.0.0.1:{gone.server_port}")["detail"]
assert "5 names" in join()["message"] and adguard.discover(adguard.config("club"))[1]["Switched off there"] == "1"
assert key not in "".join(open(os.path.join(private.name,f),"rb").read().decode("latin-1") for f in os.listdir(private.name))

# A name belongs to the machine that it leads to, also over another name. It is no CI and no task.
dome, hut = (save(name=n,category="Host",fields=dict(address=a)) for n,a in (("north","192.0.2.40"),("hut","192.0.2.41"))); items = len(call("GET","/inventory")["item"])
first = rows(); assert set(first) == {"dome.example.org A","dome.example.org A 2","map.example.org CNAME","*.club.example.org A","star.example.org AAAA"} and not [t for t in call("GET","/tasks")["tasks"] if t["kind"] != "repairs"], set(first)
assert names(dome) == ["dome.example.org","map.example.org"] and names(hut) == ["*.club.example.org"], (names(dome),names(hut))

# With another address it stays the same record. What was deleted or switched off there is gone here.
now["body"] = [line("map.example.org","hut.example.org"),line("hut.example.org","192.0.2.41"),line("dome.example.org","192.0.2.40",enabled=False)]
again = rows(); assert set(again) == {"map.example.org CNAME","hut.example.org A"} and again["map.example.org CNAME"]["ref"] == first["map.example.org CNAME"]["ref"]
for _ in range(30):
    # Another reading may still be on its way.
    if names(hut) == ["hut.example.org","map.example.org"]: break
    time.sleep(.3)
assert names(hut) == ["hut.example.org","map.example.org"] and names(dome) == []
now["body"] = None; assert rows() == {}
assert set(asked) == {("GET","/control/rewrite/list")} and len(call("GET","/inventory")["item"]) == items, "one list, and nothing is written"
assert "removed" in store("connection",cluster="club",action="disconnect")["message"]
print("PASS AdGuard Home: names belong to the right machine, and nothing else is asked")
