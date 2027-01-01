"""An invented stargazing club keeps its machines in Ansible. Discovery proposes them, and a person decides."""
import base64
import hashlib
import json
import os
import tempfile
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login, secret = [uuid4().hex for _ in range(3)]
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=n if n != "guide" else "administrator") for n in ("guide","reader")}))
from api import app
from apps import ansible

client = TestClient(app)
client.auth = ("guide",login)
FILES = {
    "inventory/club/hosts.yml": f"""
all:
  children:
    domes:
      hosts:
        dome-pi:
          ansible_host: 192.0.2.10
          ansible_password: {secret}
        camera.club.invalid: {{}}
      children:
        north:
          hosts:
            north-pi: {{ansible_host: "{{{{ hidden_{secret} }}}}"}}
""",
    "inventory/harbor/hosts": f"[boats]\ndome-pi ansible_host=192.0.2.99 ansible_become_pass={secret}\nboat[1:3]\n[fleet:children]\nboats\n[boats:vars]\npin={secret}\n",
    "inventory/club/host_vars/dome-pi.yml": f"token: {secret}\n",
    "site.yml": f"""
- hosts: domes:!north
  roles: [telescope, {{role: weather, key: {secret}}}]
- hosts: all
  tasks:
    - &say {{debug: {{msg: {secret}}}}}
    - *say
    - ansible.builtin.include_role: {{name: base}}
""",
    "roles/telescope/tasks/main.yml": f"- debug: {{msg: {secret}}}\n",
    "compose.yml": "services: {}\n",
}
asked, broken = [], set()
real = httpx.Client


def blob(path):
    return hashlib.sha1((path+FILES[path]).encode()).hexdigest()


def handle(request):
    assert request.method == "GET" and request.url.host == "forge.invalid"
    url = request.url.path
    if "/branches/" in url:
        return httpx.Response(200,json={"commit":{"id":"a"*40}})
    if "/git/trees/" in url:
        return httpx.Response(200,json=dict(tree=[dict(path=p,type="blob",mode="100644",sha=blob(p)) for p in FILES]))
    path = next(p for p in FILES if url.endswith(blob(p)))
    asked.append(path)
    if path in broken:
        return httpx.Response(404,text=secret)
    return httpx.Response(200,json=dict(encoding="base64",sha=blob(path),content=base64.b64encode(FILES[path].encode()).decode()))


def call(method, url, body=None, code=200):
    r = client.request(method,url,json=body,headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    assert secret not in r.text
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,revision=state()["revision"]),code).get("ref")


def scan(code=200):
    return call("POST","/inventory/discover?provider=ansible",{},code)


def rows(result):
    return {(r["external"].split(":")[0].split("/")[-1],r["name"]):r for r in result["rows"]}


def feeder():
    return next(f for f in state()["feeders"] if f["provider"] == "ansible")


def app_state():
    return next(a for a in call("GET","/apps")["apps"] if a["id"] == "ansible")


with tempfile.TemporaryDirectory() as private, patch.dict(os.environ,ANSIBLE_PRIVATE_DIR=private), \
        patch("httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
    # The page always offers the source. Before it is connected, it says so.
    assert feeder() == dict(provider="ansible",title="Ansible",connection="",ready=False,first=True)
    # What knows the machines themselves is read before what only leads to them.
    assert list(dict.fromkeys(f["provider"] for f in state()["feeders"] if f["first"])) == ["proxmox","unifi","snmp","ansible"]
    scan(422)
    call("POST","/apps/ansible/install",dict(revision=app_state()["revision"]))
    call("POST","/apps/ansible/connect",dict(repository="https://forge.invalid/club/sky",branch="main",folder="",token="",provider="forgejo",revision=app_state()["revision"]))
    assert feeder()["ready"]

    # Each host, with groups from above and the roles that playbooks give it. The same name in two inventories stays two records.
    result = scan(); seen = rows(result)
    assert result["outcome"] == "complete" and set(seen) == {("club","dome-pi"),("club","camera.club.invalid"),("club","north-pi"),("harbor","dome-pi")}
    assert seen["club","dome-pi"]["fields"] == dict(hostname="dome-pi",address="192.0.2.10",automation_groups="domes",automation_roles="base, telescope, weather")
    # A template is no address, and an excluded group gets no role.
    assert seen["club","north-pi"]["fields"] == dict(hostname="north-pi",automation_groups="domes, north",automation_roles="base")
    assert seen["harbor","dome-pi"]["fields"] == dict(hostname="dome-pi",address="192.0.2.99",automation_groups="boats, fleet",automation_roles="base")
    assert result["status"]["Entries that are no plain names, such as ranges"] == "1"
    # Variable folders and task files were never requested.
    assert set(asked) == {"inventory/club/hosts.yml","inventory/harbor/hosts","site.yml","compose.yml"}
    assert all(p[0] == "review" for p in result["plan"].values()), "Ansible never creates items by itself"

    # Two records with one name are never changed in one step. From here on the names differ.
    FILES["inventory/harbor/hosts"] = FILES["inventory/harbor/hosts"].replace("dome-pi","harbor-pi")

    # A host is matched with the machine that exists already, and a person links it.
    dome = save("item",name="Dome computer",category="Host",reason="Moves the dome",place="",fields=dict(address="192.0.2.10"))
    row = rows(scan())["club","dome-pi"]
    assert row["matches"] == [dome] and row["match_reasons"][dome] == ["IP address"]
    save("link",provider="ansible",ref=row["ref"],proof=row["proof"],target=dome,action="link",reason="Same address")
    fact = state()["item"][dome]["resolved"]["automation_roles"]
    assert fact["priority"] == "Ansible" and fact["value"] == "base, telescope, weather" and not fact["provisional"]
    assert rows(scan())["club","dome-pi"]["unchanged"]
    waiting = next(s for s in call("GET","/inventory/findings")["sources"] if s["provider"] == "ansible")
    assert len(waiting["findings"]) == 3 and dome not in json.dumps(waiting["findings"])

    # A changed role is a small change that can be taken over in one step. A changed address needs a look.
    FILES["site.yml"] = FILES["site.yml"].replace("[telescope,","[telescope, lights,")
    result = scan(); ref = row["ref"]
    assert result["plan"][ref][0] == "refresh"
    assert call("POST","/inventory/apply-discovery",dict(provider="ansible",proof=result["batch"],reason="New role"))["applied"] == 1
    assert "lights" in state()["item"][dome]["resolved"]["automation_roles"]["value"]
    FILES["inventory/club/hosts.yml"] = FILES["inventory/club/hosts.yml"].replace("192.0.2.10","192.0.2.11")
    assert scan()["plan"][ref][0] == "review"
    FILES["inventory/club/hosts.yml"] = FILES["inventory/club/hosts.yml"].replace("192.0.2.11","192.0.2.10")

    # Gone from the inventory is missing. An unreadable inventory is not.
    keep = FILES["inventory/club/hosts.yml"]
    FILES["inventory/club/hosts.yml"] = keep.replace("dome-pi:","dome-pi-two:")
    assert [m["name"] for m in scan()["missing"]] == ["dome-pi"]
    FILES["inventory/club/hosts.yml"] = "all: !custom {}\n"
    result = scan(); assert result["outcome"] == "partial" and "could not be read" in result["status"]["ansible_hosts"]
    FILES["inventory/club/hosts.yml"] = keep
    broken.add("site.yml"); assert "404 during file lookup" in scan(502)["detail"]; broken.clear()

    # A host gets a new name. The old one is no longer listed and the new one has its address, so one question is enough, and it stays one CI.
    FILES["inventory/club/hosts.yml"] = keep.replace("dome-pi:","attic-pi:"); before = state()
    result = scan(); fresh = rows(result)["club","attic-pi"]; assert fresh["successor_of"] == ref and "no longer reported" in result["plan"][fresh["ref"]][1]
    tasks = call("GET","/tasks")["tasks"]; card = next(c for t in tasks for c in t.get("cards",()) if c["what"] == "moved")
    assert card["question"] == "Is “attic-pi” the new name of “dome-pi”?" and "same IP address" in card["says"] and not card["sure"] and not [t for t in tasks if t["key"].startswith("missing:")], card
    task = next(t["key"] for t in tasks if card in t.get("cards",()))
    a = call("POST","/tasks/answer",dict(task=task,replies=[dict(card=card["id"],version=card["version"],answer="accept")]))
    now = state(); assert len(now["item"]) == len(before["item"]) and now["link"][fresh["ref"]]["target"] == dome and not now["link"][ref]["target"], a
    # The CI had a name that a person chose. That one stays.
    assert now["item"][dome]["name"] == "Dome computer" and not scan()["missing"] and now["source"][fresh["ref"]]["known_by"]["weak"]
    # Back: both links are as before.
    call("POST","/tasks/undo",dict(answers=a["answers"])); assert state()["link"][ref]["target"] == dome and not state()["link"][fresh["ref"]]["target"]
    # Both names are linked to one CI, as it could happen before the link moved by itself. The source still has the CI, so nobody is asked whether it is gone.
    row = rows(scan())["club","attic-pi"]; assert [m["item"] for m in scan()["missing"]] == [dome]
    from core import clock, runs
    from core.inventory import snapshot
    with clock.connect() as db:
        old = snapshot(db,tenant); lost = lambda s:[m["item"] for m in runs.absent(db,tenant,s,"ansible","")]
        assert lost(old) == [dome]; old["source"].setdefault(row["ref"],row|dict(provider="Ansible")); old["link"][row["ref"]] = dict(target=dome); assert not lost(old)
        old["item"]["other"] = {}; old["link"][row["ref"]] = dict(target="other"); assert lost(old) == [dome], "another CI says nothing about this one"
    # Without an address the same roles and groups say it, as long as only one can be meant.
    FILES["inventory/club/hosts.yml"] = keep; north = rows(scan())["club","north-pi"]
    pi = save("item",name="north-pi",category="Host",reason="Weather",place="",fields={}); north = rows(scan())["club","north-pi"]
    save("link",provider="ansible",ref=north["ref"],proof=north["proof"],target=pi,action="link",reason="Same name")
    FILES["inventory/club/hosts.yml"] = keep.replace("north-pi:","roof-pi:"); result = scan(); assert rows(result)["club","roof-pi"]["successor_of"] == north["ref"]
    # The list in Discovery says the same, never ticks it by itself, and moves the link as well.
    offer = result["offers"][rows(result)["club","roof-pi"]["ref"]]; assert (offer["action"],offer["target"],offer["sure"]) == ("link",pi,False), offer
    FILES["inventory/club/hosts.yml"] = keep.replace("north-pi: {","roof-pi: {}\n            cellar-pi: {"); assert not any(r.get("successor_of") for r in scan()["rows"]), "two could be it"
    FILES["inventory/club/hosts.yml"] = keep; scan()

    # Regular reading, and who may not.
    scan(); plan = call("GET","/inventory/schedule?provider=ansible"); assert plan["ready"]
    assert call("POST","/inventory/schedule",dict(provider="ansible",action="on",minutes=360,revision=plan["revision"]))["state"] == "on"
    call("GET","/inventory/schedule?provider=ansible&connection=x",code=422); call("GET","/inventory/schedule?provider=moon",code=422)
    client.auth = ("reader",login); scan(403)
    client.auth = ("guide",login)
    call("POST","/apps/ansible/remove",dict(revision=app_state()["revision"])); assert not feeder()["ready"]; scan(422)

assert ansible.matches("web*:&north",  "web1", {"north"}) and not ansible.matches("web*:&north","web1",{"south"}) and not ansible.matches("!north","web1",{"south"})
assert ansible.short(["x"*80+str(n) for n in range(20)]).endswith("more") and len(ansible.short(["x"*80+str(n) for n in range(20)])) <= 512
print("PASS hosts from Ansible are proposed, matched and kept up to date without reading variables")
