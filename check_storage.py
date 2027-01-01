"""The storage house of an invented observatory: its disks, how full it is and its folders, seen now and never stored."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="reader")}))
from api import app, connect
from apps import node64
from core import live, storage

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(name, category, **fields):
    return call("POST","/inventory",dict(kind="item",name=name,category=category,fields=fields,reason="Checked",revision=call("GET","/inventory")["revision"]))["ref"]


def said(kind, key, name, text="", state="ok", cause="", acknowledged=False, vanished=False, **values):
    return dict(kind=kind,key=key,state=state,acknowledged=acknowledged,vanished=vanished,metrics=[dict(name=k,value=v) for k,v in values.items()],untrusted=dict(name=name,text=text,cause=cause))


# In the form of Monitor64.
TOLD = [said("cpu","cpu","Processor",used=3), said("disk","disk:Disk 1","Disk Disk 1","Model STAR-4 · 35 °C · healthy",temp=35,realloc=0),
        said("disk","disk:sdb","sdb (STAR-5)","SMART ok",state="warn",cause="2 media errors",acknowledged=True,temp=56,media_err=2), said("disk","disk:sda","sda (VIRTUAL)",read=1,write=2,busy=3),
        said("disk","disk:old","old",vanished=True,temp=1), said("raid","raid:Volume 1","Storage pool Volume 1","Normal · 90 % used",used=89.54,free=411*10**9,trend_days=1000000),
        said("zfs","zfs:sky","ZFS sky","ONLINE",used=22.5,free=771*10**9,trend_days=160.4), said("store","store:sky","Storage sky",used=23,free=740*10**9), said("store","store:lamp","Storage lamp","not active",state="crit",cause="Storage lamp not active"),
        said("fs","fs:/","Filesystem /","8 GB of 20 GB free",used=60,free=8*10**9), said("fs","fs:/sky","Filesystem /sky",used=0,free=771*10**9), said("fs","fs:/tmp","Filesystem /tmp",used=1,free=262*10**6), said("fs","fs:/boot","Filesystem /boot",state="crit",cause="99 % used",used=99,free=10**6),
        said("fs","fs:/share/NFS/copies-of-the-dome","Filesystem /share/NFS/copies-of-the-dome",used=40,free=10**12), said("fs","fs:/share/ZFS18_DATA","Filesystem /share/ZFS18_DATA",used=5,free=10**12), said("hw","syno:system","System","fan OK")]
rows = {r["name"]:r for r in node64.drives(TOLD)}
assert set(rows) == {"Disk 1","sdb (STAR-5)","Volume 1","ZFS sky","lamp","/","/boot","/share/NFS/copies-of-the-dome","/share/ZFS18_DATA","System"}, set(rows)
assert (rows["sdb (STAR-5)"]["state"],rows["sdb (STAR-5)"]["says"]) == ("warning","2 media errors · SMART ok · acknowledged there") and rows["/boot"]["says"] == "99 % used" and rows["lamp"]["says"] == "Storage lamp not active" and rows["Volume 1"]["says"] == "Normal" and rows["/boot"]["state"] == rows["lamp"]["state"] == "problem"
assert (rows["ZFS sky"]["full_in"],rows["Volume 1"]["full_in"],rows["Volume 1"]["used"],rows["Disk 1"]["degrees"]) == (160,None,89.54,35)
assert [n for n,r in rows.items() if r["minor"]] == ["/share/ZFS18_DATA"] and {n for n,r in rows.items() if r["group"] == "folder"} == {"/share/ZFS18_DATA","/share/NFS/copies-of-the-dome"}
# Without an answer nothing is called good or bad, also not what was bad before.
assert {r["state"] for r in node64.drives(TOLD,True)} == {"unknown"}
# Values that make no sense are no values, and a folder in trouble is never hidden behind others.
odd = storage.row("moon","a\0b","fine","x"*900,used=140,free=-1,degrees=True,full_in=float("nan"),minor=True); assert (odd["group"],odd["state"],odd["used"],odd["free"],odd["degrees"],odd["full_in"],len(odd["says"]),odd["minor"]) == ("part","unknown",None,None,None,None,200,True), odd
assert not storage.row("folder","x","problem",minor=True)["minor"]

house = save("Storage house","Storage system",address="192.0.2.60"); club = save("Star club","Business service"); lamp = save("Lamp","Host",address="192.0.2.61")
HOSTS, silent, asked = [dict(id=7,name="Storage house",address="192.0.2.60",state="ok")], {}, []


def session(client_, token):
    def ask(method, params, number=None):
        asked.append(params["name"])
        return dict(structuredContent=dict(hosts=HOSTS,problems=[]) if params["name"] == "monitor64_overview" else dict(services=TOLD,**silent) if params["arguments"]["host"] == "7" else {})
    return ask


def rows_in_database():
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM ci_fact WHERE tenant=%s",(tenant,)).fetchone()["n"]


from pathlib import Path
with patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p == "node64")), patch.object(node64,"origin",lambda:"https://node.invalid"), patch.object(node64,"ready",lambda:True), \
     patch.object(node64,"key_path",lambda:Path("/nowhere")), patch.dict(os.environ,{"NODE64_MCP_TOKEN":"t"}), patch.object(node64,"session",session):
    before = rows_in_database()
    d = call("GET","/inventory/storage/"+house,by="visitor"); tool = d["tools"][0]
    assert not tool["old"] and [r["name"] for r in tool["rows"]] == ["sdb (STAR-5)","Disk 1","/boot","lamp","Volume 1","/","ZFS sky","/share/NFS/copies-of-the-dome","/share/ZFS18_DATA","System"], tool["rows"]
    assert list(d["groups"]) == ["disk","space","folder","part"] and "192.0.2.60" not in json.dumps(d)
    # Opened again at once, nobody is asked again. A machine that the tool does not know, a service and somebody else's CI say nothing.
    n = len(asked); assert call("GET","/inventory/storage/"+house) and len(asked) == n
    assert call("GET","/inventory/storage/"+lamp)["tools"] == [] and call("GET","/inventory/storage/"+club)["tools"] == []
    call("GET","/inventory/storage/"+house,code=404,by="far"); call("GET","/inventory/storage/nothing",code=404)
    agent = live.for_agent(connect,tenant,"guide",house)["disks_and_storage"][0]
    assert agent["folders_with_internal_names"] == 1 and "Data" in agent["what"] and "ZFS18" not in json.dumps(agent) and "copies-of-the-dome" in json.dumps(agent)
    assert "disks_and_storage" not in live.for_agent(connect,tenant,"guide",lamp)
    # The machine is silent: the last known values, and called that.
    silent["unreachable"] = "no answer"; live._lists.clear(); tool = call("GET","/inventory/storage/"+house)["tools"][0]; assert tool["old"] and {r["state"] for r in tool["rows"]} == {"unknown"}
    assert "last known" in live.for_agent(connect,tenant,"guide",house)["disks_and_storage"][0]["note"]
    # A tool that fails says so, without its own words.
    live._lists.clear()
    with patch.object(node64,"storage",side_effect=ValueError("secret words")):
        tool = call("GET","/inventory/storage/"+house)["tools"][0]; assert tool["error"] == "Could not ask Node64 about the disks." and tool["rows"] == []
    assert rows_in_database() == before
print("PASS disks, storage and folders of a machine, seen now and never stored")
