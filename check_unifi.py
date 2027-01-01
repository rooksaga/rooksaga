"""An invented stargazing club reads its network devices. A person confirms them, and what they are plugged into."""
import datetime
import json
import os
import ssl
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qsl
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login, secret = [uuid4().hex for _ in range(3)]
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=n if n != "guide" else "administrator") for n in ("guide","reader")}))
from api import app
from apps import unifi

client = TestClient(app)
client.auth = ("guide",login)
SITE = str(uuid4())
real, asked, down = httpx.Client, [], set()


def device(name, mac, model, features, up=None, state="ONLINE", ip="192.0.2.1"):
    return dict(id=str(uuid4()),name=name,macAddress=mac,model=model,features=features,interfaces=["ports"],state=state,ipAddress=ip,
                supported=True,firmwareVersion="7.1.0",firmwareUpdatable=False,_up=up)


gate = device("Gate","02:00:00:00:00:01","Dome Gateway",["gateway","switching"])
switch = device("Dome switch","02-00-00-00-00-02","Switch 8",["switching"],gate,ip="192.0.2.2")
north = device("North","020000000003","Access Point X",["accessPoint"],switch,ip="192.0.2.3")
south = device("South","02:00:00:00:00:04","Access Point X",["accessPoint"],switch,ip="192.0.2.4")
stranger = device("Neighbour","02:00:00:00:00:99","Access Point X",["accessPoint"],state="PENDING_ADOPTION")
devices = [gate,switch,north,south,stranger]


def network(name, vlan, start, management="GATEWAY", enabled=True, **more):
    return dict(id=str(uuid4()),name=name,vlanId=vlan,management=management,enabled=enabled,default=vlan == 1,
                metadata=dict(origin="USER_DEFINED"),**more,**({"ipv4Configuration":dict(hostIpAddress=start,prefixLength=24)} if start else {}))


def cable(name, mac, ip, to, port, kind="WIRED"):
    return dict(id=str(uuid4()),name=name,macAddress=mac,ipAddress=ip,uplinkDeviceId=to["id"],type=kind,access={},connectedAt="x",_port=port)


networks = [network("Dome",20,"192.0.2.1"),network("Workshop",30,"198.51.100.1"),network("Old",40,"203.0.113.1",enabled=False)]
cables, air = [], []


def answer(path, query):
    """The console, as its documentation describes it."""
    path = path.removeprefix(unifi.BASE)
    if path == "/v1/sites":
        rows = [dict(id=SITE,internalReference="default",name="Observatory")]
    elif path == f"/v1/sites/{SITE}/clients":
        assert query["filter"] in ("type.eq('WIRED')","type.eq('WIRELESS')")
        rows = [{k:v for k,v in c.items() if k != "_port"} for c in cables] if "WIRED'" in query["filter"] else [dict(type="WIRELESS",macAddress=m,connectedAt="2030-05-10T08:00:00Z") for m,_,_ in air]
    elif path == f"/v1/sites/{SITE}/networks":
        rows = [{k:v for k,v in n.items() if k != "ipv4Configuration"} for n in networks]
    elif "/networks/" in path:
        return next(n for n in networks if path == f"/v1/sites/{SITE}/networks/{n['id']}")
    elif path == f"/v1/sites/{SITE}/devices":
        rows = [{k:v for k,v in d.items() if k != "_up"} for d in devices]
    else:
        d = next(d for d in devices if path == f"/v1/sites/{SITE}/devices/{d['id']}")
        return {k:v for k,v in d.items() if k != "_up"} | dict(configurationId="x",features={},interfaces={},uplink=dict(deviceId=d["_up"]["id"]) if d["_up"] else None)
    offset, limit = int(query["offset"]), int(query["limit"])
    assert limit <= 200
    part = rows[offset:offset+limit]
    return dict(offset=offset,limit=limit,count=len(part),totalCount=len(rows),data=part)


def older(path):
    """What the undocumented interface adds: the port. It names everybody, so most of it must be ignored."""
    if silent:
        return httpx.Response(404,text="gone")
    if path == "/proxy/network/api/s/default/stat/sta":
        rows = [dict(mac=c["macAddress"].lower(),is_wired=True,sw_mac=next(d for d in devices if d["id"] == c["uplinkDeviceId"])["macAddress"],sw_port=c["_port"]) for c in cables]
        rows.append(dict(mac="02:00:00:00:00:77",is_wired=False,hostname="phone-of-a-guest",ap_mac="x"))
        rows += [dict(mac=m,is_wired=False,hostname=h,ap_mac="x",**({"name":n} if n else {})) for m,h,n in air]
    else:
        assert path == "/proxy/network/api/s/default/stat/device"
        rows = [dict(mac=d["macAddress"],uplink=dict(uplink_mac=d["_up"]["macAddress"],uplink_remote_port=7) if d["_up"] else {}) for d in devices if d["state"] == "ONLINE"]
    return httpx.Response(200,json=dict(data=rows))


silent = set()


def handle(request):
    assert request.method == "GET" and request.headers["x-api-key"] == secret and request.url.host == "gate.invalid"
    asked.append(request.url.path)
    assert not any(w in request.url.path for w in ("wifi","vpn","firewall","actions","cmd"))
    if "/api/" in request.url.path:
        return older(request.url.path)
    if down and int(request.url.params.get("offset",0)) >= 200:
        return httpx.Response(500,text=secret)
    return httpx.Response(200,json=answer(request.url.path,request.url.params))


def call(method, url, body=None, code=200):
    r = client.request(method,url,json=body,headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    assert secret not in r.text
    return r.json()


def state():
    return call("GET","/inventory")


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,revision=state()["revision"]),code).get("ref")


def scan(code=200, console="dome"):
    return call("POST",f"/inventory/discover?provider=unifi&connection={console}",{},code)


def store():
    return next(a for a in call("GET","/apps")["apps"] if a["id"] == "unifi")


def add(code=200, **more):
    return call("POST","/apps/unifi/connect",dict(dict(endpoint="https://gate.invalid",cluster="dome",secret=secret,replace=False,revision=store()["revision"]),**more),code)


def by_name(result):
    return {r["name"]:r for r in result["rows"]}


def connect_all(code=200, pick=lambda p:True):
    found = [p["id"] for p in scan()["placements"] if pick(p)]
    return call("POST","/inventory/apply-connections",dict(provider="unifi",connection="dome",chosen=found,reason="As reported"),code)


def accept(name, action="create", target="", code=200):
    row = by_name(scan())[name]
    return save("link",code,provider="unifi",connection="dome",ref=row["ref"],proof=row["proof"],action=action,target=target,reason="Seen in the dome")


with tempfile.TemporaryDirectory() as private, patch.dict(os.environ,UNIFI_PRIVATE_DIR=private):
    call("POST","/apps/unifi/install",dict(revision=0))
    with patch("httpx.Client",side_effect=lambda **kw:real(transport=httpx.MockTransport(handle),**kw)):
        for wrong in (dict(endpoint="http://gate.invalid"),dict(endpoint="https://gate.invalid/x"),dict(endpoint="https://a@gate.invalid"),
                      dict(endpoint="https://gate.invalid:99999"),dict(cluster="Dome 1"),dict(secret="short"),dict(fingerprint=1)):
            add(422,**wrong)
        assert not asked and not unifi.ready()
        client.auth = ("reader",login); call("POST","/apps/unifi/connect",{},403); client.auth = ("guide",login)
        assert "6 resources" in add()["message"] and unifi.key_path().stat().st_mode & 0o077 == 0
        assert store()["connections"] == [dict(cluster="dome",endpoint="https://gate.invalid",paused=False)]
        add(409); add(409,cluster="other"); scan(422,"harbor")

        result = scan(); rows = by_name(result)
        assert result["outcome"] == "complete" and set(rows) == {"Gate","Dome switch","North","South","Dome","Workshop"} and result["status"]["Not adopted, left out"] == "1"
        assert rows["Dome switch"]["fields"] == dict(mac="02:00:00:00:00:02",address="192.0.2.2",maker="Ubiquiti",model="Switch 8",kind="switch",
                                                     version="7.1.0",location="Observatory",power_state="online")
        assert rows["Gate"]["fields"]["kind"] == "gateway, switch" and rows["North"]["category"] == "Network device"
        assert "uplink" not in rows["North"] and all(p[0] == "review" for p in result["plan"].values()) and not result["placements"]

        # A known MAC address is a strong hint. Still, a person decides.
        known = save("item",name="Telescope wifi",category="Network device",reason="Wifi in the dome",place="",fields=dict(mac="02:00:00:00:00:03"))
        assert by_name(scan())["North"]["match_reasons"] == {known:["MAC"]}
        accept("North","link",known); accept("South"); accept("Dome switch"); accept("Gate")
        accept("South","create",code=409)
        ids = {r["name"]:r["linked"] for r in scan()["rows"]}
        found = {(p["guest"],p["host"],p["name"]) for p in scan()["placements"]}
        assert found == {(known,ids["Dome switch"],"depends on"),(ids["South"],ids["Dome switch"],"depends on"),(ids["Dome switch"],ids["Gate"],"depends on")}
        for guest,host,name in found:
            save("relation",subject=guest,target=host,name=name,reason="Reported uplink")
        # What was confirmed by hand has no port yet. The source adds it.
        assert {tuple(p["ports"]) for p in scan()["placements"]} == {(7,)} and all(p["was"] == [] == p["previous"] for p in scan()["placements"])
        connect_all()
        assert not scan()["placements"] and all(r["ports"] == [7] for r in state()["relation"].values() if r["active"])
        affected = json.dumps(call("GET","/inventory/impact/"+ids["Dome switch"]))
        assert "Telescope wifi" in affected and "South" in affected and "Gate" not in affected
        # Plugged in somewhere else: a contradiction to look at, not a silent change.
        south["_up"] = gate
        moved = scan()["placements"]; assert [(p["guest"],p["host"],p["previous"]) for p in moved] == [(ids["South"],ids["Gate"],[ids["Dome switch"]])]
        south["_up"] = switch

        # Networks, and the machines on a cable. A guest's phone is nowhere, and a stranger is shown but not saved.
        assert by_name(scan())["Workshop"]["fields"] == dict(vlan=30,address_range="198.51.100.0/24",location="Observatory")
        accept("Dome"); dome = by_name(scan())["Dome"]["linked"]; assert [(p["guest"],p["host"],p["ports"]) for p in scan()["placements"]] == [(dome,ids["Gate"],[])]; connect_all()
        host = save("item",name="Star host",category="Host",reason="Runs the dome",place="",fields=dict(address="192.0.2.50"))
        guest = save("item",name="Gallery machine",category="Virtual machine",reason="Shows photos",place="",fields=dict(address="192.0.2.51"))
        site = save("item",name="Star page",category="Proxy route",reason="Public page",place="",fields=dict(address="192.0.2.50"))
        twins = [save("item",name=n,category="Host",reason="Spare",place="",fields=dict(address="192.0.2.60")) for n in ("Spare A","Spare B")]
        cables += [cable("star-host","02:00:00:00:0a:01","192.0.2.50",switch,3),cable("gallery","02:00:00:00:0a:02","192.0.2.51",switch,3),
                   cable("printer","02:00:00:00:0a:03","198.51.100.9",gate,4),cable("spare","02:00:00:00:0a:04","192.0.2.60",switch,5)]
        result = scan(); w = result["wired"]
        assert (w["total"],w["matched"],w["through"],w["ports"],w["waiting"]) == (4,2,1,True,[])
        assert [(o["name"],o["switch"],o["port"],o["network"],o["unclear"]) for o in w["others"]] == [("spare","Dome switch",5,"Dome",2),("printer","Gate",4,"Workshop",0)]
        assert {(p["guest"],p["host"],tuple(p["ports"]),p["sure"]) for p in result["placements"]} == {(host,ids["Dome switch"],(3,),True),(host,dome,(),True),(guest,dome,(),True)}
        # A host that says nothing itself: all of its machines are seen on one port, so that is where it is plugged in.
        quiet = save("item",name="Quiet host",category="Host",reason="Runs two machines",place="",fields={})
        inside = [save("item",name=n,category="Virtual machine",reason="Test",place="",fields=dict(mac=m)) for n,m in (("Fern","02:00:00:00:0b:01"),("Oak","02:00:00:00:0b:02"))]
        for one in inside:
            save("relation",subject=one,target=quiet,name="runs on",reason="Reported")
        cables += [cable("fern","02:00:00:00:0b:01","",switch,6),cable("oak","02:00:00:00:0b:02","",switch,6)]
        about = [(p["host"],p["ports"],p["why"],p["sure"]) for p in scan()["placements"] if p["guest"] == quiet]; assert about == [(ids["Dome switch"],[6],"the port of its 2 machines",True)], about
        cables[-1]["_port"] = 7; assert not [p for p in scan()["placements"] if p["guest"] == quiet], "two ports prove nothing"
        cables[-1]["_port"] = 6; del cables[-1]; assert not [p for p in scan()["placements"] if p["guest"] == quiet], "one machine proves nothing"
        del cables[-1]
        assert "phone-of-a-guest" not in json.dumps(result) and result["status"]["Wired devices"] == "4"
        call("POST","/inventory/apply-connections",dict(provider="unifi",connection="dome",chosen=["x"],reason="Guess"),409)
        client.auth = ("reader",login); call("POST","/inventory/apply-connections",dict(provider="unifi",connection="dome",chosen=["x"],reason="Guess"),403); client.auth = ("guide",login)
        assert connect_all()["applied"] == 3 and not scan()["placements"]
        affected = json.dumps(call("GET","/inventory/impact/"+ids["Dome switch"])); assert "Star host" in affected and "Gallery machine" not in affected
        from api import connect
        with connect() as db:
            kept = json.dumps(db.execute("SELECT body FROM inventory_revision WHERE tenant=%s UNION ALL SELECT body FROM discovery_finding WHERE tenant=%s",(tenant,tenant)).fetchall())
        assert "printer" not in kept and "phone-of-a-guest" not in kept

        # Without the older interface the switch is still known, and a confirmed port stays.
        silent.add(1); result = scan(); assert not result["placements"] and result["wired"]["ports"] is False; silent.clear()

        # The cable moves. That is reported, also when nobody was looking, and the old connection ends when a person agrees.
        def waiting():
            return [f for s in call("GET","/inventory/findings")["sources"] if s["provider"] == "unifi" for f in s["findings"] if f["source"] == "connection"]
        cables[0]["_port"] = 6; p, = scan()["placements"]; assert (p["was"],p["ports"],p["previous"]) == ([3],[6],[])
        assert [f["name"] for f in waiting()] == ["Star host → Dome switch, port 6"]
        connect_all(); assert not waiting() and not scan()["placements"]
        cables[0].update(uplinkDeviceId=gate["id"],_port=2); p, = scan()["placements"]; assert p["previous"] == [ids["Dome switch"]] and len(waiting()) == 1
        assert connect_all() == dict(applied=1,replaced=1) and not waiting() and not scan()["placements"]
        assert "Star host" not in json.dumps(call("GET","/inventory/impact/"+ids["Dome switch"]))
        # Two cables are one connection with two ports. A name alone is only a hint.
        cables.append(cable("star-host-2","02:00:00:00:0a:05","192.0.2.50",gate,8)); p, = scan()["placements"]; assert p["ports"] == [2,8]; connect_all(); cables.pop()
        cables[0]["_port"] = 2; connect_all()
        cables.append(cable("Lamp box","02:00:00:00:0a:06","",switch,8)); lamp = save("item",name="Lamp box",category="Host",reason="Light",place="",fields={})
        p, = scan()["placements"]; assert p["guest"] == lamp and p["sure"] is False and p["why"] == "name or hostname"; cables.pop()
        # A console from before networks were offered.
        kept_networks, networks[:] = networks[:], []; assert scan()["outcome"] == "partial"; networks[:] = kept_networks

        # UniFi leads on what it knows best. State needs no review, new firmware is a small change, a new address or name keeps the link.
        assert state()["item"][known]["resolved"]["model"]["priority"] == "UniFi" and state()["item"][known]["resolved"]["model"]["value"] == "Access Point X"
        north["state"] = "OFFLINE"; row = by_name(scan())["North"]; assert row["unchanged"] and row["state"] == dict(power_state="offline")
        north["firmwareVersion"] = "7.2.0"; result = scan(); assert result["plan"][row["ref"]][0] == "refresh"
        call("POST","/inventory/apply-discovery",dict(provider="unifi",connection="dome",proof=result["batch"],reason="Firmware"))
        north.update(ipAddress="192.0.2.33",name="North side",id=str(uuid4())); row = by_name(scan())["North side"]
        assert row["linked"] == known and row["renamed"] and scan()["plan"][row["ref"]][0] == "review"
        north.update(ipAddress="192.0.2.3",name="North")

        # Replaced: the old one is missing, the new one is a new record.
        south["macAddress"] = "02:00:00:00:00:05"; result = scan()
        assert [m["name"] for m in result["missing"]] == ["South"] and by_name(result)["South"]["linked"] is None
        south["macAddress"] = "02:00:00:00:00:04"

        # Wireless devices. Only what somebody wrote about is a find, with its article. Everybody else is a number.
        MORE = "Other Wi-Fi devices, not saved"
        yard = save("place",name="Dome yard",category="site"); now = state()["item"][known]
        save("item",ref=known,name=now["name"],category=now["category"],reason=now["reason"],place=yard,fields=now["fields"])
        call("GET","/auth/me"); boss = next(k for k,e in call("GET","/knowledge/articles")["directory"].items() if e["name"] == "guide")
        paper = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Charging at the dome",markdown="The Comet Go box hangs beside the gate.",steward=boss,links=[dict(kind="item",ref=known)]))["article"]
        links = lambda:[l["ref"] for l in next(a for a in call("GET","/knowledge/articles")["published"] if a["article"] == paper)["links"]]
        air += [("00:00:5e:00:53:01","Comet-Go",""),("00:00:5e:00:53:02","hangs",""),("00:00:5e:00:53:03","visitors-tablet",""),("02:00:5e:00:53:04","Comet Go",""),("00:00:5e:00:53:05","x1","Tea kettle")]
        loose = lambda r:sorted(x["name"] for x in r["rows"] if x["source"] == "unifi_wireless")
        result = scan(); assert loose(result) == ["Comet-Go","Tea kettle"] and result["status"][MORE] == "4" and result["outcome"] == "complete", (loose(result),result["status"])
        assert "visitors-tablet" not in json.dumps(result) and "00:00:5e:00:53:02" not in json.dumps(result)
        def asked_about(name):
            return next(((t,c) for t in call("GET","/tasks")["tasks"] for c in t.get("cards",[]) if c.get("record") == name),(None,None))
        def reply(which, answer, code=200, **more):
            t, c = asked_about(which); return call("POST","/tasks/answer",dict(task=t["key"],replies=[dict(card=c["id"],version=c["version"],answer=answer,**more)]),code)
        _, card = asked_about("Comet-Go"); assert card["question"] == "Is this the “Comet-Go” from your article “Charging at the dome”?" and [a["id"] for a in card["articles"]] == [paper]
        assert card["category"] == "Connected device" and ["Location",None,"Dome yard"] in card["lines"], card["lines"]
        _, kettle = asked_about("Tea kettle"); assert kettle["articles"] == [] and "gave it this name in UniFi" in kettle["says"], kettle
        reply("Comet-Go","accept",422,articles=[str(uuid4())])
        done = reply("Comet-Go","accept",articles=[paper],name="Dome charger"); comet, = done["made"]
        assert links() == [known,comet] and state()["item"][comet]["place"] == yard and "1 article linked" in done["said"]
        call("POST","/tasks/undo",dict(answers=done["answers"])); assert links() == [known] and state()["item"][comet]["life"]["state"] == "retired"
        comet, = reply("Comet-Go","accept",articles=[paper])["made"]; assert links() == [known,comet]
        call("POST","/owned/suggested",dict(items=[comet])); assert [d["name"] for d in call("GET",f"/owned/item/{comet}")["devices"]] == ["Comet-Go"]
        reply("Tea kettle","no"); result = scan(); assert asked_about("Tea kettle") == asked_about("Comet-Go") == (None,None)
        assert result["plan"][by_name(result)["Tea kettle"]["ref"]][0] == "skipped" and by_name(result)["Comet-Go"]["unchanged"]
        # It is switched off, or its article is gone. An accepted device stays, and is not missing.
        gone, air[:] = air[:], []; result = scan(); assert result["outcome"] == "complete" and "Comet-Go" not in [m["name"] for m in result["missing"]]; air[:] = gone
        assert loose(scan()) == ["Comet-Go","Tea kettle"]
        # Somebody made the CI by hand already, under a longer name and at the same location. So the question is which one it is, and never a second CI.
        far = save("place",name="Far yard",category="site"); air.append(("00:00:5e:00:53:06","Tide Pump",""))
        assert loose(scan()) == ["Comet-Go","Tea kettle"]
        away = save("item",name="Tide Pump beach",category="Connected device",reason="Pumps",place=far,fields={}); assert loose(scan()) == ["Comet-Go","Tea kettle"], "it stands somewhere else"
        pump = save("item",name="Tide Pump dome",category="Connected device",reason="Pumps",place=yard,fields={})
        result = scan(); row = by_name(result)["Tide Pump"]; offer = result["offers"][row["ref"]]; assert (offer["action"],offer["target"],offer["sure"]) == ("link",pump,False), offer
        _, card = asked_about("Tide Pump"); assert card["target"] == pump, card
        # Online or not is read for a device that a person linked, and for nobody else.
        from core import live
        def see(ref):
            live._lists.clear(); getattr(live,"_kept",{}).clear(); return call("GET",f"/inventory/live/{ref}/unifi?connection=dome")["item"]
        assert see(pump) is None
        assert card["what"] == "same" and card["question"] == "Is “Tide Pump” your “Tide Pump dome”?", card["question"]
        reply("Tide Pump","accept"); assert by_name(scan())["Tide Pump"]["linked"] == pump
        now = see(pump); assert (now["state"],now["says"],now["since"]) == ("working","On the Wi-Fi","2030-05-10T08:00:00Z"), now
        air.pop(); now = see(pump); assert (now["state"],now["says"]) == ("unknown","Not on the Wi-Fi right now"), now
        with connect() as db:
            kept = json.dumps([list(db.execute(f"SELECT to_jsonb(x) AS b FROM {t} x WHERE tenant=%s",(tenant,)).fetchall()) for t in ("inventory_revision","discovery_finding","discovery_run","ci_fact","task_answer")],default=str)
        assert not [w for w in ("visitors-tablet","phone-of-a-guest","00:00:5e:00:53:02","00:00:5e:00:53:03","02:00:5e:00:53:04") if w in kept] and "Comet-Go" in kept
        air.clear()

        # 230 devices come in two pages. If the second fails, nothing counts as missing.
        more = [device(f"Star {n}",f"02:00:00:00:01:{n:02x}","Switch 5",["switching"]) for n in range(226)]
        devices += more; assert sum(r["source"] != "unifi_clients" for r in scan()["rows"]) == 232
        devices.remove(south); down.add(1); assert "Cannot read" in scan(502)["detail"]
        history = call("GET","/inventory/runs?provider=unifi&connection=dome")["runs"][0]; assert history["outcome"] == "failed" and not history["missing"]
        down.clear(); devices.append(south); del devices[-227:-1]

        # Two devices with one address are an error, not one device.
        devices.append(dict(gate,id=str(uuid4()))); scan(502); devices.pop()
        revision = store()["revision"]
        call("POST","/apps/unifi/connection",dict(cluster="dome",action="pause",revision=revision)); scan(422)
        call("POST","/apps/unifi/connection",dict(cluster="dome",action="resume",revision=store()["revision"])); scan()
        assert "dome: 6 resources" in call("POST","/apps/unifi/test",dict(revision=store()["revision"]))["message"]
        call("POST","/apps/unifi/connection",dict(cluster="dome",action="disconnect",revision=store()["revision"])); assert not unifi.ready() and state()["item"][known]

    # A console with its own certificate, over real TLS. The key leaves only after a person confirmed the fingerprint.
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    def own_certificate(path):
        key, name = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,"console.invalid")])
        now = datetime.datetime.now(datetime.timezone.utc)
        made = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now-datetime.timedelta(1)).not_valid_after(now+datetime.timedelta(9)).sign(key,hashes.SHA256()))
        with open(path,"wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())+made.public_bytes(serialization.Encoding.PEM))
        return made.fingerprint(hashes.SHA256()).hex().upper()

    keys = []

    class Console(BaseHTTPRequestHandler):
        def do_GET(self):
            keys.append(self.headers["X-API-KEY"])
            path, _, query = self.path.partition("?")
            body = older(path).content if "/api/" in path else json.dumps(answer(path,dict(parse_qsl(query)))).encode()
            self.send_response(200); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)

        def log_message(self, *_):
            pass

    def serve(port=0):
        print_ = own_certificate(private+"/own.pem")
        server = ThreadingHTTPServer(("127.0.0.1",port),Console)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); context.load_cert_chain(private+"/own.pem")
        server.socket = context.wrap_socket(server.socket,server_side=True,do_handshake_on_connect=False)
        server.handle_error = lambda *_: None
        threading.Thread(target=server.serve_forever,daemon=True).start()
        return server, print_

    server, shown = serve(); port = server.server_address[1]; where = dict(endpoint=f"https://127.0.0.1:{port}")
    assert add(409,**where)["detail"].endswith("SHA-256 fingerprint: "+shown) and not keys and not unifi.ready()
    add(409,fingerprint="0"*64,**where); assert not keys
    add(fingerprint=shown,**where); assert set(keys) == {secret}
    assert scan()["outcome"] == "complete"
    # A new key for the same address keeps the confirmed certificate.
    add(replace=True,**where)
    # Someone else answers at this address: refused before the key is sent.
    server.shutdown(); server.server_close(); keys.clear()
    server, _ = serve(port); scan(502); assert not keys
    server.shutdown()
print("PASS UniFi devices, networks, what is plugged in where, and a console that proves who it is")
