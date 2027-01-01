"""An invented club asks whether Rooksaga reaches its tools. Every step can fail, and each failure says what to do."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket
import tempfile
import threading
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ADGUARD_PRIVATE_DIR=private.name,SNMP_PRIVATE_DIR=private.name,LOKI_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","editor"),("visitor","reader"))}))
from api import app
from apps import adguard, snmp
from core import reach

client = TestClient(app)
key, asked, now = uuid4().hex, [], dict(status=200,body=b"[]")


class Tool(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append(self.path); self.send_response(now["status"]); self.end_headers(); self.wfile.write(now["body"])

    def log_message(self, *_): pass


# The tool runs on the address that this container has in its network, so that it is neither "localhost" nor another machine.
own = socket.gethostbyname(socket.gethostname())
server = ThreadingHTTPServer((own,0),Tool); threading.Thread(target=server.serve_forever,daemon=True).start()
with socket.socket() as s:
    s.bind((own,0)); shut = s.getsockname()[1]
real, at = reach.networks, lambda host,port=server.server_port:f"http://{host}:{port}"


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    assert key not in r.text
    return r.json()


def store(name="adguard"):
    return next(a for a in call("GET","/apps")["apps"] if a["id"] == name)


def saved(address, alias="club"):
    """As if it was reached before. A connection that never worked cannot be saved."""
    adguard.save_key(dict(endpoint=address,cluster=alias,user="guide",secret=key,ca=""))


def asks(address):
    saved(address); r = call("POST","/apps/adguard/reach",dict(connection="club"))
    assert [s["step"] for s in r["steps"]] == ["name","port","answer"]
    return r["reached"], next((s for s in r["steps"] if s["ok"] is False),None), r["steps"]


def join(address, code=502):
    saved("http://192.0.2.99")
    return call("POST","/apps/adguard/connect",dict(revision=store()["revision"],endpoint=address,cluster="new",user="guide",secret=key,open=True),code).get("detail","")


# The container really sees a network of its own. For the other cases it is put aside, because the invented tool lives in it.
from ipaddress import ip_address
assert any(ip_address(own) in n for n in real()), real()
reach.networks = lambda:[]
reach.PATIENCE = .5

call("POST","/apps/adguard/install",dict(revision=0)); assert store()["reach"] == []
good, wrong, steps = asks(at(own)); assert good and not wrong and "0 records are visible" in steps[2]["says"] and store()["reach"] == [dict(connection="club",endpoint=at(own))]
# Name.
for name,words in (("dome.invalid",("no address","No DNS server")),("nas.local",(".local do not work",))):
    good, wrong, steps = asks(at(name)); assert not good and wrong["step"] == "name" and any(w in wrong["says"] for w in words), wrong
    assert steps[1]["ok"] is None and "Not tried" in steps[2]["says"] and any(w in join(at(name)) for w in words)
# Port. “localhost” is the container, and an address in its own network never leaves the server.
good, wrong, _ = asks(at(own,shut)); assert wrong["step"] == "port" and "nothing is open on TCP port" in wrong["says"] and str(shut) in join(at(own,shut))
for here in ("localhost","127.0.0.1"):
    assert "address of the server" in asks(at(here,shut))[1]["says"] and "address of the server" in join(at(here,shut))
reach.networks = real; assert "small network that Docker made" in asks(at(own,shut))[1]["says"]; reach.networks = lambda:[]
says = reach.closed("silent","dome","192.0.2.40","443",None,"AdGuard Home"); assert "firewall" in says and "192.0.2.40, TCP port 443" in says
assert "no way" in reach.closed("away","dome","192.0.2.40","443",None,"AdGuard Home")
# Answer.
for change,words in ((dict(status=401),"does not accept this sign-in"),(dict(status=404),"not as AdGuard Home does"),(dict(status=500),"error 500"),(dict(body=b"<html>"),"not as AdGuard Home does")):
    now.update(change); good, wrong, steps = asks(at(own)); now.update(status=200,body=b"[]")
    assert wrong["step"] == "answer" and steps[1]["ok"] and words in wrong["says"], wrong
# The log server refuses "localhost" before anything is asked, and says the same.
call("POST","/apps/loki/install",dict(revision=0)); assert "address of the server" in call("POST","/apps/loki/connect",dict(revision=store("loki")["revision"],endpoint="http://localhost:3100"),422)["detail"]
# Only the address of this connection, and only for those who may change connections.
saved(at(own),"other"); asked.clear(); call("POST","/apps/adguard/reach",dict(connection="other")); assert asked
asked.clear()
call("POST","/apps/adguard/reach",dict(connection="stranger"),404); call("POST","/apps/none/reach",dict(connection=""),404)
call("POST","/apps/adguard/reach",dict(connection="other",endpoint=at(own)),422)
for who in ("helper","visitor"):
    call("POST","/apps/adguard/reach",dict(connection="other"),403,who); assert "reach" not in next(a for a in call("GET","/apps",by=who)["apps"] if a["id"] == "adguard")
assert not asked

# Over UDP a closed way looks like silence. A device that says hello is open, and the words name the firewall and the port.
class Device(threading.Thread):
    def run(self):
        self.on = socket.socket(socket.AF_INET,socket.SOCK_DGRAM); self.on.bind((own,0)); ready.set()
        data, back = self.on.recvfrom(2000); assert data == reach.WHO; self.on.sendto(b"0",back)

ready = threading.Event(); device = Device(daemon=True); device.start(); ready.wait()
assert reach.outside(snmp,f"{own}:{device.on.getsockname()[1]}")[1] is True
quiet = socket.socket(socket.AF_INET,socket.SOCK_DGRAM); quiet.bind((own,0)); known, way = reach.outside(snmp,f"{own}:{quiet.getsockname()[1]}")
assert way is None and known[-1]["ok"] is False and "UDP port" in known[-1]["says"] and "firewall" in known[-1]["says"]
assert reach.outside(snmp,f"{own}:{shut}")[1] is False
assert reach.place("star-archive",161) == ("star-archive",161) and reach.place("https://dome.example.org/x") == ("dome.example.org",443)
print("Reach: name, port and answer are told apart, each with what to do, only for administrators and only for saved addresses.")
