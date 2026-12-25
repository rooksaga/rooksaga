"""Parts of a host that machines take for themselves. An invented observatory has two clusters, and both call their host dome."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="reader")}))
import dots
import integrations
import live
from api import app, connect
from apps import proxmox

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


# What the lines of the settings mean. The function behind the dot is the same card, a slice of a card is not the card.
for line, wanted in ((dict(hostpci0="0000:03:00,pcie=1",hostpci1="0000:04:00.0,pcie=1"),"north/dome · PCI 03:00, north/dome · PCI 04:00"),(dict(hostpci0="host=0001:03:00.1"),"north/dome · PCI 0001:03:00"),
                     (dict(hostpci0="03:00.0;03:00.1"),"north/dome · PCI 03:00"),(dict(hostpci0="mapping=card,pcie=1"),"north/dome · PCI mapping card"),(dict(hostpci0="0000:05:00,mdev=slice-1"),""),
                     (dict(usb0="host=3-2,usb3=1"),"north/dome · USB port 3-2"),(dict(usb1="host=3-2.1"),"north/dome · USB port 3-2.1"),(dict(usb0="host=0x13fe:4223"),"north/dome · USB device 13fe:4223"),
                     (dict(usb0="spice"),""),(dict(usb0="host=../secret",hostpci0="host=<b>",serial0="socket",description="hostpci0: secret",cipassword="secret",net0="x"),""),(dict(usb0=5),"")):
    assert proxmox.taken(line,"north/dome") == wanted, (line,proxmox.taken(line,"north/dome"))

machines = {n:save("item",name=n,category="Virtual machine",fields=dict(mac=f"02:00:00:00:00:{i:02x}")) for i,n in enumerate(("Film machine","Game machine","Test machine","Old machine","Weather station","South machine"),1)}
film, game, test, old, weather, south = machines.values()
slots = {k:"north/dome · PCI 03:00, north/dome · PCI 04:00" for k in (film,game,test,old)} | {weather:"north/dome · USB port 3-2",south:"south/dome · PCI 03:00"}
macs = {k:f"02:00:00:00:00:{i:02x}" for i,k in enumerate(machines.values(),1)}


class Tool:
    manifest = dict(name="Machine room",dots=dict(machines="is"),discovery={})

    def discover(self, settings):
        return [dict(ref="m:"+k,provider="Tool",instance="x",source="machines",external=k,name="n",fields=dict(mac=macs[k])|({"uses_device":slots[k]} if slots.get(k) else {})) for k in macs], {}


with patch.object(integrations,"REGISTRY",dict(room=Tool())), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)):
    def again():
        assert dots.refresh(connect,tenant)

    def page(by="guide"):
        return call("GET","/inventory/parts",by=by)

    def ask(place):
        return next((p for p in page()["parts"] if any(place in x for x in p["places"])),None)

    def named(p, code=200, by="guide", **more):
        return call("POST","/inventory/parts",dict(dict(places=p["places"],users=[u["item"] for u in p["users"]],purpose="Shows pictures"),**more),code,by)

    def relations():
        return {(r["subject"],r["target"]) for r in call("GET","/inventory")["relation"].values() if r["active"] and r["name"] == "depends-on"}

    items = lambda:call("GET","/inventory")["item"]
    before = call("GET","/inventory")["revision"]; assert page()["parts"] == []; again()
    # Four machines and two slots are one question. The other cluster has the same host name and the same slot, and is a question of its own.
    assert [(len(p["users"]),p["host"],p["spots"]) for p in page()["parts"]] == [(4,"north/dome",["PCI 03:00","PCI 04:00"]),(1,"north/dome",["USB port 3-2"]),(1,"south/dome",["PCI 03:00"])]
    assert call("GET","/inventory")["revision"] == before and len(items()) == 6 and not relations(), "reading names and connects nothing"
    assert page("visitor")["manager"] is False and page("far")["parts"] == []
    card = ask("north/dome · PCI 03:00")
    named(card,403,"visitor",name="Picture card"); named(card,403,"far",name="Picture card"); named(card,409,name="game  MACHINE"); named(card,422,name=" "); named(card,422,name="Card",purpose=" "); named(card,422,item=film)
    named(card,409,name="Card",users=[film]); named(card,409,name="Card",places=card["places"]+["south/dome · PCI 03:00"]); named(card,409,name="Card",places=["nowhere · PCI 01:00"])
    assert len(items()) == 6 and not relations(), "a refused answer leaves nothing behind"
    made = named(card,name="Picture card"); unit = made["item"]
    assert made["connected"] == 4 and relations() == {(k,unit) for k in (film,game,test,old)} and len(items()) == 7
    assert items()[unit]["category"] == "Hardware component" and items()[unit]["fields"]["device_at"] == "north/dome · PCI 03:00, north/dome · PCI 04:00"
    assert ask("north/dome · PCI") is None and ask("south/dome")["users"][0]["item"] == south; named(card,409,name="Second card")
    assert {a["item"] if "item" in a else a["name"] for a in call("GET","/inventory/impact/"+unit)["affected"]} & {film,"Film machine"}

    # The stick moves to another port: the same component is offered first, and only its place changes.
    stick = named(ask("USB port 3-2"),name="Radio stick")["item"]; slots[weather] = "north/dome · USB port 3-5"; again()
    p = ask("USB port 3-5"); assert p["known"][0] == dict(item=stick,name="Radio stick",needed=True) and not p["known"][1]["needed"]
    n, links = len(items()), relations(); named(p,item=stick,name="",purpose="")
    assert len(items()) == n and relations() == links and items()[stick]["fields"]["device_at"] == "north/dome · USB port 3-5" and items()[stick]["reason"] == "Shows pictures" and ask("3-5") is None

    # A machine that takes the same slots later is an ordinary connection to accept, once and not per slot.
    slots[south] = slots[film]; again()
    late, = call("GET","/inventory/connections")["connections"]; assert (late["subject"],late["target"],late["name"],late["instead_of"]) == (south,unit,"depends-on",[])
    call("POST","/inventory/connections",dict(pairs=[dict(subject=south,target=unit,name="depends-on")],accept=True)); assert (south,unit) in relations() and not call("GET","/inventory/connections")["connections"]

    # Only one of two slots belongs to it. The other one stays a question.
    slots[weather] = "north/dome · USB port 3-5, north/dome · PCI 07:00, north/dome · PCI 08:00"; again(); p = ask("07:00"); assert len(p["places"]) == 2
    named(dict(p,places=p["places"][:1]),name="Clock card"); assert ask("07:00") is None and ask("08:00")["spots"] == ["PCI 08:00"]
    # "This is no component" is remembered and can be taken back.
    leave = lambda out,code=200,by="guide",place="north/dome · PCI 08:00":call("POST","/inventory/parts/leave",dict(places=[place],left_out=out),code,by)
    leave(True,403,"visitor"); leave(False,409); leave(True); leave(True,409); again(); assert ask("08:00") is None and page()["left_out"] == ["north/dome · PCI 08:00"]
    leave(False); assert ask("08:00") and page()["left_out"] == []
    # The tool was refused the settings of a machine: nothing that a person saved changes.
    links = relations(); slots.pop(film); again(); assert relations() == links and items()[unit]["fields"]["device_at"].count("PCI") == 2

    # What sits in a slot is a part of that host. The tool names the host by its cluster and its node, and both have to fit.
    within = lambda:sorted((r["subject"],r["target"],r["active"]) for r in call("GET","/inventory")["relation"].values() if r["name"] == "part-of")
    waits = lambda:[(c["subject"],c["target"],c["instead_of"]) for c in call("GET","/inventory/connections")["connections"] if c["name"] == "part-of"]
    settle = lambda s,t,accept=True:call("POST","/inventory/connections",dict(pairs=[dict(subject=s,target=t,name="part-of")],accept=accept))
    assert not within() and not waits(), "nobody knows the hosts yet"
    host = lambda name,cluster,node:save("item",name=name,category="Host",fields=dict(pve_cluster=cluster,node_name=node))
    north, south_host = host("North dome","north","dome"), host("South dome","south","dome")
    clock_card = next(k for k,i in items().items() if i["name"] == "Clock card")
    assert sorted(waits()) == sorted((k,north,[]) for k in (unit,stick,clock_card)), waits()
    settle(unit,north); settle(stick,north,False); assert within() == [(unit,north,True)] or (unit,north,True) in within(); assert [w[0] for w in waits()] == [clock_card], "refused is not asked again"
    # It was moved into another host: asked once, and the old one ends. In two hosts at once is a mistake, and nobody guesses.
    sits = lambda where:save("item",ref=unit,name="Picture card",category="Hardware component",fields=dict(device_at=where))
    sits("north/dome · PCI 03:00, south/dome · PCI 03:00"); assert unit not in {w[0] for w in waits()}
    sits("south/dome · PCI 03:00"); assert (unit,south_host,["North dome"]) in waits()
    settle(unit,south_host); assert (unit,north,False) in within() and (unit,south_host,True) in within() and unit not in {w[0] for w in waits()}
    # Whoever names a part from now on has said where it sits, and is not asked a second time.
    late = named(ask("08:00"),name="Late card")["item"]; assert (late,north,True) in within() and late not in {w[0] for w in waits()}

text = open("parts.py").read().casefold(); assert not [w for w in ("proxmox","unifi","node64","pve_") if w in text]

# The app asks for nothing new and keeps nothing else of the settings.
import httpx
asked = []
def answer(request):
    path = request.url.path.removeprefix("/api2/json"); asked.append(path)
    return httpx.Response(200,json=dict(data={"/cluster/resources":[dict(type="node",node="dome",status="online"),dict(type="qemu",node="dome",vmid=7,name="film",status="running"),dict(type="qemu",node="dome",vmid=8,name="plain",status="running")],
        "/nodes/dome/network":[],"/nodes/dome/version":dict(version="9.1"),"/nodes/dome/status":dict(cpuinfo=dict(model="Acme 1")),
        "/nodes/dome/qemu/7/config":dict(net0="virtio=02:00:00:00:00:01",usb0="host=3-2",description="a secret note",cipassword="secret")}.get(path,dict(net0="virtio=02:00:00:00:00:02"))))
with patch.object(proxmox,"opened",lambda s,t:httpx.Client(transport=httpx.MockTransport(answer))):
    found = {r["name"]:r["fields"] for r in proxmox.dots(dict(endpoint="https://dome.invalid",cluster="north"))}
    assert found["film"]["uses_device"] == "north/dome · USB port 3-2" and "uses_device" not in found["plain"] and "secret" not in json.dumps(found) and len(asked) == 6, (found,asked)
    assert "uses_device" not in json.dumps(proxmox.discover(dict(endpoint="https://dome.invalid",cluster="north"))[0])
print("PASS parts of a host become components only when a person names them")
