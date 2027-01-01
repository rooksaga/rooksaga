"""An invented stargazing club watches its machines with Uptime Kuma. The answers are those of the real program, version 2.5.13
and 1.23.16, with invented checks. A small server gives them back and notes what it was asked."""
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
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,UPTIMEKUMA_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from core import live
from api import app, connect
from apps import uptimekuma

client = TestClient(app)
key, asked, page = "uk1_"+uuid4().hex, [], dict(status=200,text="",to="")
ROW = 'monitor_status{%smonitor_name="%s",monitor_type="%s",monitor_url="%s",monitor_hostname="%s",monitor_port="%s"} %s'
CHECKS = [(1,"Sky album","http","http://localhost:3001/","null","null",1),(3,"Dome host","ping","null","192.0.2.40","null",1),(7,"Dome","group","null","null","null",2),
          (8,"Ümlaut café","http","https://club.example.org","null","null",0),(5,"Archive","port","null","192.0.2.41","22",0),(2,'Star map \\"old\\", copy',"http","http://192.0.2.40:8080/map?a=1","null","null",0),
          (10,"Resting page","http","http://192.0.2.43/","null","null",3),(6,"Nightly copy","push","null","null","null",0)]


def text(rows, numbered=True, more=()):
    return "\n".join(["# HELP monitor_status Monitor Status (1 = UP, 0= DOWN, 2= PENDING, 3= MAINTENANCE)","# TYPE monitor_status gauge",'nodejs_version_info{version="v22.23.5",major="22",minor="23",patch="5"} 1',
        *[ROW % (f'monitor_id="{r[0]}",' if numbered else "",*r[1:]) for r in rows],*more,'app_version{version="2.5.13",major="2",minor="5",patch="13"} 1'])


class Kuma(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append((self.command,self.path))
        right = self.headers.get("authorization") == "Basic "+base64.b64encode(f":{key}".encode()).decode()
        self.send_response(page["status"] if right else 401)
        if page["to"]: self.send_header("location",page["to"])
        self.end_headers(); self.wfile.write(page["text"].encode() if right else b"")
    do_POST = do_PUT = do_DELETE = do_GET

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Kuma); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def store(path, code=200, by="guide", **body):
    revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "uptimekuma")["revision"]
    return call("POST","/apps/uptimekuma/"+path,dict(revision=revision,**body),code,by)


def join(code=200, **v):
    return store("connect",code,**(dict(endpoint=address,cluster="dome",secret=key,open=True)|v))


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


page["text"] = text(CHECKS,more=['monitor_cert_days_remaining{monitor_id="8",monitor_name="Ümlaut café",monitor_type="http",monitor_url="https://club.example.org",monitor_hostname="null",monitor_port="null"} 6'])
store("install"); store("connect",403,by="visitor",endpoint=address,cluster="dome",secret=key,open=True)
# Without encryption a person agrees first. Until then nothing is sent and nothing is saved.
for v in (dict(open=False),dict(open="yes")): join(409 if v["open"] is False else 422,**v)
assert not asked and "no encryption" in join(409,open=False)["detail"]
for v in (dict(endpoint="ftp://x"),dict(endpoint=address+"/../x"),dict(cluster="A b"),dict(secret=""),dict(secret=5),dict(endpoint="http://user@192.0.2.1")): join(422,**v)
assert not asked
# Each failure is one sentence that says what to do, and holds neither the address nor the key.
for change,words in ((dict(secret="wrong"),"does not accept this sign-in"),(dict(status=302,to="https://other.example/"),"sends on to another address"),(dict(status=404),"not as Uptime Kuma does"),(dict(text="<html>Hello</html>"),"not as Uptime Kuma does"),(dict(status=500),"500")):
    before = dict(page); page.update({k:v for k,v in change.items() if k in page})
    said = join(502,**{k:v for k,v in change.items() if k not in page})["detail"]; page.update(before)
    assert words in said and key not in said and "127.0.0.1" not in said and "other.example" not in said, said
gone = ThreadingHTTPServer(("127.0.0.1",0),Kuma); gone.server_close(); assert "Cannot reach" in join(502,endpoint=f"http://127.0.0.1:{gone.server_port}")["detail"]
assert uptimekuma.connections() == {}
assert "watches 5 addresses" in join()["message"], "groups and copies that report by themselves have no address"
shown = next(a for a in call("GET","/apps")["apps"] if a["id"] == "uptimekuma"); assert key not in json.dumps(shown) and shown["connections"] == [dict(cluster="dome",endpoint=address,paused=False)] and shown["fresh"]
assert "connections" not in next(a for a in call("GET","/apps",by="visitor")["apps"] if a["id"] == "uptimekuma")
assert key not in "".join(open(os.path.join(private.name,f),"rb").read().decode("latin-1") for f in os.listdir(private.name)), "the key is encrypted on the disk"
assert "already in use" in join(409)["detail"] and "another alias" in join(409,cluster="second")["detail"]

# A check is a fact about a machine that is known. It is no CI and no task.
host, archive, cafe, lamp = (save(name=n,category="Host",fields=f) for n,f in (("north",dict(address="192.0.2.40")),("attic",dict(address="192.0.2.41")),("club.example.org",{}),("lamp",dict(address="192.0.2.90"))))
tasks = len([t for t in call("GET","/tasks")["tasks"] if t["kind"] != "source"]); found = call("POST","/inventory/discover?provider=uptimekuma",{})
assert {found["plan"][r["ref"]][0] for r in found["rows"]} == {"known"} and not any(o["sure"] for o in found["offers"].values()) and len(found["rows"]) == 5, found["plan"]
names = {r["external"]:(r["name"],r["ref"],r["fields"]) for r in found["rows"]}
assert names["2"][0] == 'Star map "old", copy' and names["2"][2] == dict(backend="192.0.2.40",port=8080,protocol="http",watched_as='Star map "old" copy'), names["2"]
assert len([t for t in call("GET","/tasks")["tasks"] if t["kind"] != "source"]) == tasks
from core import dots
assert dots.refresh(connect,tenant)
facts = lambda ref:{f["attribute"]:f["value"] for f in call("GET","/inventory/dots/"+ref)["facts"] if f["source"].startswith("Uptime Kuma")}
with connect() as db: kept = {k:sorted(f["value"] for f in v if f["attribute"] == "watched_as") for k,v in dots.stored(db,tenant).items()}
assert kept[host] == ["Dome host",'Star map "old" copy'] and kept[archive] == ["Archive"] and lamp not in kept, kept
# What nobody watches is listed. The machine that has a check is not.
parts = {p["what"]:p for p in call("GET","/inventory/compared")["parts"]}; assert {r["name"] for r in parts["unwatched"]["rows"]} >= {"lamp"} and not {"north","attic"} & {r["name"] for r in parts["unwatched"]["rows"]}, parts

# How it is right now is asked at that moment.
see = lambda ref:call("GET",f"/inventory/live/{ref}/uptimekuma?connection=dome",by="visitor")["item"]
def fresh(): live._kept.clear(); live._lists.clear()
now = see(host); assert (now["state"],now["says"],now["messages"],now["silent"],now["by"]) == ("problem","1 of 2 checks fails",['Star map "old", copy: no answer'],False,"IP address"), now
now = see(archive); assert (now["state"],now["says"],now["silent"]) == ("problem","No answer",True), now
now = see(cafe); assert now["state"] == "problem" and "The certificate of Ümlaut café ends in 6 days" in now["notes"], now
assert see(lamp) is None, "a machine without a check is not known, and not healthy"
page["text"] = text([(*c[:-1],1) for c in CHECKS]); fresh(); assert see(host)["state"] == "working" and see(host)["in_maintenance"] is False
page["text"] = text([(*c[:-1],2) for c in CHECKS]); fresh(); assert see(host)["state"] == "warning"
page["text"] = text([(*c[:-1],3) for c in CHECKS]); fresh(); now = see(host); assert (now["state"],now["in_maintenance"]) == ("unknown",True) and "sends no alert" in " ".join(now["notes"])
page["status"] = 500; fresh(); assert "Could not ask" in call("GET",f"/inventory/live/{host}/uptimekuma?connection=dome")["error"]; page["status"] = 200

# A check with a new name stays the same record. In version 1 there is no number, so there it is a new one.
page["text"] = text([(3,"Dome computer","ping","null","192.0.2.40","null",1)]); again, = call("POST","/inventory/discover?provider=uptimekuma",{})["rows"]
assert again["ref"] == names["3"][1] and again["name"] == "Dome computer"
page["text"] = text([(3,"Dome computer","ping","null","192.0.2.40","null",1)],numbered=False); old, = call("POST","/inventory/discover?provider=uptimekuma",{})["rows"]; assert old["external"] == "Dome computer"
# A check that is gone there is gone here with the next reading.
page["text"] = text([]); fresh()
for _ in range(30):
    # Another reading may still be on its way.
    dots.refresh(connect,tenant)
    with connect() as db: left = dots.having(dots.stored(db,tenant),"watched_as")
    if not left: break
    time.sleep(.3)
assert not left
assert {a for a in asked} == {("GET","/metrics")}, "reads one page and never writes"
assert "removed" in store("connection",cluster="dome",action="disconnect")["message"] and uptimekuma.connections() == {}
print("PASS Uptime Kuma: what is watched, how it is now, and nothing is written")
