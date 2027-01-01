"""Autopilot of an invented observatory adds what is clear, says what it did, and leaves everything else to people."""
import json
import os
import tempfile
import threading
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login, private = uuid4().hex, uuid4().hex, tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,UNIFI_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("helper","reviewer"),("visitor","reader"))}))
from core import schedule
from api import app, connect
from apps import openrouter
from apps.kit import digest

client = TestClient(app)
DOME = dict(provider="unifi",connection="dome")


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=state()["revision"]),code).get("ref")


def record(source, name, uplink=None, port=None, **fields):
    row = dict(ref=digest([source,name]),provider="UniFi",instance="dome",source=source,external=name,name=name,fields=fields)
    return row | (dict(uplink=uplink,port=port) if source == "unifi_devices" else {})


def cable(name, mac, port, address=""):
    return dict(name=name,mac=mac,address=address,uplink=SWITCH,port=port,network=NET)


SWITCH, NET = digest(["unifi_devices","Dome switch"]), digest(["unifi_networks","Dome"])
rows = [record("unifi_devices","Dome switch",mac="02:00:00:00:00:02",version="7.1.0",maker="Ubiquiti"),record("unifi_devices","north",mac="02:00:00:00:00:03",version="7.1.0"),
        record("unifi_devices","South",mac="02:00:00:00:00:04",address="192.0.2.4"),record("unifi_networks","Dome",vlan=20,address_range="192.0.2.0/24")]
wired, note, meanwhile = [], [""], []


def read(settings):
    # The same source is also read in the background after a change, by threads of its own. Only the regular check, which this file
    # calls itself, may meet the interruption.
    while meanwhile and threading.current_thread() is threading.main_thread():
        meanwhile.pop()()
    count = {s:str(sum(r["source"] == s for r in rows))+note[0] for s in ("unifi_devices","unifi_networks")}
    return json.loads(json.dumps(rows)), count, json.loads(json.dumps(wired))


def scan():
    return call("POST","/inventory/discover?provider=unifi&connection=dome",{})


def pilot():
    return call("GET","/inventory/autopilot?provider=unifi&connection=dome")


def turn(action, code=200, by="guide"):
    return call("POST","/inventory/autopilot",dict(DOME,action=action,revision=pilot()["revision"]),code,by)


def back(code=200, **what):
    return call("POST","/inventory/autopilot/undo",dict(DOME,**what),code)


def tick():
    """The next regular check, without waiting for it."""
    with connect() as db:
        db.execute("""INSERT INTO discovery_run(tenant,provider,connection,actor,started_at,finished_at,outcome,counts,missing,trigger)
            VALUES (%s,'unifi','dome','schedule',now(),now()-interval '30 hours','complete','{}','[]','schedule')""",(tenant,))
    before = {x["id"] for x in pilot()["done"]}
    assert schedule.tick(connect).get(("unifi","dome")) in ("complete","partial")
    return [x for x in pilot()["done"] if x["id"] not in before][::-1]


def item(name):
    return next((k for k,i in state()["item"].items() if i["name"] == name),None)


def edges():
    s = state()
    return {(s["item"][r["subject"]]["name"],s["item"][r["target"]]["name"]):r.get("ports",[]) for r in s["relation"].values() if r["active"]}


def waiting():
    return {f["name"] for s in call("GET","/inventory/findings")["sources"] for f in s["findings"]}


patch("apps.unifi.read",read).start()
patch.object(openrouter,"generate",side_effect=AssertionError("Autopilot must not call a model")).start()
call("POST","/apps/unifi/install",dict(revision=0))
revision = next(a for a in call("GET","/apps")["apps"] if a["id"] == "unifi")["revision"]
call("POST","/apps/unifi/connect",dict(endpoint="https://gate.invalid",cluster="dome",secret="k"*40,replace=False,revision=revision))

# The same MAC address, only a similar name, and an address that somebody wrote down differently.
switch = save("item",name="Switch in the dome",category="Network device",fields=dict(mac="02-00-00-00-00-02"))
north = save("item",name="North",category="Network device",fields={})
south = save("item",name="Garden wifi",category="Network device",fields=dict(mac="02:00:00:00:00:04",address="192.0.2.99"))
server = save("item",name="Star server",category="Host",fields=dict(mac="02:00:00:00:0a:01"))

# Off at first. It notes what it would do, and changes nothing.
start = state()["revision"]; scan(); p = pilot()
assert (p["state"],p["regular"],p["done"]) == ("off",False,[]) and state()["revision"] == start
assert sorted(p["compared"]["waiting"]) == ["Dome switch is Switch in the dome, by MAC","New: Dome, Network segment"], p["compared"]
turn("on",409); turn("explode",422); turn("on",403,"helper"); turn("on",403,"visitor"); call("GET","/inventory/autopilot?provider=unifi&connection=dome",code=403,by="helper")
plan = call("GET","/inventory/schedule?provider=unifi&connection=dome")
call("POST","/inventory/schedule",dict(DOME,action="on",minutes=60,revision=plan["revision"]))
assert tick() == [] and state()["revision"] == start, "a regular check alone changes nothing"
assert len(pilot()["compared"]["waiting"]) == 2, "noted once"

# On: the exact match is linked and the network is added. Name and contradiction wait for a person.
assert turn("on")["state"] == "on"
did = tick(); assert [x["title"] for x in did] == ["Dome switch is Switch in the dome, by MAC","New: Dome, Network segment"], did
s = state(); assert s["link"][SWITCH]["target"] == switch and s["item"][item("Dome")]["category"] == "Network segment"
assert s["link"][SWITCH]["actor"] == "autopilot" and s["link"][SWITCH]["reason"].startswith("Added automatically. The record fits exactly one CI by MAC")
assert waiting() == {"north","South"} and not {r["ref"] for r in rows[1:3]} & set(s["link"])
assert pilot()["compared"]["agreed"] == 2 and tick() == []

# A cable, a moved cable, and taking that back.
wired.append(cable("star","02:00:00:00:0a:01",3)); tick()
assert edges() == {("Star server","Switch in the dome"):[3],("Star server","Dome"):[]}
wired[0]["port"] = 5; moved = tick(); assert [x["title"] for x in moved] == ["Star server depends on Switch in the dome, port 5"] and edges()["Star server","Switch in the dome"] == [5]
assert not any("Star server" in n for n in waiting())
back(change=moved[0]["id"]); assert edges()["Star server","Switch in the dome"] == [3]
back(409,change=moved[0]["id"]); back(422); back(422,run=1,change=1)
assert tick() == [] and edges()["Star server","Switch in the dome"] == [3] and any("Star server" in n for n in waiting()), "taken back means: ask"

# A detail, and a whole run taken back.
rows[0]["fields"]["version"] = "7.2.0"; new = tick(); assert [x["title"] for x in new] == ["Dome switch: version"] and state()["source"][SWITCH]["fields"]["version"] == "7.2.0"
back(run=new[0]["run"]); assert state()["source"][SWITCH]["fields"]["version"] == "7.1.0" and tick() == []
rows[0]["fields"]["version"] = "7.3.0"; assert len(tick()) == 1 and pilot()["state"] == "on"

# The third one taken back stops it. The network is retired and does not come back.
rows.append(record("unifi_networks","Workshop",vlan=30)); new = tick(); shed = item("Workshop"); assert shed
stopped = back(change=new[0]["id"]); assert stopped["state"] == "stopped" and "3 of its changes" in stopped["reason"]
assert state()["item"][shed]["life"]["state"] == "retired" and tick() == []
turn("on"); assert tick() == []

# Somebody worked on it since: nothing is lost without asking.
rows.append(record("unifi_networks","Garden",vlan=40)); new = tick(); garden = item("Garden")
save("item",ref=garden,name="Garden",category="Network segment",fields={},reason="For the lamps"); assert "changed since" in back(409,change=new[0]["id"])["detail"]

# Unusually much at once: nothing changes, and it says so once.
before = state()["revision"]; many = [record("unifi_networks",f"Field {n}",vlan=100+n) for n in range(5)]; rows += many
assert tick() == [] and tick() == [] and state()["revision"] == before
held = pilot()["held"]; assert "5 changes at once are unusual" in held["text"] and "limit for this source is 3" in held["text"] and len(held["titles"]) == 5 and {"Field 1","Field 4"} <= waiting()
del rows[-3:]; assert len(tick()) == 2 and pilot()["held"] is None
# An incomplete answer is no reason to change anything.
rows.append(many[-1]); note[0] = " (partial)"; assert tick() == []; note[0] = ""; assert len(tick()) == 1

# Paused, or the app switched off, while the source was being read: nothing is written any more.
def regular(action):
    plan = call("GET","/inventory/schedule?provider=unifi&connection=dome")
    return call("POST","/inventory/schedule",dict(DOME,action=action,minutes=plan["minutes"],revision=plan["revision"]))


def switched(action):
    app = next(a for a in call("GET","/apps")["apps"] if a["id"] == "unifi")
    call("POST","/apps/unifi/"+action,dict(revision=app["revision"]))


rows.append(record("unifi_networks","Pond",vlan=60)); before = state()["revision"]
for stop,again in ((lambda:regular("pause"),lambda:None),(lambda:switched("disable"),lambda:switched("enable"))):
    meanwhile.append(stop); assert tick() == [] and not meanwhile and state()["revision"] == before and not item("Pond")
    again(); scan(); regular("on")
assert [x["title"] for x in tick()] == ["New: Pond, Network segment"] and item("Pond")

# A person decided against it: it is not overruled, and the comparison says so.
turn("off"); rows.append(record("unifi_networks","Attic",vlan=50)); row = next(r for r in scan()["rows"] if r["name"] == "Attic")
save("link",ref=row["ref"],action="skip",provider="unifi",connection="dome",proof=row["proof"],reason="Not ours")
turn("on"); assert tick() == [] and pilot()["compared"]["differed"] == ["New: Attic, Network segment"]
assert call("GET","/overview?view=everything")["sources"]["rows"][0]["added"] >= 5

# Whatever it wrote: no service, nobody responsible, nothing retired, no state of an item. And each change names who allowed it.
with connect() as db:
    wrote = db.execute("SELECT kind,body FROM inventory_revision WHERE tenant=%s AND actor='autopilot'",(tenant,)).fetchall()
    assert {r["kind"] for r in wrote} == {"item","source","link","relation"}
    for r in wrote:
        assert r["kind"] != "item" or set(r["body"]) == {"name","category","place","fields","reason"} and r["body"]["category"] == "Network segment", r
    assert {r["actor"] for r in db.execute("SELECT actor FROM autopilot_change WHERE tenant=%s AND outcome='done'",(tenant,)).fetchall()} == {"guide"}
    for table in ("knowledge_scope","proposal","directory_revision"):
        assert not db.execute(f"SELECT 1 FROM {table} WHERE tenant=%s LIMIT 1",(tenant,)).fetchone(), table
print("PASS autopilot adds only what is clear, explains it, and takes it back")
private.cleanup()
