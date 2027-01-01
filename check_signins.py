"""An invented observatory club signs in to its applications with one account. The answers are those of the real program, version 2026.11.1."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.mkdir(private.name+"/authentik",0o700)
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,AUTHENTIK_PRIVATE_DIR=private.name+"/authentik",ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from api import app, connect
from apps import authentik
import applications
from core import dots
import public_names
import signins

client, key, asked = TestClient(app), uuid4().hex, []
one = lambda name,url,provider=7,**more:dict(pk=uuid4().hex,name=name,slug=name.lower().replace(" ","-"),provider=provider,provider_obj=dict(pk=provider,name="Provider "+key,verbose_name="OAuth2/OpenID Provider") if provider else None,
    launch_url=url,meta_launch_url="",meta_description="secret "+key,group="",meta_hide=False)|more
CLUB = [one("Telescope booking","https://Booking.example.org/login"),one("Star chat","https://chat.example.org"),one("Dome lamp","https://lamp.example.org/"),one("Handbook","https://handbook.example.org",None),one("Command line",None)]
now = dict(status=200,odd=None,old=False,rows=CLUB)


class Door(BaseHTTPRequestHandler):
    def any(self):
        url = urlsplit(self.path); asked.append((self.command,self.path))
        def say(status, body):
            self.send_response(status); self.end_headers(); self.wfile.write(body if isinstance(body,bytes) else json.dumps(body).encode())
        if now["status"] != 200: return say(now["status"],{})
        if now["odd"] is not None: return say(200,now["odd"])
        if self.headers.get("authorization") != "Bearer "+key: return say(403,{"detail":"Token invalid/expired"})
        q = dict(p.split("=") for p in url.query.split("&")); n, size = int(q["page"]), 2 if q["page_size"] == "100" else 1
        if url.path == "/api/v3/core/applications/@accessible/": return say(404,{"detail":"No Application matches the given query."}) if now["old"] else say(200,{"pagination":{"next":0},"results":[]})
        if url.path == "/api/v3/core/applications/": return say(200,{"pagination":{"next":n+1 if n*size < len(now["rows"]) else 0,"count":len(now["rows"])},"results":now["rows"][(n-1)*size:n*size]})
        return say(404,b"404")
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = any

    def log_message(self, *_): pass


server = ThreadingHTTPServer(("127.0.0.1",0),Door); threading.Thread(target=server.serve_forever,daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


mine = lambda:next(a for a in call("GET","/apps")["apps"] if a["id"] == "authentik")
store = lambda path,code=200,**body:call("POST","/apps/authentik/"+path,dict(revision=mine()["revision"],**body),code)
join = lambda code=200,**v:store("connect",code,**(dict(endpoint=address,cluster="club",secret=key,open=True)|v))
def save(kind="item", **body):
    return call("POST","/inventory",dict(dict(reason="Checked"),**body,kind=kind,revision=call("GET","/inventory")["revision"])).get("ref")
tie = lambda s,name,t:save("relation",subject=s,target=t,name=name)

# Every failure is one sentence, and nothing is saved.
store("install"); before = len(asked); assert "no encryption" in join(409,open=False)["detail"] and len(asked) == before
for how,says in ((dict(secret="wrong"),"does not accept this sign-in"),(dict(status=404),"not as Authentik does"),(dict(odd=b"<html>"),"not as Authentik does"),(dict(odd={"a":1}),"not as Authentik does"),(dict(old=True),"2026.11 or newer"),(dict(rows=[]),"Can view Application")):
    now.update({k:v for k,v in how.items() if k in now}); said = join(502,**{k:v for k,v in how.items() if k not in now})["detail"]; now.update(status=200,odd=None,old=False,rows=CLUB)
    assert says in said and key not in said and "127.0.0.1" not in said, said
assert authentik.connections() == {} and not mine()["enabled"]
assert authentik.validate(dict(endpoint="https://login.example.org/if/admin/#/core/applications",cluster="a",secret="x"))["endpoint"] == "https://login.example.org"

# Connected. Only reading requests, only the list, and nothing but names and web names is kept. A link without a sign-in does not count.
assert "4 applications" in join()["message"]; assert {m for m,_ in asked} == {"GET"} and {urlsplit(p).path for _,p in asked} == {"/api/v3/core/applications/","/api/v3/core/applications/@accessible/"}
with connect() as db:
    row = signins.last(db,tenant,"authentik","club"); assert row["apps"] == [dict(host="",name="Command line"),dict(host="booking.example.org",name="Telescope booking"),dict(host="chat.example.org",name="Star chat"),dict(host="lamp.example.org",name="Dome lamp")], row
    assert key not in json.dumps(row["apps"]) and row["door"] == "127.0.0.1"
rowsof = lambda:connect().execute("SELECT count(*) AS n FROM signin_reading WHERE tenant=%s",(tenant,)).fetchone()["n"]
signins.refresh(connect,tenant,force=True); assert rowsof() == 1, "the same answer adds no row"
n = len(asked); signins.refresh(connect,tenant); assert len(asked) == n, "once a day"

# One machine answers for the booking, the chat and the sign-in, another one for the lamp. Tools reported that before.
host, small = save(name="north01",category="Host"), save(name="shed01",category="Host")
where = {"booking.example.org":host,"chat.example.org":host,"login.example.org":host,"lamp.example.org":small}
real = authentik.config
opened = patch.object(authentik,"connections",lambda:{"club":dict(authentik_saved,endpoint="https://login.example.org")})
authentik_saved = real("club")
names = patch.object(public_names,"known",lambda *_:{n:dict(item=k,answers=True,source="Gate") for n,k in where.items()})
later = patch.object(dots,"later",lambda *_:None)
answer = patch.object(authentik,"signins",lambda s:[dict(name=r["name"],host=urlsplit(r["launch_url"] or "").hostname or "") for r in now["rows"] if r["provider"]])
with opened, names, later, answer:
    signins.refresh(connect,tenant,force=True); show = lambda by="guide":call("GET","/inventory/applications",by=by)
    first = show(); assert {(a["software"],a["machine_name"]) for a in first["applications"]} == {("Telescope booking","north01"),("Star chat","north01"),("Authentik","north01"),("Dome lamp","shed01")} and first["nowhere"] == [], first
    assert show("visitor")["applications"] == [] and show("visitor")["nowhere"] == []
    del where["lamp.example.org"]; assert show()["nowhere"] == ["Dome lamp"]; where["lamp.example.org"] = small
    # Accepting one creates one CI. The next reading asks nothing about it again.
    make = lambda software,name,machine=host:call("POST","/inventory/applications",dict(machine=machine,software=software,name=name,purpose="For the club"))["item"]
    booking, gate = make("Telescope booking","Telescope booking"), make("Authentik","Sign-in program"); count = len(call("GET","/inventory")["item"])
    signins.refresh(connect,tenant,force=True); assert {a["software"] for a in show()["applications"]} == {"Star chat","Dome lamp"} and len(call("GET","/inventory")["item"]) == count
    # The lamp is the only one on its machine and has a CI under another name. It is the same, so nothing is asked twice.
    lamp = save(name="Light above the lens",category="Application",reason="Light"); tie(lamp,"runs-on",small); assert {a["software"] for a in show()["applications"]} == {"Star chat"}
    # Something that is known under another name is not asked about, if a person wrote its address down.
    chat = save(name="Night talk",category="Application",fields=dict(web_addresses="chat.example.org")); assert show()["applications"] == []
    # Whether they need the sign-in is a question with a warning, and no dependency is saved without an answer.
    dots.refresh(connect,tenant)
    asks = lambda:{(c["subject_name"],c["name"],c["target_name"]):c for c in call("GET","/inventory/connections")["connections"]}
    now_ = asks(); assert set(now_) == {("Telescope booking","depends-on","Sign-in program"),("Night talk","depends-on","Sign-in program"),("Light above the lens","depends-on","Sign-in program")} and all("emergency account" in c["ask"] for c in now_.values()), now_
    assert not any(e["name"] == "depends-on" for e in call("GET","/inventory")["relation"].values())
    pair = lambda s:dict(subject=s,target=gate,name="depends-on")
    call("POST","/inventory/connections",dict(pairs=[pair(booking)],accept=True)); call("POST","/inventory/connections",dict(pairs=[pair(chat),pair(lamp)],accept=False)); assert asks() == {}
    assert [e["subject"] for e in call("GET","/inventory")["relation"].values() if e["active"] and e["name"] == "depends-on"] == [booking]
    # It does not answer: what was known stays, and the failure is noted once.
    n = rowsof()
    with patch.object(authentik,"signins",side_effect=OSError(key)):
        signins.refresh(connect,tenant,force=True); signins.refresh(connect,tenant,force=True)
    assert rowsof() == n+1
    with connect() as db: assert "booking.example.org" in signins.known(db,tenant)
# Paused or removed: nothing is suggested, and the token is gone.
store("connection",cluster="club",action="disconnect"); assert authentik.connections() == {} and call("GET","/inventory/applications")["nowhere"] == []
# Rooksaga works without this connection, and its page says so. A token that expires would get a new key.
ways = " ".join(t if isinstance(t,str) else " ".join(t) for _,t in authentik.manifest["about"]["steps"]); assert all(w in ways for w in ("an extra","Switch off Expiring","Can view Application")), ways
server.shutdown(); print("PASS signins")
