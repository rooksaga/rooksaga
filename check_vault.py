"""Private files of an invented observatory. Every promise about the keys of connected apps, with files that are made up."""
import base64
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from uuid import uuid4

folder, place, empty = (tempfile.TemporaryDirectory() for _ in range(3))
where, keys = Path(folder.name), Path(place.name)
os.environ.update({k+"_PRIVATE_DIR":folder.name for k in ("NODE64","ANSIBLE","PROXMOX","UNIFI","LOKI")},ROOKSAGA_KEY_DIR=place.name)
from fastapi import FastAPI
from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
roles = dict(guide="administrator",helper="reviewer",visitor="reader")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,OPENROUTER_API_KEY="",NODE64_MCP_TOKEN="",
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=token,role=r) for n,r in roles.items()}),NODE64_URL="https://gate.example.org")
import connecting
from core import oidc_plugin, vault
from api import app, connect
from apps import ansible, loki, node64, openrouter, proxmox, unifi

client = TestClient(app)


def call(method, path, code=200, by="guide", **more):
    answer = client.request(method,path,auth=(by,token),headers={"X-Rooksaga":"1"},**more)
    assert answer.status_code == code, (path,answer.status_code,answer.text[:300])
    assert not any(k in answer.text for k in main()), "a main key on a page"
    return answer.json()


def main():
    return [p.read_text() for p in keys.iterdir() if p.name in ("main","next") and p.stat().st_size]


def state():
    return call("GET","/apps")["keys"]


SECRET = "moon-secret-"
signin = dict(ORIGIN="https://sky.example.org",ISSUER="https://login.example.org/",CLIENT_ID="sky",CLIENT_SECRET=SECRET+"signin",REVIEWER_GROUP="observers")


def fill():
    """A key for every app, the sign-in, and what an assistant needs."""
    openrouter.save_key(SECRET+"model"); node64.save_key(SECRET+"gate")
    ansible.save_key(dict(token=SECRET+"plans",repository="club/dome",provider="github",branch="main",folder=""))
    for one in (proxmox,unifi):
        one.save_key(dict(cluster="dome",endpoint="https://dome.example.org",token=SECRET+one.__name__))
    loki.save_key(dict(cluster="logs",endpoint="https://logs.example.org",password=SECRET+"logs"))
    oidc_plugin.save(signin); connecting.keep(7,SECRET+"renewal")


def readable():
    """Everything that was saved can be read by the part that saved it."""
    return (openrouter.credential() == SECRET+"model" and vault.read(node64.key_path()) == SECRET+"gate" and ansible.config()["token"] == SECRET+"plans"
            and all(one.config("dome")["token"] == SECRET+one.__name__ for one in (proxmox,unifi)) and loki.config()["password"] == SECRET+"logs"
            and oidc_plugin.stored()["CLIENT_SECRET"] == SECRET+"signin" and connecting.kept(7) == SECRET+"renewal")


def printed():
    """What a log or a person would see if somebody printed the saved settings. One value was saved again on the way."""
    proxmox.saved.pause("dome",True); proxmox.saved.pause("dome",False)
    return "".join(f"{one.connections()} {one.connections()!r}" for one in (proxmox,unifi,loki))+f"{ansible.config()}"


def plain():
    """Files that show something. Also the one that a stopped save would leave."""
    return [p.name for p in where.iterdir() if any(w in p.read_bytes() for w in (SECRET.encode(),b"example.org",b"token"))]


# An installation from before has no place for a main key. It goes on, and says so.
with patch.dict(os.environ,ROOKSAGA_KEY_DIR=""), patch.object(vault,"PLACE",empty.name):
    fill()
    assert vault.status() == "none" and readable() and len(plain()) == 8 and call("GET","/apps")["keys"]["state"] == "none"
    assert SECRET not in printed() and "dome.example.org" in printed() and readable(), "printing the settings shows a key"
    vault.tick(); assert len(plain()) == 8

# With the place, everything is readable at once. It is encrypted after a while, so that an update that fails can go back.
vault.started = vault.time.monotonic(); vault.tick()
assert readable() and len(plain()) == 8 and state()["state"] == "waiting" and not (keys/"main").exists()

# It stops in the middle, at every file once. Every key can still be read, and it goes on.
put, seen = vault.put, []
for stop in range(9):
    left = [stop]

    def some(path, raw):
        seen.append(raw)
        if not left[0]:
            raise OSError("The disk is gone")
        left[0] -= 1
        put(path,raw)
    with patch.object(vault,"put",some):
        try:
            vault.seal()
        except OSError:
            pass
    assert readable(), stop
vault.started -= vault.SETTLED+1; vault.tick()
assert not plain() and readable() and state() == dict(state="encrypted",again=[]) and all(raw.startswith(vault.MAGIC) for raw in seen)
assert (keys/"main").stat().st_mode & 0o777 == 0o400 and all(p.stat().st_mode & 0o777 == 0o600 for p in where.iterdir())

# Saving never writes anything readable, also not for a moment.
with patch.object(vault,"put",lambda path,raw: (seen.append(raw),put(path,raw))):
    fill()
assert all(raw.startswith(vault.MAGIC) and SECRET.encode() not in raw for raw in seen) and readable() and not plain()
half = where/(vault.HALF+"left"); half.write_bytes(b"half"); assert state()["state"] == "encrypted"; vault.tick(); assert not half.exists()
with patch.object(vault.os,"replace",side_effect=OSError()):
    try:
        connecting.keep(8,"x"); raise AssertionError()
    except OSError:
        pass
assert len(list(where.iterdir())) == 8

# A changed file, one that was swapped, and one that is not encrypted are refused.
one, two = proxmox.key_path(), unifi.key_path(); a, b = one.read_bytes(), two.read_bytes()
for bad in (b, a[:-1]+bytes([a[-1]^1]), a[:20], b'{"connections":[]}'):
    one.write_bytes(bad)
    try:
        vault.read(one); raise AssertionError("opened")
    except vault.Locked as why:
        assert SECRET not in str(why)
    assert state() == dict(state="partly",again=["Proxmox VE" if proxmox.manifest["name"] == "Proxmox VE" else proxmox.manifest["name"]]) and not proxmox.ready() and unifi.ready()
one.write_bytes(a); assert readable()

# Only an administrator sees it and changes it.
assert "keys" not in call("GET","/apps",by="helper") and "keys" not in call("GET","/apps",by="visitor")
for who in ("helper","visitor"):
    call("POST","/apps/keys/change",403,by=who); call("POST","/apps/keys/start",403,by=who)
call("POST","/apps/keys/start",409); call("POST","/apps/keys/other",422)

# A new main key, also if it stops at every file once. The old one opens nothing any more.
old = (keys/"main").read_bytes()
for stop in range(9):
    left = [stop]
    with patch.object(vault,"put",some):
        try:
            vault.change()
        except OSError:
            pass
    assert readable(), stop
    if stop == 3:
        connecting.keep(7,SECRET+"renewal"); assert readable()
if (keys/"next").exists():
    vault.tick()
assert not (keys/"next").exists() and readable() and (keys/"main").read_bytes() != old
now = (keys/"main").read_bytes(); call("POST","/apps/keys/change"); assert readable() and (keys/"main").read_bytes() != now
good = (keys/"main").read_bytes(); os.chmod(keys/"main",0o600); (keys/"main").write_bytes(old)
assert len(vault.problems()) == 8

# Something that is removed while the main key changes does not come back.
(keys/"main").write_bytes(good); connecting.keep(9,"short"); vault.remove(where/"assistant-9"); call("POST","/apps/keys/change"); assert not (where/"assistant-9").exists()
good = (keys/"main").read_bytes()

# Without the main key the application answers and says what to do. Nothing is saved unencrypted, and no new key appears by itself.
for lost in ("gone","empty","wrong"):
    os.chmod(keys/"main",0o600)
    {"gone":(keys/"main").unlink,"empty":lambda:(keys/"main").write_bytes(b""),"wrong":lambda:(keys/"main").write_bytes(base64.b64encode(b"x"*32))}[lost]()
    said = state(); assert said["state"] == ("partly" if lost == "wrong" else "missing") and len(said["again"]) == 7 and "Sign-in" in said["again"], said
    assert not openrouter.credential() and proxmox.connections() == {} and connecting.kept(7) is None and "main key" in str(call("GET","/auth/check")["problems"])
    if lost != "wrong":
        before = {p.name:p.read_bytes() for p in where.iterdir()}
        for save in (lambda:openrouter.save_key("new-key"),lambda:unifi.save_key(dict(cluster="dome",token="new-key")),lambda:connecting.keep(1,"new-key"),lambda:oidc_plugin.save(signin)):
            try:
                save(); raise AssertionError("saved")
            except vault.Locked as why:
                assert "main key is missing" in str(why)
        assert before == {p.name:p.read_bytes() for p in where.iterdir()} and not main()
        answer = call("POST","/auth/check/settings",409,json={k.lower():signin.get(k,"") for k in oidc_plugin.FIELDS}); assert "main key" in answer["detail"]
        call("POST","/apps/keys/change",409); vault.tick(); assert not main()
    # Who signs in through the provider reads the reason too, in place of a server that does not start.
    shut = FastAPI(); vault_plugin = oidc_plugin.oidc_plugin(shut,connect); shut.get("/")(vault_plugin)
    for path in ("/","/auth/login"):
        answer = TestClient(shut).get(path); assert answer.status_code == 503 and "main key" in answer.json()["detail"] and SECRET not in answer.text
    (keys/"main").write_bytes(good); assert readable(), lost

# It is lost for good: a new one, the apps are connected again, and what belonged to the old one stays closed.
(keys/"main").unlink(); call("POST","/apps/keys/start"); assert state()["state"] == "partly" and len(state()["again"]) == 7
fill(); assert readable() and state() == dict(state="encrypted",again=[]) and not plain()

# The history knows who did it, and no key.
with connect() as db:
    rows = db.execute("SELECT actor,action,settings FROM integration_event WHERE tenant=%s AND app_id='keys'",(tenant,)).fetchall()
assert {r["action"] for r in rows} == {"change","start"} and all(r["settings"] == {} and r["actor"] for r in rows)
print("vault ok")
