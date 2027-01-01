"""Run inside a disposable app container with a migrated test database."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

import tempfile
private = tempfile.TemporaryDirectory()
os.environ["NODE64_PRIVATE_DIR"] = private.name
import httpx
from fastapi.testclient import TestClient

tenant = uuid4().hex
token = uuid4().hex
accounts = {name: {"tenant": tenant if name != "guest" else "other", "token": token, "role": "reviewer"}
            for name in ("guide", "guest", "viewer")}
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:guide", APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts), OPENROUTER_API_KEY="fixture-secret")
from api import app
from core import appstate

client = TestClient(app)
assert client.get("/apps").status_code == 401
client.auth = ("guide", token)


def catalog():
    response = client.get("/apps")
    assert response.status_code == 200 and "fixture-secret" not in response.text
    return {entry["id"]: entry for entry in response.json()["apps"]}


def send(action, status=200, settings=None, key="openrouter", revision=None):
    if revision is None:
        revision = catalog()["openrouter"]["revision"]
    response = client.post("/apps/" + key + "/" + action, headers={"X-Rooksaga": "1"},
                           json={"revision": revision, "settings": settings or {}})
    assert response.status_code == status, (action, response.text)
    assert "fixture-secret" not in response.text
    return response.json()


assert catalog()["basic"]["enabled"] and not catalog()["oidc"]["enabled"]
assert "Access provider" in catalog()["oidc"]["name"] and "Authentik" in catalog()["oidc"]["description"]
assert client.post("/apps/openrouter/install", json={"revision": 0}).status_code == 403
send("disable", 404, key="basic")
send("install")
send("install", 409, revision=0)
send("enable", 409)
send("configure", 422, {"model": "club/moon", "api_key": "blocked"})
send("configure", 422, {"model": "https://example.org"})
send("configure", settings={"model": "club/moon"})
with patch.dict(os.environ, OPENROUTER_API_KEY=""):
    send("enable", 409)
send("sample", 409)
send("enable")
send("backup")
saved = catalog()["openrouter"]
assert saved["enabled"] and len(saved["backups"]) == 1
snapshot_id = saved["backups"][0]["id"]


def restore(status, backup_id=snapshot_id):
    response = client.post("/apps/openrouter/restore", headers={"X-Rooksaga": "1"},
                           json={"revision": catalog()["openrouter"]["revision"],
                                 "backup_id": backup_id})
    assert response.status_code == status, response.text


client.auth = ("viewer", token)
assert "settings" not in catalog()["openrouter"]
assert "backups" not in catalog()["openrouter"]
restore(403)
send("sample", 403)
client.auth = ("guest", token)
assert not catalog()["openrouter"]["installed"]
send("install", 403)
client.auth = ("guide", token)


def offline(self, request, **kwargs):
    assert request.headers["authorization"] == "Bearer fixture-secret"
    assert request.url.host == "openrouter.ai"
    if request.method == "GET":
        assert request.url.path == "/api/v1/key"
        return httpx.Response(200, json={"data": {}}, request=request)
    assert request.url.path == "/api/v1/chat/completions"
    body = json.loads(request.content)
    assert body["model"] == "club/moon" and "fictional" in body["messages"][0]["content"]
    return httpx.Response(200, json={"choices": [{"message": {"content": "Who helps?"}}]},
                          request=request)


# Mock only outbound transport, leaving the in-process FastAPI client intact.
with patch.object(httpx.HTTPTransport, "handle_request", offline):
    send("test")
    assert send("sample")["message"] == "Who helps?"
with patch("apps.openrouter.request", side_effect=httpx.ConnectError("fixture-secret")):
    send("test", 502)
send("disable")
send("sample", 409)
send("remove")
assert not catalog()["openrouter"]["installed"]
restore(404, snapshot_id + 1000)
restore(200)
restored = catalog()["openrouter"]
assert restored["settings"] == {"model": "club/moon"} and not restored["enabled"]
send("sample", 409)
print("App lifecycle, permissions, isolation and offline provider passed")

# Fictional observatory node. No outbound traffic or real credentials.
with patch.dict(os.environ, NODE64_URL="https://observatory.invalid", NODE64_MCP_TOKEN=""):
    def node(action, status=200):
        return send(action, status, key="node64", revision=catalog()["node64"]["revision"])

    node("install")
    node("enable")
    node("sample", 409)
    mapping = {"node":"Application instance","modules":"Skip","hosts":"Host","routes":"Proxy route","records":"Skip"}
    send("configure", 422, {"node":"Unknown"}, key="node64", revision=catalog()["node64"]["revision"])
    send("configure", settings=mapping, key="node64", revision=catalog()["node64"]["revision"])
    assert catalog()["node64"]["enabled"]
    def observatory(_, request):
        assert request.url.host == "observatory.invalid"
        if request.url.path == "/api/health":
            assert request.method == "GET" and "authorization" not in request.headers
            return httpx.Response(200, json={"status":"ok","version":"1.2.3"})
        assert request.url.path == "/mcp" and request.method == "POST"
        assert "authorization" in request.headers
        body = json.loads(request.content)
        if body["method"] == "notifications/initialized":
            return httpx.Response(202)
        if body["method"] == "initialize":
            result = {"protocolVersion":"2025-06-18"}
        else:
            assert body["method"] == "tools/call" and body["params"]["name"] == "node_status"
            result = {"content":[{"type":"text","text":json.dumps({"node":{"version":"1.2.3","name":"private observatory details","uptime_seconds":7200},"modules":[{"enabled":True}]})}]}
        return httpx.Response(200, json={"id":body["id"],"result":result})

    with patch.object(httpx.HTTPTransport, "handle_request", observatory):
        assert "1.2.3" in node("test")["message"]
        with patch.dict(os.environ, NODE64_MCP_TOKEN=uuid4().hex):
            message = node("test")["message"]
            assert "verified" in message and "private" not in message
        def link(url):
            return client.post("/apps/node64/connect", headers={"X-Rooksaga":"1"},
                               json={"endpoint":url,"token":token,"revision":catalog()["node64"]["revision"]})
        assert link("https://elsewhere.invalid/mcp").status_code == 422
        address = "http://observatory.invalid/mcp"
        client.auth = ("viewer", token)
        assert link(address).status_code == 403
        client.auth = ("guide", token)
        linked = link(address)
        assert linked.status_code == 200 and "2h" in linked.text and token not in linked.text
        assert token not in str(catalog()) and catalog()["node64"]["has_key"]
        assert catalog()["node64"]["settings"] == mapping
        assert "1 modules enabled" in node("test")["message"]
        with patch.object(httpx.HTTPTransport, "handle_request", lambda *_: httpx.Response(403)):
            denied = link(address)
            assert denied.status_code == 502 and token not in denied.text
        assert "connected" in node("test")["message"]
    with patch.dict(os.environ, NODE64_URL="http://observatory.invalid"):
        assert not catalog()["node64"]["ready"]
        node("test", 409)
    node("remove")

def register_router():
    return client.post("/apps/openrouter/connect",headers={"X-Rooksaga":"1"},
                       json={"revision":catalog()["openrouter"]["revision"],"token":"fixture-secret"})


client.auth = ("viewer",token)
assert register_router().status_code==403
client.auth = ("guide",token)
with patch.dict(os.environ,OPENROUTER_API_KEY=""), patch.object(httpx.HTTPTransport,"handle_request",offline):
    assert register_router().status_code==200
    assert catalog()["openrouter"]["ready"] and not catalog()["openrouter"]["enabled"]
    send("test")
    send("remove")
    assert not catalog()["openrouter"]["ready"]

# Whatever is sent to a connect address, by whomever: no part of it comes back, and none stands in the log. This holds for each app, also a new one.
import logging
marked, noted = "marked"+uuid4().hex, []
class Note(logging.Handler):
    def emit(self, record):
        noted.append(self.format(record))
listening = Note(); logging.getLogger().addHandler(listening)
doors = sorted({r.path for r in app.routes if r.path.startswith("/apps/") and r.path.endswith("/connect")} | {f"/apps/{k}/connect" for k,a in appstate.REGISTRY.items() if hasattr(a,"connections") or hasattr(a,"connect")})
assert len(doors) > 10, doors
filled = {k:marked for k in ("token","endpoint","password","user","name","cluster","alias","secret","code","client","repository","branch","folder","provider","certificate","fingerprint","community")}
sent = [b'{"token":"'+marked.encode(),json.dumps([marked]).encode(),json.dumps(marked).encode(),json.dumps(filled).encode(),json.dumps(filled | {"revision":0}).encode(),
        json.dumps(filled | {"revision":marked}).encode(),json.dumps({"token":{marked:[marked]},"revision":0}).encode(),b'{"token":"'+marked.encode()*2000+b'"}']
with patch.object(httpx.HTTPTransport,"handle_request",offline):
    for door in doors:
        for who,codes in (("viewer",{403}),("guide",{404,409,413,422,502})):
            client.auth = (who,token)
            for body in sent:
                r = client.post(door,headers={"X-Rooksaga":"1","Content-Type":"application/json"},content=body)
                assert r.status_code in codes and marked not in r.text, (door,who,sent.index(body),r.status_code)
# The same behind the door: the app is installed, the form is right, and its server repeats the key or is not there.
client.auth = ("guide",token)
forms = dict(node64=dict(endpoint="http://observatory.invalid/mcp"),ansible=dict(repository="https://forge.invalid/club/sky",branch="main",folder="",provider="forgejo"))
def gone(*_):
    raise httpx.ConnectError(marked)
for key in [k for k,a in appstate.REGISTRY.items() if hasattr(a,"connect")]:
    send("install",key=key,revision=catalog()[key]["revision"])
    for wrong_token,server in ((marked+" ",gone),(marked,gone),(marked,lambda *_:httpx.Response(403,text=marked)),(marked,lambda *_:httpx.Response(200,json=dict(data=marked,error=marked))),(marked,lambda *_:httpx.Response(200,text=marked))):
        with patch.object(httpx.HTTPTransport,"handle_request",server):
            r = client.post(f"/apps/{key}/connect",headers={"X-Rooksaga":"1"},json=forms.get(key,{}) | dict(token=wrong_token,revision=catalog()[key]["revision"]))
        assert r.status_code in (422,502) and marked not in r.text and marked not in str(catalog()), (key,r.status_code)
    send("remove",key=key,revision=catalog()[key]["revision"])
logging.getLogger().removeHandler(listening)
assert not [n for n in noted if marked in n], "a key stands in the log"

# Every app explains itself, and only with what it really does.
from core.attributes import problems, unexplained
from core.providers import APPS as SOURCES
from core import dots
for key,installed in appstate.REGISTRY.items():
    assert not problems(installed.manifest) + unexplained(installed.manifest) + dots.wrong(installed.manifest), key
    assert hasattr(installed,"live") == ("live" in installed.manifest), key
    assert (key in SOURCES) == ("discovery" in installed.manifest), key
# The order in the App Store, and the order of the sources: by category, then as in the store. An app says both with its manifest.
STORE = "openrouter node64 uptimekuma pihole adguard npm traefik proxmox proxmoxbackup unifi snmp ansible loki authentik zohomail endoflife publicnames appversions devicecatalogue mcp".split()
FOUND = "node64 proxmox unifi snmp ansible uptimekuma pihole adguard npm traefik".split()
assert [k for k in appstate.REGISTRY if k in STORE] == STORE, list(appstate.REGISTRY)
assert [k for k in SOURCES if k in FOUND] == FOUND, list(SOURCES)
# Who knows an attribute best: the most exact class counts first, a claim for every class last.
from core.providers import feed_of, leader
assert leader(["Storage system","Compute"],"model") == "SNMP" and leader(["Storage system","Compute"],"shared") == "Proxmox"
assert leader(["Virtual machine","Compute"],"address") == "Manual" and leader(["Network device","Network"],"address") == "UniFi"
assert leader(["Host","Compute"],"automation_roles") == "Ansible" and leader(["a class of our own"],"automation_roles") == "Ansible"
assert feed_of("node64","hosts") == "Node64 / Monitor64" and feed_of("proxmox","pve_qemu") == "Proxmox"
# What a manifest says about its records must be true.
claims = json.loads(json.dumps(SOURCES["proxmox"].manifest))
claims["leads"] = {"planet":["version"],"compute":["vlan"]}; claims["only_class"] = "planet"
claims["discovery"]["pve_qemu"]["runs_on"]["kind"] = "pve_moons"; claims["discovery"]["pve_lxc"]["primary"] = ["vlan"]
claims["discovery"]["pve_qemu"]["may_change"] = ["moons"]; claims["discovery"]["pve_lxc"]["may_add"] = ["tides"]
assert len(problems(claims)) == 7, problems(claims)
# An icon for each app, no two alike, and nothing in it but one line.
from core.attributes import icon_problems
icons = client.get("/apps/icons").json(); assert set(icons) == set(appstate.REGISTRY)|{"local","basic","oidc"} and len(set(icons.values())) == len(icons) and all(not icon_problems(dict(icon=i)) for i in icons.values())
for bad in ("","M1 1","url(https://x.example)","M3 3h14<script>","M3 3h14\" fill=\"red","javascript:1","M3 3h140v20",7):
    assert icon_problems(dict(icon=bad)), bad
assert not icon_problems({}), "without an icon the first letter stands there"
wrong = json.loads(json.dumps(SOURCES["unifi"].manifest)); wrong["about"]["examples"][0]["fields"]["colour"] = "red"; wrong["about"]["connects"][0]["how"] = "likes"; wrong["about"]["never"] = []
assert len(unexplained(wrong)) == 3, unexplained(wrong)
wrong["dots"] = dict(unifi_devices="is",unifi_networks="leads_to",visitors="is",unifi_clients="maybe",unifi_wireless="is"); assert len(dots.wrong(wrong)) == 3, dots.wrong(wrong)
del wrong["dots"]["unifi_networks"]; assert "asked about every single one" in " ".join(dots.wrong(wrong)), "an app says for each kind of record what it is"
del wrong["dots"]; assert len(dots.wrong(wrong)) == 1
