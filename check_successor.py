"""An invented observatory built one machine again. It asks once whether the old one is still needed, and merges nothing."""
import json
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","reviewer"))}))
from api import app, connect
from apps.kit import digest
from features.successor import stem
from core.inventory import write

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def item(name, category="Virtual machine"):
    return call("POST","/inventory",dict(kind="item",name=name,category=category,fields={},reason="Checked",revision=state()["revision"]))["ref"]


def machine(name, power):
    key, ref = item(name), digest(["pve",name])
    with connect() as db:
        user = SimpleNamespace(tenant=tenant,subject="guide")
        write(db,user,"source",ref,dict(ref=ref,provider="Proxmox",instance="dome",source="pve_qemu",external=name,name=name,fields=dict(power_state=power),raw=dict(power_state=power),feed="Proxmox",category="virtual-machine",place="",proof="x"))
        write(db,user,"link",ref,dict(target=key,action="link",reason="Checked"))
    return key


assert stem("lens") == stem("lens01") == stem("Lens-2.example.org") == stem("lens-old") and stem("web") != stem("webcam") and not stem("a1") and not stem("192.0.2.1") and stem("lens-north") != stem("lens-south")
lens, lens1 = machine("lens","stopped"), machine("lens01","running")
for n,p in (("node-1","running"),("node-2","running"),("node-3","stopped"),("mast-1","running"),("mast-2","stopped"),("cup","stopped"),("saucer","running"),("tripod","stopped"),("tripod2","stopped")): machine(n,p)
call("POST","/inventory",dict(kind="relation",subject=item("gallery","Business service"),target=lens,name="depends on",reason="Test",revision=state()["revision"]))
pair, = call("GET","/inventory/successors")["pairs"]; assert pair == dict(old=lens,new=lens1,old_name="lens",new_name="lens01",needed_by=["gallery"])
assert call("GET","/inventory/successors",by="helper")["manager"] is False and "same:old" not in json.dumps(call("GET","/tasks",by="helper"))
# The task keeps the name under which people have put it aside, and stays one for administrators about no CI.
task, = [t for t in call("GET","/tasks")["tasks"] if t["key"] == "same:old" and t["stays"]]
assert {k:task[k] for k in ("version","kind","title","ask","since","why","count","page","services")} == dict(version="1",kind="identity",title="Replaced machines?",
    ask="1 machine is switched off, and one with almost the same name runs. Is it still needed?",since=None,why="Machines without a responsible person",count=1,page="Identity review",services=0), task
assert not task["urgent"] and "item" not in task, task
both = dict(old=lens,new=lens1); call("POST","/inventory/successors",both,403,"helper"); call("POST","/inventory/successors",dict(old=lens1,new=lens),409)
before = state()["revision"]; call("POST","/inventory/successors",both); assert call("GET","/inventory/successors")["pairs"] == [] and state()["revision"] == before; call("POST","/inventory/successors",both,409)
assert "same:old" not in json.dumps(call("GET","/tasks")["tasks"])
print("PASS replaced machines are asked about once, and nothing changes by itself")
