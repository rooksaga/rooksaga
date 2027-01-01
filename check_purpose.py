"""An invented club asks its machines what they are for. The tools are invented and the model is scripted."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
from core import dots, appstate
import purpose
import starter
from core import textmodel
from api import app, connect
from apps import openrouter

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def mac(n):
    return f"02:00:00:00:00:{n:02x}"


def thing(n, **fields):
    return dict(ref="t:"+str(n),provider="T",instance="",source="things",external=str(n),name="x",fields=dict(mac=mac(n),**fields))


# Each word that is not named "helper" is found by the list in the model, or by nobody.
assert purpose.sign_of("jellyfin") == "jellyfin" and purpose.sign_of("club.homeassistant") == "homeassistant" and not purpose.sign_of("jellyfin_agent") and not purpose.sign_of("media")
for cap in starter.CAPABILITIES.values():
    assert cap["name"] and cap["purpose"] and len(cap["services"]) >= 2 and set(cap["services"]) <= set(starter.SET)

host, room = save("item",name="Dome host",category="Host",fields=dict(mac=mac(1))), save("item",name="room-7",category="Virtual machine",fields=dict(mac=mac(2)))
plain_, switch = save("item",name="Jellyfin corner",category="Virtual machine",fields=dict(mac=mac(3))), save("item",name="Media switch",category="Network device",fields=dict(mac=mac(4)))
many = [save("item",name=f"Lamp {n}",category="Virtual machine",fields=dict(mac=mac(10+n))) for n in range(4)]


class Automation:
    manifest = dict(name="Setup book",dots=dict(things="is"),discovery={})
    rows = [thing(1,node_name="dome"),thing(2,virtualization_node="dome",automation_roles="jellyfin, jellyfin_backup, starbook, room, everywhere"),*(thing(10+n,automation_roles="everywhere") for n in range(4))]
    def discover(self, settings):
        return [dict(r) for r in self.rows], {}


tool, ready, script, sent = Automation(), dict(enabled=True,settings=dict(model="club/moon"),revision=3), [], []


def look(ref=room, products=(), code=200, by="guide"):
    return call("POST","/purpose/"+ref,dict(products=list(products)),code,by)


def accept(d, ids=None, names=None, products=(), code=200, revision=None, ref=room):
    lines = [dict(id=l["id"],name=(names or {}).get(l["id"],"")) for l in d["lines"] if not l["done"] and (ids is None or l["id"] in ids)]
    return call("POST",f"/purpose/{ref}/accept",dict(revision=revision or d["revision"],lines=lines,products=list(products)),code)


def model(settings, prompt, limit, meter):
    sent.append(prompt); answer = script.pop(0)
    if isinstance(answer,Exception):
        raise answer
    return answer if isinstance(answer,str) else json.dumps(answer)


with patch.object(appstate,"REGISTRY",dict(setup=tool)), patch.object(appstate,"current",lambda db,t,p:dict(enabled=t == tenant)):
    dots.refresh(connect,tenant); d = look(); by = {l["id"]:l for l in d["lines"]}
    # Service, software, machine, host, each with the tool as the reason. One service alone gets no capability.
    assert [l["id"] for l in d["lines"]] == ["service:media","software:jellyfin","machine","host:"+host], d["lines"]
    assert by["software:jellyfin"]["name"] == "Jellyfin on room-7" and "Setup book reports “jellyfin”" in by["software:jellyfin"]["why"] and by["host:"+host]["waits"] and by["machine"]["done"]
    # A helper and what runs everywhere are no software of this machine. The switch is no reason, and neither is a name.
    assert [u["word"] for u in d["unknown"]] == ["room","starbook"] and [u["private"] for u in d["unknown"]] == [True,False] and "Media switch" not in json.dumps(d)
    assert [l["id"] for l in look(plain_)["lines"]] == ["machine"], "a machine that is only called like a product"
    look(switch,code=404); look(str(uuid4()),code=404); look(code=403,by="visitor"); call("POST",f"/purpose/{room}/accept",dict(revision=1,lines=[dict(id="machine")]),403,"visitor")

    # All or nothing. A wrong line, an old state or a name that exists saves nothing.
    before = call("GET","/inventory")["revision"]
    call("POST",f"/purpose/{room}/accept",dict(revision=d["revision"],lines=[dict(id="service:media"),dict(id="service:photos")]),409); accept(d,code=409,revision=d["revision"]-1 or 1)
    accept(d,names={"service:media":"Dome host"},code=422); assert call("GET","/inventory")["revision"] == before
    r = accept(d,names={"service:media":"Film evenings"}); assert r == dict(new=2,links=3)
    state = call("GET","/inventory"); name = lambda k:state["item"][k]["name"]; edges = {(name(e["subject"]),e["name"],name(e["target"])) for e in state["relation"].values() if e["active"]}
    assert edges == {("Film evenings","depends-on","Jellyfin on room-7"),("Jellyfin on room-7","runs-on","room-7"),("room-7","runs-on","Dome host")}, edges
    # What exists is shown as existing and never made twice. The page of proposed services does not ask again.
    d = look(); assert all(l["done"] for l in d["lines"]) and next(l for l in d["lines"] if l["id"] == "service:media")["name"] == "Film evenings" and "media" not in {p["service"] for p in call("GET","/starter")["proposals"]}
    assert {a["name"] for a in call("GET","/inventory/impact/"+host)["affected"]} >= {"Film evenings","Jellyfin on room-7","room-7"}

    # With a second service of the same kind there is one capability, and it holds both.
    album = save("item",name="Photos",category="Business service"); d = look(); caps = [l for l in d["lines"] if l["level"] == 0]
    assert len(caps) == 1 and "Film evenings, Photos" in caps[0]["why"] and not caps[0]["done"]; assert accept(d) == dict(new=1,links=2)
    state = call("GET","/inventory"); top = next(k for k,i in state["item"].items() if i["category"] == "Capability"); assert {name(e["subject"]) for e in state["relation"].values() if e["target"] == top} == {"Film evenings","Photos"}
    assert all(l["done"] for l in look()["lines"])

    # Unknown software: a person says what it is, without any model.
    known = [dict(word="starbook",name="StarBook",new="Observation diary",purpose="Members write down what they saw")]
    d = look(products=known); assert {l["id"] for l in d["lines"] if not l["done"]} == {"software:starbook","new:observation diary"} and not d["ai"]
    look(products=[dict(word="starbook",name="x",service="media",new="y")],code=422); look(products=[dict(word="starbook",name="x",service="nothing")],code=422); look(products=[dict(word="unreported",name="x")],code=409)
    # Without the software, the service leans on the machine itself.
    assert accept(d,["new:observation diary"],products=known) == dict(new=1,links=1)
    state = call("GET","/inventory"); diary = next(k for k,i in state["item"].items() if i["name"] == "Observation diary"); assert state["item"][diary]["reason"] == "Members write down what they saw" and [name(e["target"]) for e in state["relation"].values() if e["subject"] == diary] == ["room-7"]
    assert "No language model" in call("POST",f"/purpose/{room}/unknown",dict(words=["starbook"]),409)["detail"]

    with patch.object(textmodel,"current",lambda db,t,k:ready), patch.object(openrouter,"ready",return_value=True), patch.object(openrouter,"generate",side_effect=model):
        def ask(words, code=200):
            q = call("POST",f"/purpose/{room}/unknown",dict(words=words)); return call("POST",f"/purpose/{room}/unknown",dict(words=words,prompt=q["prompt"],seal=q["seal"],revision=q["revision"]),code)
        assert look()["ai"]; shown = call("POST",f"/purpose/{room}/unknown",dict(words=["starbook"]))["prompt"]
        # Only the ticked words leave. No name of a machine, a service of this place or an address.
        assert "- starbook" in shown and not sent and not [w for w in ("room","Dome","Film evenings","Media switch","Lamp","02:00","Setup book",tenant) if w in shown.split("List:")[0]], shown
        call("POST",f"/purpose/{room}/unknown",dict(words=["room"]),422); call("POST",f"/purpose/{room}/unknown",dict(words=["secret plan"]),422)
        script.append(dict(words=[dict(word="starbook",product=True,name="StarBook",service="documents",new="x",purpose="<b>y</b>"),dict(word="starbook",product=True,name="StarBook"),dict(word="room",product=True,name="Room"),"x"]))
        r = ask(["starbook"]); assert r["products"] == [dict(word="starbook",name="StarBook",service="documents",new="",purpose="")] and r["left"] == [] and sent[-1] == shown
        # Another product, an invented key or a doubt is no answer.
        for bad in (dict(word="starbook",product=True,name="Jellyfin",service="media"),dict(word="starbook",product=True,name="StarBook",service="spaceships"),dict(word="starbook",product=False,name="StarBook"),dict(word="starbook",product="yes",name="StarBook")):
            script.append(dict(words=[bad])); assert ask(["starbook"]) | dict(cost="") == dict(products=[],left=["starbook"],cost=""), bad
        for wrong in ("no idea",httpx.ReadTimeout("secret")):
            script.append(wrong); assert "secret" not in ask(["starbook"],502)["detail"]
        script.append(openrouter.BudgetExhausted()); ask(["starbook"],402)
        q = call("POST",f"/purpose/{room}/unknown",dict(words=["starbook"])); n = len(sent)
        call("POST",f"/purpose/{room}/unknown",dict(words=["starbook"],prompt=q["prompt"]+" more",seal=q["seal"],revision=3),409); assert len(sent) == n
# A part inside of a machine is a CI only where it matters on its own. It is no machine: nothing asks it, and it has no purpose of its own.
card = save("item",name="Graphics card",category="Hardware component"); play = save("item",name="Game corner",category="Virtual machine")
save("relation",subject=card,name="part of",target=host); save("relation",subject=room,name="depends on",target=card); save("relation",subject=play,name="depends on",target=card)
assert {a["name"] for a in call("GET","/inventory/impact/"+card)["affected"]} >= {"room-7","Game corner"} and "Dome host" not in {a["name"] for a in call("GET","/inventory/impact/"+card)["affected"]}
from core import live
from core.inventory import snapshot
with connect() as db:
    state = snapshot(db,tenant); assert not live.machine(state,card) and live.machine(state,room)
look(card,code=404); assert "Graphics card" not in json.dumps(call("GET","/owned/suggested"))
# A machine that no tool looks into: a person types what runs there. Nothing is saved or sent before the chain is accepted.
corner = save("item",name="Play corner",category="Virtual machine"); count = lambda: len(call("GET","/inventory")["item"])
def say(typed, products=(), code=200, **more):
    return call("POST",f"/purpose/{corner}"+("/accept" if more else ""),dict(typed=list(typed),products=list(products),**more),code)
had, asked_, d = count(), len(sent), say([])
assert [l["id"] for l in d["lines"]] == ["machine"] and "Games" in d["services"].values()
three = ["Sunshine","Lutris","Rocks & Comets"]; d = say(three+["  sunshine "])
assert [l["id"] for l in d["lines"]] == ["service:games","software:lutris","software:sunshine","machine"] and all(l["why"] == "You said that it runs here" for l in d["lines"] if l["level"] == 2)
assert [(u["word"],u["typed"]) for u in d["unknown"]] == [("Rocks & Comets",True)], "an unknown program is asked about and not added"
rocks = dict(word="Rocks & Comets",name="Rocks & Comets",service="games",needs="Lutris"); d = say(three,[rocks]); by = {l["id"]:l for l in d["lines"]}
assert by["software:rocks comets"]["needs"] == "software:lutris" and not d["unknown"] and count() == had and len(sent) == asked_
# Two that need each other, or one that nobody knows: that says nothing.
loop = say(["Aaa","Bbb"],[dict(word="Aaa",name="Aaa",needs="Bbb"),dict(word="Bbb",name="Bbb",needs="Aaa")]); assert sum(bool(l.get("needs")) for l in loop["lines"]) <= 1 and not any(l.get("needs") for l in say(["Aaa"],[dict(word="Aaa",name="Aaa",needs="Aaa")])["lines"]+say(["Aaa"],[dict(word="Aaa",name="Aaa",needs="none")])["lines"])
say(["x"*61],code=422); say(["a\nb"],code=422); say([str(n) for n in range(13)],code=422)
r = say(three,[rocks],revision=d["revision"],lines=[dict(id=l["id"]) for l in d["lines"] if not l["done"]]); assert r["new"] == 4 and count() == had+4, r
state = call("GET","/inventory"); name = lambda k:state["item"][k]["name"]; edges = {(name(e["subject"]),e["name"],name(e["target"])) for e in state["relation"].values() if e["active"]}
assert {("Rocks & Comets on Play corner","depends-on","Lutris on Play corner"),("Rocks & Comets on Play corner","runs-on","Play corner"),("Games","depends-on","Sunshine on Play corner")} <= edges and r["links"] == 7, (r,edges)
lutris = next(k for k in state["item"] if name(k) == "Lutris on Play corner"); assert {"Rocks & Comets on Play corner","Games"} <= {a["name"] for a in call("GET","/inventory/impact/"+lutris)["affected"]}
d = say(three,[rocks]); assert all(l["done"] for l in d["lines"]) and count() == had+4, "the same again is recorded already"
print("PASS a machine says what it is for, with a reason for each line, and a person accepts once")
