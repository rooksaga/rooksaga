"""The page Backup of an invented observatory: who may, what the file holds, and that the server cannot open it."""
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from uuid import uuid4

folder, place = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
tenant, login = uuid4().hex, uuid4().hex
os.environ.update({k+"_PRIVATE_DIR":folder.name for k in ("NODE64","ANSIBLE","PROXMOX","UNIFI","LOKI")},ROOKSAGA_KEY_DIR=place.name,BUILD_VERSION="0.0.7",
    AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=t,token=login,role=r) for n,t,r in (("guide",tenant,"administrator"),("helper",tenant,"reviewer"),("visitor",tenant,"reader"),("stranger",uuid4().hex,"administrator"))}))
from fastapi.testclient import TestClient

import rescue
import vault
from api import app, connect

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r


for who in ("helper","visitor","stranger"):
    for method, url, body in (("GET","/settings/backup",None),("GET","/settings/backup/file",None),("POST","/settings/backup/key",{}),("POST","/settings/backup/check",dict(key="x"))):
        call(method,url,body,403,who)
assert call("GET","/settings/backup").json()["key"] is None
call("GET","/settings/backup/file",code=409)

made = call("POST","/settings/backup/key",{}).json()
secret = made["key"]
assert rescue.public(secret) == made["recipient"]
call("GET","/settings/backup/file",code=409)
assert "no recovery key" in call("POST","/settings/backup/check",dict(key="hello"),422).text
other = rescue.new_key()[0]
assert "not the present one" in call("POST","/settings/backup/check",dict(key=other),422).text
assert "right" in call("POST","/settings/backup/check",dict(key="# saved file\n"+secret.lower()+"\n")).json()["said"]

vault.write(vault.folder()/"telescope.json",json.dumps(dict(token="made-up-token")))
got = call("GET","/settings/backup/file")
assert "rooksaga-0.0.7-" in got.headers["content-disposition"] and got.headers["cache-control"] == "no-store"
assert got.content.startswith(b"age-encryption.org/v1") and tenant.encode() not in got.content


def opened(raw, key):
    with tempfile.TemporaryDirectory() as d:
        k, f = Path(d)/"k", Path(d)/"f"
        k.write_text(key+"\n"); f.write_bytes(raw)
        return subprocess.run(["age","-d","-i",str(k),str(f)],capture_output=True)


plain = opened(got.content,secret)
assert plain.returncode == 0
tar = tarfile.open(fileobj=io.BytesIO(plain.stdout))
inside = {m.name:tar.extractfile(m).read() for m in tar}
names = list(inside)
about, end = json.loads(inside["about.json"]), json.loads(inside["end.json"])
assert names[0] == "about.json" and names[-1] == "end.json" and about["version"] == "0.0.7" and about["steps"] == rescue.steps()
assert "private/telescope.json" in inside and b"made-up-token" not in inside["private/telescope.json"] and "key/main" in inside
assert json.loads(inside["settings.json"])["APP_STORE_TENANT"] == tenant
assert end["tables"]["rescue_event"]["rows"] >= 2 and "login_session" not in end["tables"]
# Every table is in it, so a new table cannot be forgotten.
with connect() as db:
    every = {r["relname"] for r in db.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND relkind IN ('r','p')").fetchall()}
    kept = db.execute("SELECT jsonb_agg(to_jsonb(r)) AS x FROM rescue_event r").fetchone()["x"]
assert set(end["tables"]) == every-rescue.LEFT_OUT
# The secret half is nowhere: not in the database, not in a file, not in the backup itself.
assert "AGE-SECRET" not in json.dumps(kept) and b"AGE-SECRET" not in plain.stdout
assert not any(b"AGE-SECRET" in p.read_bytes() for d in (folder,place) for p in Path(d.name).iterdir())

assert opened(got.content,other).returncode != 0
assert opened(got.content[:-20],secret).returncode != 0
broken = bytearray(got.content); broken[len(broken)//2] ^= 1
assert opened(bytes(broken),secret).returncode != 0

now = call("GET","/settings/backup").json()
assert len(now["made"]) == 1 and now["made"][0]["body"]["bytes"] == len(got.content) and now["made"][0]["body"]["version"] == "0.0.7"
# A new key has to be proved again before it is used.
call("POST","/settings/backup/key",{})
call("GET","/settings/backup/file",code=409)


# Something stops in the middle: the answer breaks off and is not noted as made.
def stops(db, out):
    out.write(b"x"*300000)
    raise RuntimeError("stop")


whole, rescue.pack = rescue.pack, stops
heard = []
try:
    for _ in rescue.sealed(made["recipient"],connect,heard.append):
        pass
    raise SystemExit("half a file was taken for a whole one")
except RuntimeError:
    assert not heard
finally:
    rescue.pack = whole
print("Backup page is right")
