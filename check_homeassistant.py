"""An invented stargazers' cabin. A small program answers like Home Assistant and writes down everything it is asked."""
import json
import os
import tempfile
import threading
from uuid import uuid4

from fastapi.testclient import TestClient
from websockets.sync.server import serve

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,HOMEASSISTANT_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import live
from api import app, connect
from apps import homeassistant as home

client = TestClient(app)
seen, asked = [], []


def device(key, name, maker="Nebula", model="Thing", room=None, via=None, macs=(), **more):
    return dict(id=key,name=name,name_by_user=None,manufacturer=maker,model=model,model_id=None,area_id=room,via_device_id=via,connections=[["mac",m] for m in macs],
                identifiers=[["nebula",key]],entry_type=None,disabled_by=None,serial_number=None,sw_version=None,parent_device_id=None) | more


class Cabin:
    """What Home Assistant answers, with a token of a normal user and one of an administrator."""
    def __init__(self, devices, areas):
        self.devices, self.areas, self.token, self.boss, self.broken = devices, areas, uuid4().hex, uuid4().hex, False
        self.server = serve(self.talk,"127.0.0.1",0)
        self.at = f"http://127.0.0.1:{self.server.socket.getsockname()[1]}"
        threading.Thread(target=self.server.serve_forever,daemon=True).start()

    def talk(self, link):
        link.send(json.dumps(dict(type="auth_required",ha_version="2026.12.0")))
        first = json.loads(link.recv()); asked.append(first["type"])
        if first["access_token"] not in (self.token,self.boss):
            return link.send(json.dumps(dict(type="auth_invalid",message="Invalid")))
        link.send(json.dumps(dict(type="auth_ok",ha_version="2026.12.0")))
        for raw in link:
            q = json.loads(raw); asked.append(q["type"]); assert set(q) == {"id","type"}, q
            boss = first["access_token"] == self.boss
            told = {"auth/current_user":dict(id="u1",name="Vega",is_owner=False,is_admin=boss),"config/device_registry/list":self.devices,"config/area_registry/list":self.areas}[q["type"]]
            link.send(json.dumps(dict(id=q["id"],type="result",success=True,result={"changed":1} if self.broken else told)))

    def stop(self):
        self.server.shutdown()


BRIDGE, HEATER, TWIN = "00:00:5e:00:53:01", "00:00:5e:00:53:02", "00:00:5e:00:53:03"
areas = [dict(area_id=k,name=n,floor_id=None) for k,n in (("dome","Dome"),("den","Vega's den"),("deck","Deck"))]
lamps = [device(f"lamp{n:02}",f"Secret lamp {n}",model="Lamp",room=("den","deck")[n%2],via="bridge") for n in range(24)]
others = [device("phone","Secret phone",room="den",identifiers=[["mobile_app","p1"]]), device("weather","Secret forecast",room="dome",entry_type="service"),
          device("guest","Secret machine",model="VM"), device("part","Secret port",model=None,parent_device_id="heater",room="dome"),
          device("off","Secret old thing",room="dome",disabled_by="user"), device("nameless","Secret network guest",model=None,room="dome"),
          # The screen is known by two integrations. One knows the serial number, the other one the version.
          device("screen1","Secret screen",model="Screen 5",room="dome",macs=[TWIN],serial_number="STAR0005"), device("screen2","Secret screen (2)",model="Screen 5",room="dome",macs=[TWIN.upper()],sw_version="9.1"),
          # Nobody gave the hub a room, but the blind is connected through it.
          device("hub","Secret hub",model="Hub 2"), device("blind","Secret blind",room="deck",via="hub"),
          *(device(f"rest{n}",f"Secret rest {n}",room="deck") for n in range(4))]
cabin = Cabin([device("bridge","Dome lamp bridge",maker="Signify Netherlands B.V.",model="Bridge",model_id="BR2",room="dome",macs=[BRIDGE],serial_number="STAR0001",sw_version="1.60"),
               device("heater","Dome heater",model="Heater 7",room="dome",macs=[HEATER],serial_number="STAR0002"),*lamps,*others],areas)
assert len(cabin.devices) == 40
hut = Cabin([device("stove","Hut stove",model="Stove",room="hut",macs=["00:00:5e:00:53:09"])],[dict(area_id="hut",name="Hut")])


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    seen.append(r.text)
    assert r.status_code == code, (url,r.status_code,r.text[:500])
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=state()["revision"])).get("ref")


def store():
    return next(a for a in call("GET","/apps")["apps"] if a["id"] == "homeassistant")


def add(short, at, token, code=200, **more):
    said = call("POST","/apps/homeassistant/connect",dict(endpoint=at,cluster=short,secret=token,revision=store()["revision"],**more),code)
    return said.get("message") or said["detail"]


def options(short, code=200):
    return call("GET","/apps/homeassistant/choices?connection="+short,code=code)


def choose(short, *ids, code=200):
    said = call("POST","/apps/homeassistant/choose",dict(cluster=short,chosen=list(ids),revision=store()["revision"]),code)
    return said.get("message") or said["detail"]


def scan(short, code=200):
    return call("POST",f"/inventory/discover?provider=homeassistant&connection={short}",{},code)


def accept(short, external, target=""):
    r = scan(short); row = next(x for x in r["rows"] if x["external"] == external)
    return call("POST","/inventory",dict(kind="link",provider="homeassistant",connection=short,ref=row["ref"],action="link" if target else "create",target=target or "new",proof=row["proof"],revision=r["revision"],reason="Checked"))


call("POST","/apps/homeassistant/install",dict(revision=0,settings={}))
known = save("item",name="Lamp box",category="Connected device",fields=dict(mac=BRIDGE))

# Only administrators connect, and what cannot work has its own sentence. Nothing is saved.
call("POST","/apps/homeassistant/connect",{},403,by="visitor")
for bad in (dict(at="cabin"),dict(at="ftp://127.0.0.1"),dict(at=cabin.at+"/path"),dict(at="http://a:b@127.0.0.1"),dict(token="short"),dict(short="My cabin!")):
    assert "Check the address" in add(**dict(dict(short="cabin",at=cabin.at,token=cabin.token,code=422),**bad))
assert "refused the token" in add("cabin",cabin.at,uuid4().hex,502) and "does not answer" in add("cabin","http://127.0.0.1:9",cabin.token,502)
assert "administrator" in add("cabin",cabin.at,cabin.boss,502)
before = len(asked); assert "your own network" in add("cabin","http://8.8.8.8",cabin.token,502) and len(asked) == before
cabin.broken = True; assert "was not understood" in add("cabin",cabin.at,cabin.token,502); cabin.broken = False
assert not store().get("connections") and not store()["enabled"]

# Connected, and still nothing comes along by itself.
said = add("cabin",cabin.at,cabin.token); assert said == "Connected. 33 devices can be chosen. Nothing is stored about them yet. Choose the ones you want.", said
assert "No device is chosen yet" in scan("cabin",502)["detail"]
call("GET","/apps/homeassistant/choices?connection=cabin",code=403,by="visitor"); options("nowhere",404)
got = options("cabin"); rows = {r["id"]:r for r in got["rows"]}
assert len(rows) == 33 and not any(r["chosen"] for r in rows.values()) and not {"phone","weather","guest","part","off","nameless"} & rows.keys()
assert rows["lamp01"]["through"] == "bridge" and rows["hub"]["room"] == "" and rows["blind"]["through"] == "hub" and rows["bridge"]["what"] == "Signify Netherlands B.V. Bridge (BR2)"
assert len({"screen1","screen2"} & rows.keys()) == 1, "one device is offered once"
assert {x["why"]:x["count"] for x in got["left_out"]} == {"Phones and tablets":1,"Services, not devices":1,"Parts of another device":1,"Switched off in Home Assistant":1,"Without a model":1,
                                                         "Without a room in Home Assistant":1,"Listed more than once":1}, got["left_out"]

# Two are chosen, two records appear. A device that is not on the list is refused.
assert "no longer there" in choose("cabin","heater","phone",code=502)
assert choose("cabin","heater","bridge").startswith("2 devices chosen.") and store()["connections"][0]["chosen"] == 2
r = scan("cabin"); by = {x["external"]:x for x in r["rows"]}
assert set(by) == {"heater","bridge"} and by["bridge"]["matches"] == [known] and by["bridge"]["match_reasons"][known] == ["MAC"] and by["heater"]["matches"] == []
assert by["bridge"]["fields"] == dict(mac=BRIDGE,maker="Signify Netherlands B.V.",model="Bridge (BR2)",serial="STAR0001",version="1.60",location="Dome"), by["bridge"]["fields"]
accept("cabin","bridge",known); accept("cabin","heater")
item = state()["item"][known]; assert item["resolved"]["serial"]["value"] == "STAR0001" and item["resolved"]["serial"]["priority"] == "Home Assistant" and not item["resolved"]["serial"]["provisional"], item["resolved"]["serial"]
heater = next(k for k,i in state()["item"].items() if i["name"] == "Dome heater"); assert state()["item"][heater]["category"] == "Connected device"

# Nothing about the others is anywhere: not in the database and not in a file.
def everything():
    with connect() as db:
        for name in [t["tablename"] for t in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()]:
            if db.execute("SELECT has_table_privilege(%s,'SELECT') AS ok",(name,)).fetchone()["ok"] and db.execute(
                    "SELECT 1 FROM information_schema.columns WHERE table_name=%s AND column_name='tenant'",(name,)).fetchone():
                yield name, json.dumps(db.execute(f'SELECT * FROM "{name}" WHERE tenant=%s',(tenant,)).fetchall(),default=str)
for name,told in everything():
    assert "Secret" not in told and "den" not in told.split('"') and cabin.token not in told, name
assert "Secret" not in json.dumps(home.connections()) and cabin.token.encode() not in home.key_path().read_bytes()

# One lamp is chosen later. Its bridge was confirmed, so what it depends on is suggested, and the bridge failing affects it.
cabin.devices.append(device("new","Secret new thing",room="dome")); assert len(scan("cabin")["rows"]) == 2, "a new device does not come by itself"
choose("cabin","lamp01"); assert home.config("cabin")["chosen"] == ["bridge","heater","lamp01"], "what the inventory uses stays, also if nobody ticks it"
accept("cabin","lamp01"); lamp = next(k for k,i in state()["item"].items() if i["name"] == "Secret lamp 1")
r = scan("cabin"); way, = r["placements"]; assert (way["guest"],way["host"],way["name"],way["why"]) == (lamp,known,"depends on","Connected through it"), r["placements"]
save("relation",subject=lamp,name="depends on",target=known)
from impact import impact
from inventory import snapshot
with connect() as db:
    assert lamp in {x["item"] for x in impact(snapshot(db,tenant),known)["affected"]}
assert not scan("cabin")["placements"]
# A blind brings the hub along that it is connected through.
choose("cabin","blind"); assert {"blind","hub"} <= set(home.config("cabin")["chosen"]); choose("cabin")

# A new name keeps the link, and a new version is a detail of a CI that is known.
cabin.devices[1]["name_by_user"] = "Warm corner"; cabin.devices[0]["sw_version"] = "1.61"
r = scan("cabin"); by = {x["external"]:x for x in r["rows"]}; assert by["heater"]["linked"] == heater and by["heater"]["name"] == "Warm corner"
from reconcile import plan_discovery
assert plan_discovery(r["rows"],state(),True)[by["bridge"]["ref"]][0] == "refresh", plan_discovery(r["rows"],state(),True)[by["bridge"]["ref"]]

# The bridge says what hangs on it. A device without a link is not asked about.
now = call("GET",f"/inventory/live/{known}/homeassistant?connection=cabin",by="visitor")["item"]
assert now["says"] == "24 devices connected through it" and now["notes"] == ["Deck 12, Vega's den 12"] and now["state"] == "noted" and not now["readings"], now
loose = save("item",name="Star map PC",category="Virtual machine",fields=dict(mac=TWIN)); assert call("GET","/inventory/live/"+loose)["sources"] == []

# Two homes beside each other. A new token keeps the choice, another home under the same name is noticed.
assert "1 device can be chosen" in add("hut",hut.at,hut.token); choose("hut","stove"); assert len(scan("hut")["rows"]) == 1
assert add("hut",cabin.at,cabin.token,409); assert "chosen before stay" in add("cabin",cabin.at,cabin.token,replace=True) and len(home.config("cabin")["chosen"]) == 3
hut2 = Cabin(hut.devices,hut.areas); assert "None of the reviewed records" in add("cabin",hut2.at,hut2.token,409,replace=True)
cabin.stop(); live._kept.clear(); assert "does not answer" in scan("cabin",502)["detail"] and len(scan("hut")["rows"]) == 1
assert state()["item"][known]["resolved"]["serial"]["value"] == "STAR0001"
tested = call("POST","/apps/homeassistant/test",dict(revision=store()["revision"],settings={}))["message"]; assert "cabin: Home Assistant does not answer" in tested and "hut: 1 resources" in tested, tested
call("POST","/apps/homeassistant/connection",dict(cluster="cabin",action="disconnect",revision=store()["revision"])); assert {c["cluster"] for c in store()["connections"]} == {"hut"} and known in state()["item"]

# It never asked for more than the list, and the token is in no answer.
assert set(asked) == {"auth",*home.QUESTIONS}, set(asked)
try:
    home.ask(home.config("hut"),"get_states"); raise AssertionError("a state could be asked for")
except ValueError as exc:
    assert not isinstance(exc,home.Told)
assert not any(t in text for text in seen for t in (cabin.token,cabin.boss,hut.token))
print("PASS only the chosen devices of a home come along, with what they are connected through, and nothing is asked about how people live")
private.cleanup()
