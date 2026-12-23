"""An invented observatory: one tool knows the MAC address, the next one the IP address and the port, the third the names."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"),("Kim","guest"))} | {"far":dict(tenant="far-"+tenant,token=login,role="reader")}))
import dots
import live
from api import app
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
page = save("item",name="Star page",category="Service",fields=dict(address="192.0.2.2"))
save("relation",subject=camera,target=rack,name="runs on")

told = dict(
    proxmox=([row("pve_qemu","5","gallery",mac=mac(3)),row("pve_qemu","6","Camera computer",mac="02:00:00:00:00:66")],{}),
    unifi=([row("unifi_devices",mac(20),"Dome switch",mac=mac(20)),row("unifi_clients",mac(1),"rack",mac=mac(1),address="192.0.2.1"),row("unifi_clients",mac(2),"anything",mac=mac(2),address="192.0.2.2"),
            row("unifi_clients",mac(3),"else",mac=mac(3),address="192.0.2.3"),row("unifi_clients",mac(8),"new weather machine",mac=mac(8),address="192.0.2.7")],
           {f"unifi_clients:{mac(n)}":dict(switch="Dome switch",port=4,network="Dome network") for n in (1,2,3,8)}),
    node64=([row("routes","1","sky",domains="sky.example.org, stars.example.org",backend="192.0.2.2",port=80),row("routes","2","g",domains="xn--gallry-dua.example.org",backend="gallery.lan",port=80),
             row("records","1","gallery.lan",type="A",value="192.0.2.3"),row("routes","3","twin",domains="twin.example.org",backend="192.0.2.9"),
             row("routes","4","none",domains="unknown.example.org",backend="192.0.2.99"),row("routes","5","self",domains="self.example.org",backend="127.0.0.1")],{}))
asked = []


def lists(provider, connection):
    asked.append(provider)
    if isinstance(told[provider],Exception):
        raise told[provider]
    return told[provider]


import inventory
plain = inventory.snapshot


def linked(db, who):
    """As if a person had confirmed the record of the gallery machine before it carried a MAC address."""
    state = plain(db,who)
    if who == tenant:
        state["source"]["pve_qemu:5"] = dict(row("pve_qemu","5","gallery"),feed="Proxmox"); state["link"]["pve_qemu:5"] = dict(target=gallery,reason="Checked")
    return state


on = {"proxmox","unifi","node64"}
with patch.object(dots,"lists",lists), patch.object(inventory,"snapshot",linked), patch.object(live,"current",lambda db,t,p:dict(enabled=t == tenant and p in on)), \
     patch.object(live,"connections",lambda p:{"":{}} if p == "node64" else {"dome":{}}):
    before = call("GET","/inventory")["revision"]

    def facts(ref, by="visitor"):
        d = call("GET","/inventory/dots/"+ref,by=by)
        return {f["what"]:(f["value"],f["how"]) for f in d["facts"]}, d["unread"]

    # From a MAC address to an address, a port and two names.
    f, unread = facts(camera)
    assert not unread and f["IP address"] == ("192.0.2.2","same MAC address") and f["Switch port"][0] == "Dome switch, port 4 (the cable of Rack host)"
    assert f["Domain names"][0] == "sky.example.org, stars.example.org" and f["MAC address"] == (mac(2),"recorded"), "a record with the same name and another card is not used"
    # From nothing but a confirmed record, through all three tools, and through a name record.
    f, _ = facts(gallery)
    assert f["MAC address"] == (mac(3),"confirmed record") and f["IP address"][0] == "192.0.2.3" and "Domain name" in f and f["Domain name"][0].endswith("example.org")
    assert "the cable of its host" in f["Switch port"][0] and sorted(asked) == ["node64","proxmox","unifi"], "each tool is asked once for everybody"
    # Two machines claim one address, so it leads nowhere. The same address on another card is another machine.
    assert "Domain name" not in facts(twin_a)[0] and "Switch port" not in facts(moved)[0]
    # A service has no cable. Rights are those of the inventory.
    assert call("GET","/inventory/dots/"+page)["facts"] == []
    call("GET","/inventory/dots/"+camera,code=404,by="far"); call("GET","/inventory/dots/"+camera,code=403,by="Kim"); call("GET","/inventory/dots/none",code=404)

    # What one tool adds helps the others to recognize the machine.
    wanted = {}
    with patch.object(unifi,"live",lambda s,w:wanted.update(w) or {}), patch.object(unifi,"config",lambda c:{}):
        live._kept.clear(); call("GET",f"/inventory/live/{camera}/unifi?connection=dome")
    assert ["IP address","192.0.2.2"] in wanted[camera]["signs"], "the inventory knows only its MAC address"

    # A tool that fails breaks the chain there and is named. Nothing of its message is shown.
    dots._told.clear(); told["unifi"] = ValueError("secret address")
    f, unread = facts(camera); assert unread == ["UniFi · dome"] and "IP address" not in f and "MAC address" in f and "secret" not in json.dumps(call("GET","/inventory/dots/"+camera))
    assert call("GET","/inventory")["revision"] == before, "connecting the dots stored something"

# A confirmed record of a connected machine does not hide the machine itself.
records = [["unifi_clients",mac(3)],["routes","1"]]
assert live.pick(dict(records=records,signs=[]),{("unifi_clients",mac(3)):"here"},[],("unifi_clients",)) == ("here","")
assert live.pick(dict(records=[["routes","1"]],signs=[["IP address","192.0.2.3"]]),{},[({("IP address","192.0.2.3")},"host")],("hosts",)) == ("host","IP address")
print("PASS from MAC address to IP address, port and domain names, each with its source, nothing stored")
