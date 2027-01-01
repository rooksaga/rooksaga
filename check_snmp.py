"""An invented stargazing club asks its devices what they are. The devices are small programs that answer real SNMP questions."""
import asyncio
import json
import os
import socket
import tempfile
import threading
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,SNMP_PRIVATE_DIR=private.name,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from pysnmp.carrier.asyncio.dgram import udp
from pysnmp.entity import config, engine
from pysnmp.entity.rfc3413 import cmdrsp, context
from pysnmp.hlapi.v3arch import asyncio as hlapi
from pysnmp.proto import rfc1902, rfc1905
from pysnmp.smi.instrum import AbstractMibInstrumController

from core import live
from api import app, connect
from apps import snmp

client = TestClient(app)
secrets, asked, written, seen = [], [], [], []


def secret():
    secrets.append(uuid4().hex); return secrets[-1]


class Values(AbstractMibInstrumController):
    """What an invented device has to say, in the order of its numbers."""
    def __init__(self, rows):
        self.rows = {tuple(int(n) for n in k.split(".")):v for k,v in rows.items()}

    def read_variables(self, *wanted, **_):
        asked.extend(".".join(map(str,tuple(n))) for n,_ in wanted)
        return [(n,self.rows.get(tuple(n),rfc1905.noSuchObject)) for n,_ in wanted]

    def read_next_variables(self, *wanted, **_):
        asked.extend(".".join(map(str,tuple(n))) for n,_ in wanted)
        after = [min((k for k in self.rows if k > tuple(n)),default=None) for n,_ in wanted]
        return [(rfc1902.ObjectName(k),self.rows[k]) if k else (n,rfc1905.endOfMibView) for k,(n,_) in zip(after,wanted)]

    def write_variables(self, *wanted, **_):
        written.append(wanted); return wanted


def free():
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1",0)); return s.getsockname()[1]


class Invented:
    """A device that answers on a port of its own, until it sleeps."""
    def __init__(self, rows, user="", password="", privacy="", check=None, lock=None, community=""):
        self.values, self.port, up = Values(rows), free(), threading.Event()

        def run():
            self.loop = asyncio.new_event_loop(); asyncio.set_event_loop(self.loop)
            e = engine.SnmpEngine()
            config.add_transport(e,udp.DOMAIN_NAME,udp.UdpAsyncioTransport(loop=self.loop).open_server_mode(("127.0.0.1",self.port)))
            if community:
                config.add_v1_system(e,"club",community); config.add_vacm_user(e,2,"club","noAuthNoPriv",(1,3,6),(1,3,6))
            else:
                config.add_v3_user(e,user,check,password,lock,privacy); config.add_vacm_user(e,3,user,"authPriv",(1,3,6),(1,3,6))
            c = context.SnmpContext(e); c.unregister_context_name(b""); c.register_context_name(b"",self.values)
            for answers in (cmdrsp.GetCommandResponder,cmdrsp.NextCommandResponder,cmdrsp.BulkCommandResponder,cmdrsp.SetCommandResponder):
                answers(e,c)
            self.loop.call_soon(up.set); self.loop.run_forever(); e.close_dispatcher()
        self.thread = threading.Thread(target=run,daemon=True); self.thread.start(); assert up.wait(20)

    def sleep(self):
        self.loop.call_soon_threadsafe(self.loop.stop); self.thread.join(10)

    @property
    def at(self):
        return f"127.0.0.1:{self.port}"


words, count = rfc1902.OctetString, rfc1902.Integer32
MAC = "00005e00530"            # Addresses that are kept free for examples.


def device(name, who, *ports, place="Dome", layers=72, **more):
    rows = {snmp.WHO:rfc1902.ObjectIdentifier(who),snmp.SINCE:rfc1902.TimeTicks(100),snmp.STARTED:rfc1902.TimeTicks(8640000),snmp.NAME:words(name),snmp.PLACE:words(place),snmp.LAYERS:count(layers)}
    for i,(kind,mac,up) in enumerate(ports,1):
        rows |= {f"{snmp.KIND}.{i}":count(kind),f"{snmp.CARD}.{i}":words(hexValue=mac),f"{snmp.STATE}.{i}":count(up)}
    return rows | {k.replace("_","."):v for k,v in more.items()}


def own(maker, software="", **values):
    row = next(r for r in snmp.MAKERS["own"] if r["maker"] == maker and r.get("software","") == software)
    return {row[k]:v if isinstance(v,count) else words(v) for k,v in values.items()}


archive_password, archive_second, box_password, community, printer_password = (secret() for _ in range(5))
sha1, sha256, sha512, aes = hlapi.usmHMACSHAAuthProtocol, hlapi.usmHMAC192SHA256AuthProtocol, hlapi.usmHMAC384SHA512AuthProtocol, hlapi.usmAesCfb128Protocol
# A storage system with two cards, a loop, an empty port and a bridge for containers. It knows only the older check, as many do.
archive = Invented(device("star-archive","1.3.6.1.4.1.24681",(24,"",1),(6,MAC+"1",1),(6,MAC+"2",2),(6,"0242ac110002",1),(6,"000000000000",2))
                   | own("QNAP","QuTS hero",model="TS-900",serial="STAR0001\0\0",version="h5.2.1",newer=count(1)),"reader",archive_password,archive_second,sha1,aes)
box = Invented(device("small-box","1.3.6.1.4.1.8072.3.2.10",(6,MAC+"3",1)) | own("Synology","DSM",model="DS-90",serial="STAR0002",version="DSM 7.2",newer=count(2)),"moon",box_password,box_password,sha512,aes)
switch = Invented(device("","1.3.6.1.4.1.4526.100",*((6,f"00005e0053{n:02x}",1 if n%2 else 2) for n in range(0x20,0x50)),layers=2)
                  | {snmp.BRIDGE:words(hexValue="00005e005320"),snmp.CHASSIS["model"]:words("Switch 48"),snmp.CHASSIS["serial"]:words("STAR0003"),snmp.CHASSIS["version"]:words("6.1")},community=community)
printer = Invented(device("star-charts","1.3.6.1.4.1.2435.2.3",(6,MAC+"5",1)) | {snmp.PRINTER["serial"]:words("STAR0004"),snmp.PRINTER["model"]:words("Chart printer 7")},"ink",printer_password,printer_password,sha256,aes)
nobody = Invented(device("telescope","1.3.6.1.4.1.99999.1",(6,MAC+"6",1)),"eye",printer_password,printer_password,sha256,aes)

# An address that nobody entered. Whoever sends something there is caught.
stranger = socket.socket(socket.AF_INET,socket.SOCK_DGRAM); stranger.bind(("127.0.0.1",0)); stranger.setblocking(False)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    seen.append(r.text)
    assert r.status_code == code, (url,r.status_code,r.text[:400])
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.get("reason","Checked"),revision=state()["revision"]),code).get("ref")


def store():
    return next(a for a in call("GET","/apps")["apps"] if a["id"] == "snmp")


def add(short, at, user="", password="", privacy="", version="3", code=200, **more):
    said = call("POST","/apps/snmp/connect",dict(endpoint=at,cluster=short,version=version,user=user,secret=password,privacy=privacy,revision=store()["revision"],**more),code)
    return said.get("message") or said["detail"]


def scan(short, code=200):
    return call("POST",f"/inventory/discover?provider=snmp&connection={short}",{},code)


def accept(r, row, target):
    return call("POST","/inventory",dict(kind="link",provider="snmp",connection=row["instance"],ref=row["ref"],action="link",target=target,proof=row["proof"],revision=r["revision"],reason="Checked"))


call("POST","/apps/snmp/install",dict(revision=0,settings={}))
known = save("item",name="Archive",category="Storage system",fields=dict(mac="00:00:5e:00:53:01"))

# What a person enters is checked, and only administrators may.
call("POST","/apps/snmp/connect",{},403,by="visitor")
for bad in (dict(at="",user="reader",password=archive_password),dict(at="http://127.0.0.1",user="reader",password=archive_password),dict(at=archive.at,user="reader",password="short"),
            dict(at=archive.at,password=archive_password),dict(at="127.0.0.1:99999",user="reader",password=archive_password),dict(at=archive.at,user="reader",password=archive_password,version="1")):
    assert "Check the address" in add("archive",code=422,**bad)
assert "single device" in add("archive","224.0.0.1","reader",archive_password,code=502) and "leads to no address" in add("archive","nowhere.invalid","reader",archive_password,code=502)

# Each thing that can go wrong has its own sentence, and nothing is saved.
for user,password,second in (("reader",secret(),archive_second),("reader",archive_password,secret()),("somebody",archive_password,archive_second)):
    assert "refused the sign-in" in add("archive",archive.at,user,password,second,code=502), (user,)
assert "address of the server" in add("archive",f"127.0.0.1:{free()}","reader",archive_password,code=502)
assert "wrong password looks the same" in add("switch",switch.at,password=secret(),version="2",code=502)
assert not store().get("connections") and not store()["enabled"]

# Several devices at the same time, each with a sign-in of its own. Which safe method they use was not asked from anybody.
said = add("archive",archive.at,"reader",archive_password,archive_second); assert "calls itself star-archive. It is: QNAP TS-900. Review" in said, said
assert "It is: Synology DS-90." in add("box",box.at,"moon",box_password)
said = add("switch",switch.at,password=community,version="2"); assert "It is: Netgear Switch 48." in said and "calls itself switch" in said, said
assert "Brother Chart printer 7" in add("printer",printer.at,"ink",printer_password)
said = add("telescope",nobody.at,"eye",printer_password); assert "Not reported: maker, model, serial number. You can enter that by hand." in said, said
assert snmp.config("archive")["ways"] == ["sha1","aes128"] and snmp.config("box")["ways"] == ["sha512","aes128"]
assert add("archive",free_at := f"127.0.0.1:{free()}","reader",archive_password,code=409) and add("second",archive.at,"reader",archive_password,archive_second,code=409)
assert len(store()["connections"]) == 5

# The storage system is recognized by one of its cards. Made-up addresses of containers and empty ports are left out.
r = scan("archive"); row, = r["rows"]
assert row["fields"] == dict(address="127.0.0.1",mac="00:00:5e:00:53:01, 00:00:5e:00:53:02",maker="QNAP",model="TS-900",serial="STAR0001",software="QuTS hero",version="h5.2.1",location="Dome"), row["fields"]
assert row["matches"] == [known] and row["match_reasons"][known] == ["MAC"] and row["category"] == "Storage system"
accept(r,row,known)
got = state()["item"][known]["resolved"]; assert got["serial"]["value"] == "STAR0001" and got["version"]["value"] == "h5.2.1", got
rows = {short:scan(short)["rows"][0] for short in ("box","switch","printer","telescope")}
assert {k:v["category"] for k,v in rows.items()} == dict(box="Storage system",switch="Network device",printer="Connected device",telescope="Connected device")
assert rows["switch"]["fields"]["mac"] == "00:00:5e:00:53:20" and rows["printer"]["fields"]["device_kind"] == "Printer" and rows["box"]["fields"]["version"] == "DSM 7.2"
assert set(rows["telescope"]["fields"]) == {"mac","address","location"}, "an unknown maker still gives the basics, and nothing is guessed"

# Right now: only the device that was confirmed for a CI is asked about it.
camera = save("item",name="Camera computer",category="Virtual machine",fields=dict(mac="00:00:5e:00:53:03"))
assert [s["connection"] for s in call("GET","/inventory/live/"+known)["sources"]] == ["archive"] and call("GET","/inventory/live/"+camera)["sources"] == []
now = call("GET",f"/inventory/live/{known}/snmp?connection=archive",by="visitor")
assert now["item"]["state"] == "working" and now["item"]["readings"] == dict(uptime_seconds=86400) and now["item"]["notes"] == ["1 of 2 network ports in use","Newer firmware is available"], now

# A new version is a detail of a CI that is known. A new serial number is another device.
archive.values.rows |= Values(own("QNAP","QuTS hero",version="h5.3.0")).rows
r = scan("archive"); assert r["rows"][0]["linked"] == known and not r["rows"][0]["unchanged"]
from core.reconcile import plan_discovery
assert plan_discovery(r["rows"],state(),True)[r["rows"][0]["ref"]][0] == "refresh"
archive.values.rows |= Values(own("QNAP","QuTS hero",serial="STAR0009")).rows
r = scan("archive"); assert plan_discovery(r["rows"],state(),True)[r["rows"][0]["ref"]][0] == "review"

# One device sleeps. The others are read as before, and what was known stays.
archive.sleep(); live._kept.clear()
assert "does not answer" in scan("archive",502)["detail"] and scan("box")["rows"][0]["name"] == "small-box"
assert state()["item"][known]["resolved"]["serial"]["value"] == "STAR0001"
now = call("GET",f"/inventory/live/{known}/snmp?connection=archive"); assert now["item"]["says"] == "Does not answer" and now["item"]["silent"] and "still be running" in now["item"]["notes"][0]
tested = call("POST","/apps/snmp/test",dict(revision=store()["revision"],settings={}))["message"]; assert "archive: The device does not answer" in tested and "box: 1 resources" in tested, tested

# Pause and remove belong to one device.
call("POST","/apps/snmp/connection",dict(cluster="box",action="pause",revision=store()["revision"])); scan("box",422)
assert "Remove the user in the device" in call("POST","/apps/snmp/connection",dict(cluster="printer",action="disconnect",revision=store()["revision"]))["message"]
assert {c["cluster"] for c in store()["connections"]} == {"archive","box","switch","telescope"} and scan("switch")["rows"]

# Only what is on the list was asked, only there, and nothing was ever written.
allowed = tuple(snmp.NUMBERS); assert asked and all(n in snmp.NUMBERS or n.startswith(tuple(t+"." for t in snmp.TABLES)) for n in asked), set(asked)-set(allowed)
assert not written
try:
    raise AssertionError(("somebody was asked who was not named",stranger.recvfrom(100)))
except BlockingIOError:
    pass
# No password stands in an answer, in the database or unprotected in a file.
with connect() as db:
    for name in [t["tablename"] for t in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='public'").fetchall()]:
        if db.execute("SELECT has_table_privilege(%s,'SELECT') AS ok",(name,)).fetchone()["ok"]:
            told = json.dumps(db.execute(f'SELECT * FROM "{name}"').fetchall(),default=str); assert not any(s in told for s in secrets), name
assert not any(s in text for s in secrets for text in seen) and not any(s in snmp.key_path().read_bytes().decode("latin-1") for s in secrets)
print("PASS devices of any maker say what they are, each with its own sign-in, and nobody else is asked")
private.cleanup()
