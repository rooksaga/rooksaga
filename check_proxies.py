"""An invented observatory shows its websites through Nginx Proxy Manager and Traefik. The answers are those of the real programs,
versions 2.17.1 and 3.8.3, with invented names. A small server gives them back and notes what it was asked."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,NPM_PRIVATE_DIR=private.name+"/npm",TRAEFIK_PRIVATE_DIR=private.name+"/traefik",ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
for folder in ("npm","traefik"): os.mkdir(private.name+"/"+folder,0o700)
from api import app, connect
from apps import npm, traefik
from apps.web import Web
from core import dots

client = TestClient(app)
key, bearer, asked = uuid4().hex, uuid4().hex, []
site = lambda n,names,host,port,scheme="http",**more:dict(id=n,domain_names=names,forward_host=host,forward_port=port,forward_scheme=scheme,enabled=True,advanced_config="auth "+key,meta={"dns":key},locations=None)|more
NPM = {"proxy-hosts":[site(1,["Album.example.org","photos.example.org"],"192.0.2.40",2283),site(2,["rests.example.org"],"files",443,"https",enabled=False),site(3,["gate.example.org"],"127.0.0.1",81),site(4,[],"192.0.2.40",1)],
       "redirection-hosts":[dict(id=1,domain_names=["old.example.org"],forward_domain_name="album.example.org",forward_scheme="auto",enabled=True)],
       "streams":[dict(id=1,incoming_port=2222,forwarding_host="192.0.2.41",forwarding_port=22,tcp_forwarding=True,udp_forwarding=False,enabled=True)]}
router = lambda name,rule,service,provider="file",**more:dict(name=name+"@"+provider,rule=rule,service=service,provider=provider,status="enabled",entryPoints=["web"])|more
service = lambda name,*to,provider="file":dict(name=name+"@"+provider,provider=provider,status="enabled",type="loadbalancer",loadBalancer=dict(servers=[{"url":t} if "//" in t else {"address":t} for t in to]))
TRAEFIK = {"http/routers":[router("album","Host(`album.example.org`) || Host(`photos.example.org`)","album"),router("album-secure","Host(`album.example.org`) || Host(`photos.example.org`)","album",tls={}),router("api","PathPrefix(`/api`)","api@internal","internal"),
                           router("broken","Host(`broken.example.org`)","nothere",status="disabled",error=["the service does not exist"]),router("many","HostRegexp(`^.+\\.club\\.example\\.org$`)","album"),router("pair",'Host("pair.example.org") && !Host(`not.example.org`)',"pair"),
                           router("chess","Host(`chess.example.org`)","chess","docker"),router("circle","Host(`circle.example.org`)","circle"),*[router(f"x{n:03}",f"Host(`x{n}.example.org`)","far") for n in range(100)]],
           "http/services":[service("album","http://192.0.2.40:2283"),service("hut","https://192.0.2.41"),service("far","http://192.0.2.77"),dict(name="pair@file",provider="file",weighted=dict(services=[dict(name="album",weight=3),dict(name="hut",weight=1)])),
                            dict(name="circle@file",provider="file",weighted=dict(services=[dict(name="circle",weight=1)])),service("chess","http://172.18.0.5:80",provider="docker"),dict(name="api@internal",provider="internal")],
           "tcp/routers":[router("ssh","HostSNI(`*`)","ssh")],"tcp/services":[service("ssh","192.0.2.41:22")]}
now = dict(status=200,odd=None,second=False,closed=())


class Gate(BaseHTTPRequestHandler):
    def say(self, status, body):
        self.send_response(status); self.end_headers(); self.wfile.write(body if isinstance(body,bytes) else json.dumps(body).encode())

    def any(self):
        sent, url = self.rfile.read(int(self.headers.get("content-length") or 0)), urlsplit(self.path); asked.append((self.command,url.path)); part = url.path.removeprefix("/api/nginx/")
        if now["status"] != 200: return self.say(now["status"],{})
        if now["odd"] is not None: return self.say(200,now["odd"])
        if (self.command,url.path) == ("POST","/api/tokens"):
            if json.loads(sent) != {"identity":"reader@example.org","secret":key}: return self.say(400,{"error":{"code":400,"message":"Invalid email or password"}})
            return self.say(200,{"requires_2fa":True,"challenge_token":"x"} if now["second"] else {"token":bearer,"expires":"2030-01-01T00:00:00Z"})
        if self.command == "GET" and part in NPM:
            return self.say(403,{"error":{"code":403,"message":"Permission Denied"}}) if self.headers.get("authorization") != "Bearer "+bearer or part in now["closed"] else self.say(200,NPM[part])
        part = url.path.removeprefix("/api/")
        if self.command == "GET" and part in TRAEFIK:
            if self.headers.get("authorization") != "Basic "+base64.b64encode(f"guide:{key}".encode()).decode(): return self.say(401,{})
            q = {k:int(v[0]) for k,v in parse_qs(url.query).items()}; return self.say(200,TRAEFIK[part][(q["page"]-1)*q["per_page"]:q["page"]*q["per_page"]])
        return self.say(404,b"404 page not found")
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = any

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Gate); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"
WHO = dict(npm="reader@example.org",traefik="guide")


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def store(tool, path, code=200, **body):
    return call("POST",f"/apps/{tool}/{path}",dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == tool)["revision"],**body),code)


def join(tool, code=200, **v):
    return store(tool,"connect",code,**(dict(endpoint=address,cluster="gate",user=WHO[tool],secret=key,open=True)|v))


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def rows(tool): return {("port " if r["fields"].get("kind") == "port" else "")+r["external"]:r for r in call("POST",f"/inventory/discover?provider={tool}",{})["rows"]}


def sites(ref, tool):
    with connect() as db: return sorted(f["value"] for f in dots.stored(db,tenant).get(ref,[]) if f["attribute"] == "domains" and f["source"].startswith(tool))


for tool,label in (("npm","Nginx Proxy Manager"),("traefik","Traefik")):
    store(tool,"install"); before = len(asked); assert "no encryption" in join(tool,409,open=False)["detail"] and len(asked) == before
    for change,words in ((dict(secret="wrong"),"does not accept this sign-in"),(dict(status=404),f"not as {label} does"),(dict(odd=b"<html>"),f"not as {label} does"),(dict(odd={"a":1}),f"not as {label} does")):
        now.update({k:v for k,v in change.items() if k in now}); said = join(tool,502,**{k:v for k,v in change.items() if k not in now})["detail"]; now.update(status=200,odd=None)
        assert words in said and key not in said and "127.0.0.1" not in said, said
    gone = ThreadingHTTPServer(("127.0.0.1",0),Gate); gone.server_close(); assert "Cannot reach" in join(tool,502,endpoint=f"http://127.0.0.1:{gone.server_port}")["detail"]
# Nginx Proxy Manager: a second factor, and a user who may not see everything.
now["second"] = True; assert "second factor" in join("npm",502)["detail"]; now["second"] = False
now["closed"] = ("proxy-hosts",); assert "View Only for Proxy Hosts" in join("npm",502)["detail"]
now["closed"] = ("streams",); assert "3 websites" in join("npm")["message"]; assert npm.discover(npm.config("gate"))[1]["Hidden from this user"] == "Streams"; now["closed"] = ()
assert "104 websites" in (told := join("traefik",endpoint=address+"/dashboard/")["message"]), told
assert key not in "".join(open(os.path.join(at,f),"rb").read().decode("latin-1") for at,_,files in os.walk(private.name) for f in files)

# From here on both programs run on the gate, 192.0.2.5. The small server still answers for them.
HERE, really = "192.0.2.5", Web.opened
Web.opened = lambda self,settings,**how:really(self,dict(settings,endpoint=address),**how)
for tool in (npm,traefik): tool.config = lambda alias="",saved=tool.config:dict(saved(alias),endpoint=f"http://{HERE}:81")

# A website belongs to the machine that gets the requests. It is no CI and no task. Own settings and entries that are switched off are left out.
album, hut, gate = (save(name=n,category="Host",fields=dict(address=a)) for n,a in (("north","192.0.2.40"),("hut","192.0.2.41"),("gate",HERE))); items = len(call("GET","/inventory")["item"])
one, two = rows("npm"), rows("traefik"); assert key not in json.dumps(one) and "rests" not in json.dumps(one) and "broken" not in json.dumps(two) and "not.example.org" not in json.dumps(two)
assert one["port 1"]["fields"] == dict(backend="192.0.2.41",port=22,kind="port") and one["1"]["fields"] == dict(domains="album.example.org, photos.example.org",kind="proxy",backend="192.0.2.40",port=2283,protocol="http"), one["1"]["fields"]
assert one["to 1"]["fields"] == dict(domains="old.example.org",kind="redirect",redirects_to="album.example.org"), one["to 1"]["fields"]
assert "album-secure@file" not in two and "circle@file" not in two and two["pair@file 2"]["fields"]["backend"] == "192.0.2.41" and two["port ssh@file"]["fields"] == dict(backend="192.0.2.41",port=22,kind="port") and "x099@file" in two
assert two["chess@docker"]["fields"] == dict(domains="chess.example.org",kind="proxy",backend=HERE,protocol="http"), "a container is found on the machine it runs on"
dots.refresh(connect,tenant)
assert sites(album,"Nginx") == ["album.example.org","photos.example.org"] and sites(album,"Traefik") == ["album.example.org","pair.example.org","photos.example.org"] and sites(hut,"Traefik") == ["pair.example.org"]
assert sites(gate,"Nginx") == ["gate.example.org"] and sites(gate,"Traefik") == ["chess.example.org"], (sites(gate,"Nginx"),sites(gate,"Traefik"))
assert not call("GET","/tasks")["tasks"] or all(t["kind"] != "finding" for t in call("GET","/tasks")["tasks"]), call("GET","/tasks")["tasks"]

# The proxy routes to the machine behind it. Rooksaga suggests that, and never that a machine routes to itself.
with connect() as db:
    from core.inventory import resolve, snapshot
    state, facts = snapshot(db,tenant), dots.stored(db,tenant); resolve(state)
wanted = {(c["subject"],c["name"],c["target"]) for c in dots.connections(state,facts)}; assert (gate,"routes-to",album) in wanted and not any(s == t for s,_,t in wanted), wanted

# A website with another machine or another name stays the same record.
web_one = lambda:next(r for r in call("POST","/inventory/discover?provider=npm",{})["rows"] if r["external"] == "1" and r["source"] == "npm_websites")
was = web_one(); NPM["proxy-hosts"][0] = site(1,["pictures.example.org"],"192.0.2.41",80); now_ = web_one(); assert now_["ref"] == was["ref"] and now_["name"] == "pictures.example.org"
for _ in range(30):
    # Another reading may still be on its way.
    dots.refresh(connect,tenant)
    if "pictures.example.org" in sites(hut,"Nginx"): break
    time.sleep(.3)
assert "pictures.example.org" in sites(hut,"Nginx") and sites(album,"Nginx") == []
assert {p for m,p in asked if m != "GET"} == {"/api/tokens"} and {p for m,p in asked if m == "GET"} == {"/api/nginx/"+p for p in NPM} | {"/api/"+p for p in TRAEFIK}, "only lists, and nothing is written"
assert len(call("GET","/inventory")["item"]) == items
for tool in WHO: assert "removed" in store(tool,"connection",cluster="gate",action="disconnect")["message"]
print("PASS Nginx Proxy Manager and Traefik: websites belong to the right machine, and nothing is written")
