"""An invented club: which version of an application runs, and which one its automation asks for."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login, secret = [uuid4().hex for _ in range(3)]
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=n if n != "guide" else "administrator") for n in ("guide","reader")}))
from api import app, connect
from apps.ansible import roles
import applications
import containers
from core import dots
import ends
from core.inventory import resolve, snapshot
import versions

client = TestClient(app)
FILES = {
    "inventory/hosts.yml": "all:\n  hosts:\n    hut: {ansible_host: 192.0.2.10}\n",
    "site.yml": "- hosts: all\n  roles: [immich, games, closed]\n",
    "roles/immich/defaults/main.yml": f"""
immich_version: "3.4.2"
immich_database_version: "17.1"
immich_token_version: "9.9.9"
immich_port: "{secret}"
immich_note: {{version: "8.8.8"}}
""",
    "roles/games/defaults/main.yml": 'games_version: "1.0"\ngames_chess_version: "v2.5.0-slim"\ngames_go_version: "{{ other }}"\n',
    "roles/closed/defaults/main.yml": "closed_version: !vault |\n  $ANSIBLE_VAULT;1.1\n",
    "roles/spare/defaults/main.yml": 'spare_version: "7.7.7"\n',
}
asked, series, real = [], [], httpx.Client
blob = lambda path:hashlib.sha1((path+FILES[path]).encode()).hexdigest()


def handle(request):
    url = request.url.path
    if request.url.host == "10.0.0.60":
        return httpx.Response(200,json=dict(status="success",data=["hut"] if url.endswith("/values") else series))
    if "/branches/" in url:
        return httpx.Response(200,json={"commit":{"id":"a"*40}})
    if "/git/trees/" in url:
        return httpx.Response(200,json=dict(tree=[dict(path=p,type="blob",mode="100644",sha=blob(p)) for p in FILES]))
    path = next(p for p in FILES if url.endswith(blob(p)))
    asked.append(path)
    return httpx.Response(200,json=dict(encoding="base64",sha=blob(path),content=base64.b64encode(FILES[path].encode()).decode()))


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    assert secret not in r.text
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def look():
    dots.refresh(connect,tenant)
    dots.refresh(connect,tenant)       # The roles of a machine are known after the first reading.


def lines(key):
    return [v["says"] for v in call("GET",f"/inventory/dots/{key}")["versions"]]


def facts(key):
    with connect() as db:
        return {(f["attribute"],f["value"],f["how"]) for f in dots.stored(db,tenant).get(key,[]) if f["state"] == "seen"}


def warned(key):
    return [w["text"] for w in call("GET","/inventory")["item"][key]["warnings"]]


state = lambda name:next(a for a in call("GET","/apps")["apps"] if a["id"] == name)
with tempfile.TemporaryDirectory() as private, patch.dict(os.environ,ANSIBLE_PRIVATE_DIR=private), patch.object(containers,"DAYS",1), patch.object(dots,"later",lambda *a:None), \
        patch("httpx.Client",side_effect=lambda **k:real(transport=httpx.MockTransport(handle),**{x:v for x,v in k.items() if x != "verify"})):
    hut = save(name="hut",category="Host",fields=dict(address="192.0.2.10"))
    program = lambda name,**fields:(k := save(name=name,category="Application instance",fields=fields),save("relation",subject=k,target=hut,name="runs on"))[0]
    album, chess, go, shut = program("Album",software="Immich"), program("Chess",software="Chess"), program("Go",software="Go"), program("Closed",software="Closed")
    call("POST","/apps/ansible/install",dict(revision=state("ansible")["revision"]))
    call("POST","/apps/ansible/connect",dict(repository="https://forge.invalid/club/sky",branch="main",folder="",token="",provider="forgejo",revision=state("ansible")["revision"]))
    # The hut is known by its address, and the automation says which roles it has. Which role installs a program is matched by its name.
    look(); assert lines(album) == ["Should be 3.4.2"] and ("planned_version","3.4.2","default of the role immich") in facts(album), facts(album)
    # Only the automation knows it: it is never called installed, and it is no version of the CI.
    page = call("GET",f"/inventory/dots/{album}"); assert not [f for f in page["facts"] if f["attribute"] == "version"] and "nstalled" not in json.dumps(page["versions"])
    # Several programs of one role: only a version with the name of the program counts. "games" itself could be either.
    row = next(r for r in call("POST","/inventory/discover?provider=ansible",{})["rows"]); assert row["name"] == "hut"
    save("link",provider="ansible",ref=row["ref"],proof=row["proof"],target=hut,action="link")
    call("POST","/inventory/installed/roles",dict(roles=[dict(role="games",software="Chess")])); call("POST","/inventory/installed",dict(choices=[dict(role="games",host=hut,outcome="link",item=chess)]))
    look(); assert lines(chess) == ["Should be v2.5.0-slim"], lines(chess)
    # Calculated and encrypted ones are not read, and no other value leaves the role. A role without a CI is not even opened.
    assert lines(go) == [] and lines(shut) == [] and "roles/spare/defaults/main.yml" not in asked
    with connect() as db:
        text = json.dumps([dict(r,recorded_at="") for r in db.execute("SELECT value,how,recorded_at FROM ci_fact WHERE tenant=%s",(tenant,)).fetchall()])
    assert not [v for v in (secret,"17.1","9.9.9","8.8.8","7.7.7","other") if v in text], text
    read = roles.versions(dict(repository="https://forge.invalid/club/sky",branch="main",folder="",token="",provider="forgejo",ca=""),{"immich","games","closed","../x"})
    assert read == dict(immich=dict(immich_version="3.4.2",immich_database_version="17.1"),games=dict(games_version="1.0",games_chess_version="v2.5.0-slim")), read

    # A log collector that sends the name and version of an image says what runs. Without them nothing is guessed.
    series[:] = [dict(host="hut",container="photos-web"),dict(host="hut",container="photos-db")]
    call("POST","/apps/loki/install",dict(revision=0)); call("POST","/apps/loki/connect",dict(endpoint="http://10.0.0.60:3100",revision=state("loki")["revision"]))
    call("POST","/apps/loki/containers",dict(on=True,revision=state("loki")["revision"])); look()
    found = lambda:{a["software"]:a for a in call("GET","/inventory/applications")["applications"]}
    assert found()["Photos"]["versions"] == [] and lines(album) == ["Should be 3.4.2"]
    # The image also says that these containers are the album that is there already, whatever they are called.
    series[:] = [dict(host="hut",container="photos-web",image="immich-server",image_version="v3.4.1"),dict(host="hut",container="learner",image="ghcr.invalid/x/immich-learning:v3",image_version="v3.4.1"),
                 dict(host="hut",container="photos-db",image="postgres",image_version="17.1"),dict(host="hut",container="lamp",image="Ubuntu",image_version="24.04")]
    with connect() as db:
        assert containers.refresh(connect,tenant,"loki",containers.sources()["loki"],force=True)
    look(); assert "Photos" not in found() and found()["Lamp"]["versions"] == [] and lines(album) == ["Runs 3.4.1","Should be 3.4.2"], (found(),lines(album))
    assert ("version","3.4.1",versions.CONTAINER) in facts(album) and warned(album) == []
    # They differ for more than a day: the CI says so. It is a note and no alarm.
    with connect() as db:
        rows = dots.stored(db,tenant)
    text = versions.warnings(rows,datetime.now(timezone.utc)+timedelta(days=1,hours=1)); assert text == {album:[dict(level="note",text="It runs 3.4.1, but the automation asks for 3.4.2. That is so for 1 day.")]}, text
    assert versions.warnings(rows,datetime.now(timezone.utc)+timedelta(hours=23)) == {}
    with patch.object(versions,"DAY",timedelta(0)):
        assert warned(album) == ["It runs 3.4.1, but the automation asks for 3.4.2."], warned(album)
    # The application itself is asked first. Its own answer counts more than the label of the container.
    row = dict(attribute="version",state="seen",source="x",recorded_at=None); a, b = dict(row,value="3.4.0",how=versions.CONTAINER), dict(row,value="3.4.1",how=versions.TOLD)
    assert versions.of([a,b])[0] == b and versions.of([b,a])[0] == b
    # An update within one day: two versions were heard, so none is said until the next look.
    from apps import loki
    series.append(dict(series[0],image_version="v3.4.2")); now = datetime.now(timezone.utc)
    assert loki.containers(dict(endpoint="http://10.0.0.60:3100"),now-timedelta(days=1),now)["hut"]["photos-web"] == ["immich-server",""]

    # End dates: the version that runs first, the planned one only if nobody knows more, and it says which.
    from apps import endoflife
    call("POST","/apps/endoflife/install",dict(revision=state("endoflife")["revision"]))
    assert state("endoflife")["enabled"] or call("POST","/apps/endoflife/enable",dict(revision=state("endoflife")["revision"]))
    release = lambda name,over:dict(name=name,ends="2020-01-01" if over else None,ended=over,newest="")
    with connect() as db:
        for product,body in ((ends.ALL,[dict(name="immich",label="Immich",aliases=[]),dict(name="chess",label="Chess",aliases=[])]),("immich",dict(releases=[release("3",True)])),("chess",dict(releases=[release("2",True)]))):
            db.execute("INSERT INTO software_answer(tenant,product,body,problem) VALUES (%s,%s,%s,'')",(tenant,product,Jsonb(body)))
    rows = {r["item"]:r for r in call("GET","/inventory/ends")["rows"]}
    assert (rows[album]["version"],rows[album]["basis"]) == ("3.4.1","running") and (rows[chess]["version"],rows[chess]["basis"]) == ("v2.5.0-slim","planned"), rows
    assert [t for t in warned(chess) if "the version the automation asks for" in t] and not [t for t in warned(album) if "Nobody knows" in t]
    # The automation is disconnected: what it asked for is gone.
    call("POST","/apps/ansible/remove",dict(revision=state("ansible")["revision"])); look(); assert lines(album) == ["Runs 3.4.1"], lines(album)

# Names of images as makers write them. A helper beside the application does not hide its version, and a bare system names nothing.
said = lambda **names:{w:g["versions"] for w,g in containers.by_image(containers.grouped(names),names).items()}
assert said(**{"photos-server-1":("photos server image","2.1"),"photos-postgresql-1":("","")}) == {"photos":["2.1"]}
assert said(**{"gate":("gate","1.7.16"),"gate-socket-helper":("other-socket-helper","3.4")}) == {"gate":["1.7.16"]}
assert said(**{"mini-map":("mini-map","v0.35.0")}) == {"mini-map":["v0.35.0"]} and said(club=("Tunes. Beyond music.","12.4")) == {"tunes":["12.4"]}
assert said(**{"booth-01":("screen","3.2"),"booth-01-vpn":("tunnel","3.41")}) == {"screen":["3.2"]} and said(files=("Debian base image","12")) == {"files":[]}
assert versions.agree("3.4","3.4.1") and versions.agree("v3.4.1","3.4.1-slim") and not versions.agree("3.4.1","3.4.2") and not versions.agree("3.40","3.4")
print("PASS what runs and what the automation asks for stand side by side, each with who says it")
