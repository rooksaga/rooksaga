"""An invented observatory with invented tools: one knows the MAC address, the next one the IP address and the port, the third
the names. A fourth one comes later, and nothing in the program is changed for it.
What they report is kept, so it is still there when a machine is switched off or a tool is silent."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"),("Kim","guest"))} | {"far":dict(tenant="far-"+tenant,token=login,role="reader")}))
from core import dots, appstate, live
from api import app, connect
from apps import unifi

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def row(source, external, name, **fields):
    return dict(ref=f"{source}:{external}",provider="Tool",instance="dome",source=source,external=external,name=name,fields=fields)


def mac(n):
    return f"02:00:00:00:00:{n:02x}"


rack = save("item",name="Rack host",category="Host",fields=dict(mac=mac(1),address="192.0.2.1"))
camera = save("item",name="Camera computer",category="Virtual machine",fields=dict(mac=mac(2)))
gallery = save("item",name="Gallery machine",category="Virtual machine")            # Only a name. Its record is confirmed below.
twin_a = save("item",name="Twin A",category="Host",fields=dict(address="192.0.2.9")); twin_b = save("item",name="Twin B",category="Host",fields=dict(address="192.0.2.9"))
moved = save("item",name="Old weather machine",category="Host",fields=dict(mac=mac(7),address="192.0.2.7"))
clock = save("item",name="Dome clock",category="Host",fields=dict(serial="AB-1234"))
page = save("item",name="Star page",category="Service",fields=dict(address="192.0.2.2"))
save("relation",subject=camera,target=rack,name="runs on")

class Tool:
    """An app that the program has never heard of. It has a manifest and a list, nothing else."""
    def __init__(self, name, how, *rows):
        self.manifest, self.rows, self.asked = dict(name=name,dots=how,discovery={}), rows, 0

    def discover(self, settings):
        self.asked += 1
        if isinstance(self.rows,Exception):
            raise self.rows
        return list(self.rows), {}


names = Tool("Name board",dict(routes="leads_to",records="leads_to"),
    row("routes","1","sky",domains="sky.example.org, stars.example.org",backend="192.0.2.2",port=80),row("routes","2","g",domains="xn--gallry-dua.example.org",backend="gallery.lan",port=80),
    row("records","1","gallery.lan",type="A",value="192.0.2.3"),row("routes","3","twin",domains="twin.example.org",backend="192.0.2.9"),
    row("routes","4","none",domains="unknown.example.org",backend="192.0.2.99"),row("routes","5","self",domains="self.example.org",backend="127.0.0.1"))
cabinet = Tool("Cabinet",dict(pve_qemu="is"),row("pve_qemu","5","gallery",mac=mac(3),cpu_count=2),row("pve_qemu","6","Camera computer",mac="02:00:00:00:00:66"))
cables = [row("unifi_clients",mac(n),name,mac=mac(n),address=at,plugged_into="Dome switch, port 4",network="Dome network") for n,name,at in
    ((1,"rack","192.0.2.1"),(2,"anything","192.0.2.2"),(3,"else","192.0.2.3"),(8,"new weather machine","192.0.2.7"))]
wires = Tool("Cable plan",dict(unifi_clients="is"),*cables)
# The one that comes later: other data, matched by a serial number that only the inventory and this tool know.
workshop = Tool("Workshop",dict(repairs="is"),row("repairs","77","no name",serial="AB-1234",software="Star tracker",version="4.2",location="Shelf 3"))
tools = dict(names=names,cabinet=cabinet,wires=wires)


from core import inventory
plain = inventory.snapshot


def linked(db, who):
    """As if a person had confirmed the record of the gallery machine before it carried a MAC address."""
    state = plain(db,who)
    if who == tenant:
        state["source"]["pve_qemu:5"] = dict(row("pve_qemu","5","gallery"),feed="Proxmox"); state["link"]["pve_qemu:5"] = dict(target=gallery,reason="Checked")
    return state


with patch.object(appstate,"REGISTRY",tools), patch.object(appstate,"current",lambda db,t,p:dict(enabled=t == tenant)), patch.object(inventory,"snapshot",linked):
    before = call("GET","/inventory")["revision"]

    def rows():
        with connect() as db:
            return [db.execute(f"SELECT count(*) AS n FROM {x} WHERE tenant=%s",(tenant,)).fetchone()["n"] for x in ("fact_reading","ci_fact")]

    def again():
        assert dots.refresh(connect,tenant)

    def seen(ref, attribute):
        return {f["value"]:f["state"] for f in call("GET","/inventory/dots/"+ref,by="visitor")["facts"] if f["attribute"] == attribute}

    def facts(ref, by="visitor"):
        d = call("GET","/inventory/dots/"+ref,by=by)
        found = {}
        for f in d["facts"]:
            found.setdefault(f["attribute"],[]).append(f["value"]+(f" ({f['note']})" if f["note"] else "") if isinstance(f["value"],str) else f["value"])
        return found, d["unread"]

    # From a MAC address to an address, a port and two names. Nobody named these tools anywhere in the program.
    f, unread = facts(camera)
    assert not unread and f["address"] == ["192.0.2.2"] and f["plugged_into"] == ["Dome switch, port 4 (the cable of Rack host)"] and f["domains"] == ["sky.example.org","stars.example.org"]
    assert f["mac"] == [mac(2)] and list(f)[0] == "address" and list(f)[1] == "domains", "a record with the same name and another card is not used, and the model gives the order"
    # From nothing but a confirmed record, through all three tools, and through a name record.
    f, _ = facts(gallery)
    assert f["mac"] == [mac(3)] and f["address"] == ["192.0.2.3"] and len(f["domains"]) == 1 and "xn--" not in f["domains"][0] and f["cpu_count"] == [2]
    assert f["plugged_into"] == ["Dome switch, port 4 (the cable of its host)"] and [x.asked for x in tools.values()] == [1,1,1], "each tool is asked once for everybody"
    n = rows(); assert n[0] == 1 and n[1] > 8; again(); assert rows() == [2,n[1]], "nothing changed, so nothing is written again"
    # Two machines claim one address, so it leads nowhere. The same address on another card is another machine.
    assert "domains" not in facts(twin_a)[0] and "plugged_into" not in facts(moved)[0]

    # A new integration is connected. Nothing is changed for it, and what it knows appears.
    assert "software" not in facts(clock)[0]; tools["workshop"] = workshop; again()
    f, _ = facts(clock); assert f["software"] == ["Star tracker"] and f["version"] == ["4.2"] and f["location"] == ["Shelf 3"] and f["serial"] == ["AB-1234"]
    d = call("GET","/inventory/dots/"+clock)["facts"]; assert [x for x in d if x["attribute"] == "software"][0]["source"] == "Workshop" and all(not x["glance"] and x["last_seen"] for x in d if x["attribute"] in ("software","version"))
    del tools["workshop"]; again(); assert "software" not in facts(clock)[0]
    # A service has no cable. Rights are those of the inventory.
    assert call("GET","/inventory/dots/"+page)["facts"] == []
    call("GET","/inventory/dots/"+camera,code=404,by="far"); call("GET","/inventory/dots/"+camera,code=403,by="Kim"); call("GET","/inventory/dots/none",code=404)

    # What one tool adds helps the others to recognize the machine.
    wanted = {}
    with patch.object(unifi,"live",lambda s,w:wanted.update(w) or {}), patch.object(unifi,"config",lambda c:{}), \
         patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p == "unifi")), patch.object(live,"connections",lambda p:{"dome":{}}):
        live._kept.clear(); call("GET",f"/inventory/live/{camera}/unifi?connection=dome")
    assert ["IP address","192.0.2.2"] in wanted[camera]["signs"], "the inventory knows only its MAC address"

    # Everything is in the database: it is found by an address, stands in the list, and an agent gets it. No tool is asked for that.
    asked = [x.asked for x in tools.values()]
    assert [r["name"] for r in call("GET","/find?text=sky.example.org")["items"]["rows"]] == ["Camera computer"] and ["address","192.0.2.2"] in call("GET","/inventory")["reported"][camera]
    import agent_read
    with connect() as db:
        told = {f["name"]:f for f in agent_read.item(db,tenant,camera)["tools_report"]}
    assert told["plugged_into"]["note"] == "the cable of Rack host" and told["domains"]["source"] == "Name board" and "mac" not in told and [x.asked for x in tools.values()] == asked
    # What the inventory has already is not listed a second time.
    cabinet.rows = (dict(cabinet.rows[0],fields=dict(cabinet.rows[0]["fields"],cpu_count=2)),*cabinet.rows[1:]); save("item",ref=gallery,name="Gallery machine",category="Virtual machine",fields=dict(cpu_count=2))
    assert [f["recorded"] for f in call("GET","/inventory/dots/"+gallery)["facts"] if f["attribute"] == "cpu_count"] == [True]; before = call("GET","/inventory")["revision"]
    # No reading of how a machine is right now is kept.
    with connect() as db:
        assert not {r["attribute"] for r in db.execute("SELECT DISTINCT attribute FROM ci_fact WHERE tenant=%s",(tenant,)).fetchall()} & {k for k,v in dots.LIST.items() if v["kind"] == "state"}

    # The gallery machine is switched off. Its address, port and name stay, and it says that they are not seen now.
    everything = wires.rows; wires.rows = [r for r in everything if r["external"] != mac(3)]; again()
    assert seen(gallery,"address") == {"192.0.2.3":"unseen"} and list(seen(gallery,"plugged_into").values()) == ["unseen"] and list(seen(gallery,"domains").values()) == ["seen"]
    with connect() as db:
        assert gallery not in {k for k,v in dots.more(dots.stored(db,tenant)).items() if ("IP address","192.0.2.3") in v}, "an old address recognizes nothing"
    # It comes back with another address, and the old one is gone.
    wires.rows = [r if r["external"] != mac(3) else dict(r,fields=dict(r["fields"],address="192.0.2.33")) for r in everything]; again(); assert seen(gallery,"address") == {"192.0.2.33":"seen"}
    # Its old address goes to another machine, together with the name that leads there.
    wires.rows = [r for r in everything if r["external"] != mac(3)]; again(); assert seen(gallery,"address") == {"192.0.2.33":"unseen"}
    wires.rows = [r if r["external"] != mac(2) else dict(r,fields=dict(r["fields"],address="192.0.2.33")) for r in wires.rows]; again()
    assert seen(gallery,"address") == {} and seen(camera,"address") == {"192.0.2.33":"seen"} and seen(camera,"domains") == {}, "a name that no longer leads here is gone"
    wires.rows = everything; again(); assert seen(camera,"address") == {"192.0.2.2":"seen"} and len(seen(camera,"domains")) == 2

    # A tool that does not answer changes nothing and is named. Nothing of its message is shown.
    n = rows()[1]; wires.rows = ValueError("secret address"); again(); f, unread = facts(camera)
    assert unread == ["Cable plan"] and f["address"] == ["192.0.2.2"] and len(f["domains"]) == 2 and rows()[1] == n and "secret" not in json.dumps(call("GET","/inventory/dots/"+camera))
    # A tool that is disconnected takes its facts with it.
    del tools["wires"]; again(); assert seen(camera,"address") == {} and seen(camera,"plugged_into") == {}; tools["wires"] = wires; wires.rows = everything; again(); assert seen(camera,"address") == {"192.0.2.2":"seen"}

    # Read again by itself only when somebody looks and the last reading is old. Nobody waits for it.
    with connect() as db:
        feeds = dots.feeds(db,tenant); assert dots.due(db,tenant,feeds) is False
        with patch.object(dots,"HOUR",dots.timedelta(0)):
            assert dots.due(db,tenant,feeds) is True
    started = []
    with patch.object(dots,"HOUR",dots.timedelta(0)), patch.object(dots,"later",lambda c,t:started.append(t)):
        assert call("GET","/inventory/dots/"+camera)["reading"] is True and started == [tenant]
    assert call("GET","/inventory/dots/"+camera)["reading"] is False
    # Something is saved while a reading runs that began before. One more reading follows, and only one, however many ask.
    import threading, time
    inside, go, n, real = threading.Event(), threading.Event(), rows()[0], dots.read

    def slow(feed):
        inside.set(); assert go.wait(20)
        return real(feed)
    with patch.object(dots,"read",slow):
        dots.later(connect,tenant); assert inside.wait(20)
        for _ in range(5):
            dots.later(connect,tenant)
        go.set()
        for _ in range(200):
            if rows()[0] >= n+2 and not dots._queued:
                break
            time.sleep(.05)
        assert dots.refresh(connect,tenant) and rows()[0] == n+3, "a change that was saved during a reading was lost"
    with connect() as db:
        assert not dots.stored(db,"far-"+tenant), "each organization has its own"
    assert call("GET","/inventory")["revision"] == before, "the inventory itself was changed"

# A confirmed record of a connected machine does not hide the machine itself.
records = [["unifi_clients",mac(3)],["routes","1"]]
assert live.pick(dict(records=records,signs=[]),{("unifi_clients",mac(3)):"here"},[],("unifi_clients",)) == ("here","")
assert live.pick(dict(records=[["routes","1"]],signs=[["IP address","192.0.2.3"]]),{},[({("IP address","192.0.2.3")},"host")],("hosts",)) == ("host","IP address")
# A tool that reads another address than the recorded one is marked. The same value, a list and a second network card are not.
from core import dots as reading
one = lambda **f:dict(item={"m":dict(name="dome",category="Host",resolved={k:dict(value=v,priority="Manual",provisional=False,facts=[dict(feed="Manual",value=v)]) for k,v in f.items()})},relation={},**{"class":{"Host":dict(name="Host",parent="")}})
seen = lambda name,value,state="seen":dict(attribute=name,value=value,source="Gate",how="same MAC",state=state,last_seen=None)
marked = lambda state,*rows:{(r["attribute"],r["value"]):r["against"] for r in reading.summary(state,{"m":list(rows)},"m") if "against" in r}
noted = one(address="192.0.2.5",mac="02:00:00:00:00:05",domains="a.example.org")
assert marked(noted,seen("address","192.0.2.9")) == {("address","192.0.2.9"):"192.0.2.5"}
assert marked(noted,seen("address","192.0.2.5"),seen("address","192.0.2.9")) == {} and marked(noted,seen("address","192.0.2.9","unseen")) == {}
assert marked(noted,seen("mac","02:00:00:00:00:06"),seen("domains","b.example.org")) == {} and marked(one(),seen("address","192.0.2.9")) == {}
print("PASS from MAC address to IP address, port and domain names, each with its source, kept while a machine is off")

# Who is plugged in where. A cable that a tool sees is suggested as "depends on", with the port, for every tool and every kind of device.
plug = lambda n,name,to="",**f:row("switches",mac(n),name,mac=mac(n),**f,**(dict(cable_end=to,plugged_into="Named by the tool, port 9") if to else {}))
gate, hub, far, quiet, split, store = (save("item",name=n,category=c,fields=f) for n,c,f in (("Garden gateway","Network device",dict(mac=mac(32))),("Garden switch","Network device",dict(mac=mac(33))),
    ("Garden access point","Network device",dict(mac=mac(34))),("Quiet host","Host",{}),("Split host","Host",{}),("Garden storage","Host",dict(mac=mac(35)))))
inside = {n:save("item",name=f"Garden machine {n}",category="Virtual machine",fields=dict(mac=mac(n))) for n in (40,41,42,43)}
for n,host in ((40,quiet),(41,quiet),(42,split),(43,split)): save("relation",subject=inside[n],target=host,name="runs on")
save("relation",subject=far,target=store,name="depends on")
garden = Tool("Garden plan",dict(switches="is"),plug(32,"gate"),plug(33,"hub",mac(32)+"/10"),plug(34,"far",mac(32)+"/1"),plug(35,"store",mac(33)),
    plug(40,"a",mac(33)+"/4"),plug(41,"b",mac(33)+"/4"),plug(42,"c",mac(33)+"/5"),plug(43,"d",mac(33)+"/6"))
with patch.object(appstate,"REGISTRY",dict(garden=garden)), patch.object(appstate,"current",lambda db,t,p:dict(enabled=t == tenant)):
    again = lambda:dots.refresh(connect,tenant)
    asks = lambda:{(c["subject"],c["target"]):c for c in call("GET","/inventory/connections")["connections"] if c["name"] == "depends-on"}
    answer = lambda pair,accept:call("POST","/inventory/connections",dict(pairs=[dict(subject=pair[0],target=pair[1],name="depends-on")],accept=accept))
    again(); found = asks()
    # A machine inside a host has no cable. The host has it if all of its machines are seen at one place, and nobody guesses if they are not.
    assert set(found) == {(hub,gate),(far,gate),(store,hub),(quiet,hub)}, [(c["subject_name"],c["target_name"]) for c in found.values()]
    assert found[far,gate]["ports"] == [1] and found[quiet,hub]["ports"] == [4] and found[store,hub]["ports"] == [] and found[far,gate]["names"] == "Named by the tool, port 9" and found[far,gate]["instead_of"] == []
    told = call("GET","/inventory/dots/"+far); assert [c["target"] for c in told["connections"]] == [gate] and "cable_end" not in {f["attribute"] for f in told["facts"]} and mac(32) not in json.dumps(told["facts"]), told
    answer((far,gate),True); answer((hub,gate),True); answer((store,hub),False)
    edges = {(e["subject"],e["target"]):e for e in call("GET","/inventory")["relation"].values() if e["active"]}
    assert edges[far,gate]["ports"] == [1] and edges[far,store]["name"] == "depends-on" and (store,hub) not in edges and set(asks()) == {(quiet,hub)}
    stops = lambda k:{r["item"] for l in call("GET","/inventory/layers/"+k+"?way=affects")["layers"] for r in l["rows"] if r["effect"] == "yes"}
    assert {far,hub} <= stops(gate) and quiet not in stops(gate)
    answer((quiet,hub),True); assert {far,hub,quiet,inside[40],inside[41]} <= stops(gate), "what hangs on the switch stops with the gateway"
    # A cable that was moved is asked where it was confirmed, and never here a second time.
    garden.rows = [*garden.rows[:2],plug(34,"far",mac(33)+"/2"),*garden.rows[3:]]; again(); assert asks() == {}, asks()
    # A machine lives in the network whose range holds its address. The narrowest one counts, and the same range in two houses says nothing.
    lawn, pond, wide, twin1, twin2 = (save("item",name=n,category="Network segment",fields=dict(address_range=r)) for n,r in (("Lawn","198.51.100.0/25"),("Pond","198.51.100.128/25"),("All of the garden","198.51.100.0/24"),("House one","203.0.113.0/24"),("House two","203.0.113.0/24")))
    lamp, lost, server = (save("item",name=n,category="Host",fields=dict(address=a)) for n,a in (("Lawn lamp","198.51.100.7"),("Lost lamp","203.0.113.9"),("Name only","lamp.example.org")))
    sign = save("item",name="Garden site",category="Application instance",fields=dict(address="198.51.100.8"))
    assert set(asks()) == {(lamp,lawn)} and asks()[lamp,lawn]["why"] == "Address · 198.51.100.7", asks()
    answer((lamp,lawn),True); assert lamp in stops(lawn) and asks() == {}
    # Another address: the new network is suggested, and accepting it ends the old one. What else it needs stays.
    save("relation",subject=lamp,target=store,name="depends on"); save("item",ref=lamp,name="Lawn lamp",category="Host",fields=dict(address="198.51.100.200"))
    assert asks()[lamp,pond]["instead_of"] == ["Lawn"]; answer((lamp,pond),True)
    assert lamp in stops(pond) and lamp not in stops(lawn) and lamp in stops(store) and asks() == {}
print("PASS a machine lives in the network that holds its address, and moves with it")
print("PASS a cable is suggested as a connection with its port, for a host through its machines, and never for a machine inside")

# No tool has a name in the part that connects them, on the server and on the page.
for name in ("core/dots.py","live.js"):
    text = open(name).read().casefold(); assert not [w for w in ("proxmox","unifi","node64","ansible","pve_") if w in text], name
