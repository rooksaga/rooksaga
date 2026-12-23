"""An invented observatory: one maker has many spellings, and the tools give clues about the device behind a CI."""
import json
import os
from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import attributes
import dots
import integrations
from api import app, connect
from apps import proxmox, unifi

# One name for each maker. An unknown one stays as it is, without the form of the company.
for said,name in {"Ubiquiti Inc":"Ubiquiti","UBNT":"Ubiquiti","ubiquiti networks, inc.":"Ubiquiti","Hewlett-Packard Company":"HP","Hewlett Packard Enterprise":"HPE","ASUSTeK COMPUTER INC.":"ASUS",
                  "Super Micro Computer, Inc.":"Supermicro","Signify B.V.":"Signify","Acme Optics GmbH":"Acme Optics","Acme  Optics":"Acme Optics","Møller & Søn A/S":"Møller & Søn","Group":"Group",
                  "To be filled by O.E.M.":"","IEEE Registration Authority":"","":""}.items():
    assert attributes.maker(said) == name, (said,attributes.maker(said))
assert attributes.agreed("model","Dell Inc.") == "Dell Inc." and attributes.agreed("maker",7) == 7
names = [attributes.spelled(n,True) for n,row in attributes.MAKERS["makers"].items() for n in (n,*row.get("also",[]))]
assert len(set(names)) == len(names), [n for n in names if names.count(n) > 1]

# The page of a maker belongs to the maker, is encrypted, and has no place for a number.
from urllib.parse import urlsplit
pages = {n:row["look_up"] for n,row in attributes.MAKERS["makers"].items() if "look_up" in row}; assert len(pages) >= 9
for name,page in pages.items():
    at = urlsplit(page); own = {attributes.spelled(n,True) for n in (name,*attributes.MAKERS["makers"][name].get("also",[]))}
    assert at.scheme == "https" and at.hostname.split(".")[-2] in own and not at.query and not at.fragment and not at.username and not at.port, page

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


# Two spellings of one maker are no contradiction. What was entered is not lost.
host = save("item",name="Dome host",category="Host",fields=dict(mac="02:00:00:00:00:01",maker="Hewlett-Packard Company"))
seen = call("GET","/inventory")["item"][host]["resolved"]["maker"]; assert seen["value"] == "HP" and not seen["conflict"] and seen["facts"][0]["said"] == "Hewlett-Packard Company"
box = save("item",name="Small box",category="Host",fields=dict(mac="02:00:00:00:00:02"))


class Tool:
    manifest = dict(name="Cable plan",dots=dict(things="is"),discovery={})

    def discover(self, settings):
        def row(n, **fields):
            return dict(ref="t:"+str(n),provider="T",instance="",source="things",external=str(n),name="x",fields=dict(mac=f"02:00:00:00:00:0{n}",**fields))
        return [row(1,maker="HP Inc.",processor="Fast 9"),row(2,processor="Quick 5-1200H",card_maker="Ubiquiti Inc",serial="S-77")], {}


with patch.object(integrations,"REGISTRY",dict(plan=Tool())), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)):
    assert dots.refresh(connect,tenant)
    facts = {f["attribute"]:f for f in call("GET","/inventory/dots/"+box)["facts"]}
    assert facts["card_maker"]["value"] == "Ubiquiti" and facts["card_maker"]["said"] == "Ubiquiti Inc" and facts["processor"]["value"] == "Quick 5-1200H"
    assert [f["value"] for f in call("GET","/inventory/dots/"+host)["facts"] if f["attribute"] == "maker"] == ["HP"], "the same maker once"

    # An asset gets the agreed name, and clues as long as its model is not known.
    made = call("POST","/owned/assets",dict(name="Small computer",kind="Computer",maker="micro computer (hk) tech limited")); assert call("GET","/owned")["assets"][0]["maker"] == "Minisforum"
    call("POST","/owned/assets/"+made["record"]+"/use",dict(use=0,item=box,since=call("GET","/owned")["today"]))
    own = call("GET","/owned")["assets"][0]; assert [(c["attribute"],c["value"],c["source"]) for c in own["clues"]] == [("processor","Quick 5-1200H","Cable plan"),("card_maker","Ubiquiti","Cable plan"),("serial","s-77","Cable plan")] or \
        {c["attribute"] for c in own["clues"]} == {"processor","card_maker","serial"}, own["clues"]
    assert "serial" not in {c["attribute"] for c in call("GET","/owned",by="visitor")["assets"][0]["clues"]} and "Minisforum" in call("GET","/owned")["makers"]
    own = {k:own[k] for k in ("name","kind","maker","record","revision")}; call("POST","/owned/assets",dict(own,model="Box 01",state="in use"))
    assert call("GET","/owned")["assets"][0]["clues"] == []
    # The page of the maker stands there only with a serial number, a maker that has one, and for administrators.
    def page(by="guide", **more):
        name = "Disk "+uuid4().hex[:6]; call("POST","/owned/assets",dict(name=name,kind="Computer",**more)); return next(a for a in call("GET","/owned",by=by)["assets"] if a["name"] == name).get("look_up")
    assert page(maker="Dell Inc.",serial="AB 12/9") == "https://www.dell.com/support/contractservices/en-us/" and page(maker="Dell Inc.",serial="AB 77",by="visitor") is None
    assert page(maker="Dell") is None and page(maker="Minisforum",serial="X1") is None and page(maker="Unknown Works",serial="X2") is None
    # Suggested assets come with the maker, never with a guess from the network card.
    s = {a["name"]:a for a in call("GET","/owned/suggested")["assets"]}; assert s["Dome host"]["maker"] == "HP" and "Small computer" not in s

# UniFi says who made a network card, and the model of its own products only.
site = dict(internalReference="default")
rows = [dict(mac="02-00-00-00-00-05",is_wired=True,oui="Signify B.V."),dict(mac="02:00:00:00:00:06",is_wired=True,oui="Ubiquiti Inc",product_line="cameras",product_model="Camera Dome"),
        dict(mac="02:00:00:00:00:07",is_wired=False,oui="Phone Maker"),dict(mac="02:00:00:00:00:08",is_wired=True,product_model="A guess")]
told = unifi.made(lambda path,older:dict(data=rows),site)
assert told == {"02:00:00:00:00:05":dict(card_maker="Signify B.V.",model=""),"02:00:00:00:00:06":dict(card_maker="Ubiquiti Inc",model="Camera Dome"),"02:00:00:00:00:08":dict(card_maker="",model="")}, "nobody on WiFi"
assert unifi.made(lambda path,older:dict(data=[dict(is_wired=True)]),site) == {}

# Proxmox knows the processor of a node. A refusal changes nothing.
for status,answer,expected in ((200,dict(data=dict(cpuinfo=dict(model="12th Gen Quick(R) Core(TM) 5-1200H CPU"))),"12th Gen Quick Core 5-1200H"),(403,{},None),(200,dict(data={}),None)):
    @contextmanager
    def opened(settings, seconds):
        yield httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status,json=answer) if r.url.path == "/api2/json/nodes/dome/status" else httpx.Response(500)))
    with patch.object(proxmox,"opened",opened), patch.object(proxmox,"resources",lambda s:[]), patch.object(proxmox,"networks",lambda s,d:{}), \
         patch.object(proxmox,"normalize",lambda d,c,w:([dict(source="pve_nodes",name="dome",fields={}),dict(source="pve_qemu",name="x",external="7",fields={})],{})):
        assert proxmox.dots(dict(endpoint="https://dome.invalid",cluster="north"))[0]["fields"].get("processor") == expected
print("PASS one name for each maker, and clues about the device behind a CI")
