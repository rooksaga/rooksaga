"""An invented club gets its typical services proposed. One list, no model, and nothing twice."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
import starter
from api import app

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


def item(name, category="Virtual machine", **fields):
    return save("item",name=name,category=category,fields=fields)


def offered():
    return {p["service"]:p for p in call("GET","/starter")["proposals"]}


def decide(*choices, code=200):
    return call("POST","/starter",dict(revision=call("GET","/starter")["revision"],choices=[dict(c) for c in choices]),code)


# The set itself is complete and in plain words.
assert len(starter.SET) >= 12
for key,row in starter.SET.items():
    assert row["name"] and row["purpose"] and row["questions"] and row["articles"] and row["signs"] and set(row["needs"]) <= set(starter.SET), key
    assert starter.CLASSES[key] in ("Business service","Technical service") and all(s == "".join(starter.re.split("[^a-z0-9]",s)) for s in row["signs"]), key
assert starter.tokens("photos01") == {"photos01","photos"} and "homeassistant" in starter.tokens("home-assistant") and "n8n" in starter.tokens("n8n-02")

# "And" in two names is no reason to take one for the other.
two = dict(a=dict(name="Films and music"),b=dict(name="Contacts of the club")); assert starter.there(two,{},"calendar") == "b" and starter.there(two,{},"media") == "a" and starter.there(two,{},"network") is None

pair = dict(c=dict(name="Source code"),t=dict(name="Automatic tasks"),f=dict(name="File storage")); assert starter.nearby(pair,{},"code") == [] and starter.nearby(pair,{},"collaboration") == ["f"]
# "Service" and "application" stand in many names. They make no service the same as another one.
loose = dict(g=dict(name="Guest service"),a=dict(name="Application monitoring"),d=dict(name="Application delivery")); assert starter.there(loose,{},"name-service") is None and starter.there(loose,{},"web-access") == "d" and starter.there(loose,{},"monitoring") == "a"
assert starter.there(dict(x=dict(name="Domains of the club")),{},"domains") == "x"
assert offered() == {}
call("GET","/starter",code=403,by="visitor"); call("POST","/starter",dict(revision=0,choices=[]),403,by="visitor")
cloud = item("nextcloud77"); pictures = item("Attic box",automation_roles="immich, base"); paper = item("Paper shelf",category="Host",hostname="archive.club.example")
for n in range(5):
    item(f"Machine {n}",automation_roles="base, prometheus_agent")

now = offered()
assert set(now) == {"collaboration","photos","documents"}, set(now)
assert now["collaboration"]["sure"] and now["collaboration"]["because"] == [dict(id=cloud,name="nextcloud77",what="Virtual machine",sign="nextcloud",strong=True)]
assert now["photos"]["because"][0]["sign"] == "immich" and not now["documents"]["sure"] and now["documents"]["because"][0]["sign"] == "archive"
# An agent on every machine is not the monitoring. The machine that carries its name is.
item("prometheus"); assert offered()["monitoring"]["sure"] and len(offered()["monitoring"]["because"]) == 1

# Nothing exists before a click, and one click settles the list.
before = len(call("GET","/inventory")["item"])
decide(dict(service="collaboration",outcome="added"),dict(service="collaboration",outcome="added"),code=409); decide(dict(service="email",outcome="added"),code=409)
decide(dict(service="collaboration",outcome="maybe"),code=422); decide(dict(service="collaboration",outcome="exists",item=cloud),code=422)
assert len(call("GET","/inventory")["item"]) == before
assert decide(dict(service="collaboration",outcome="added",name="Club cloud"),dict(service="photos",outcome="added"),dict(service="monitoring",outcome="declined")) == dict(added=2,connected=0,declined=1)
state = call("GET","/inventory"); made = {i["name"]:(k,i) for k,i in state["item"].items()}
assert made["Club cloud"][1]["category"] == "Business service" and made["Photos"][1]["reason"] == starter.SET["photos"]["purpose"]
assert {(r["subject"],r["target"],r["name"]) for r in state["relation"].values()} == {(made["Club cloud"][0],cloud,"depends-on"),(made["Photos"][0],pictures,"depends-on")}
assert set(offered()) == {"documents"}, "a decision is not asked again"

# A declined one comes back only with something new, and says what.
item("grafana"); again = offered()["monitoring"]; assert again["new"] == ["grafana · grafana"]
decide(dict(service="monitoring",outcome="declined")); assert "monitoring" not in offered()

# A service that is there under another name is asked about, not doubled.
mail = save("item",name="Our mail",category="Business service"); server = item("mailcow"); p = offered()["email"]; assert p["same"] == [dict(id=mail,name="Our mail")]
assert decide(dict(service="email",outcome="exists",item=mail))["connected"] == 1
state = call("GET","/inventory"); assert any((r["subject"],r["target"]) == (mail,server) for r in state["relation"].values()) and sum("mail" in i["name"].lower() for i in state["item"].values()) == 2

# What waits in Evidence counts as well, and a general word alone connects nothing.
with patch.object(starter,"evidence",lambda *_:[dict(id="",name="dns1",what="Proxmox, waiting in Evidence",named={"dns"},words={"dns"}),dict(id=paper,name="Paper shelf",what="Host",named=set(),words={"documents"})]):
    assert not offered()["name-service"]["sure"] and decide(dict(service="name-service",outcome="added"),dict(service="documents",outcome="added"))["added"] == 2
state = call("GET","/inventory"); fresh = {k for k,i in state["item"].items() if i["name"] in ("Name service","Documents and scanning")}
assert len(fresh) == 2 and not any(r["subject"] in fresh for r in state["relation"].values())
# Retiring an added service is a decision too.
save("item",ref=made["Photos"][0],action="life",life="retired",anyway=True,reason="Nobody used it"); assert "photos" not in offered()
# Software that only a tool reports counts as well, although nobody accepted that record. A name that sounds alike is only a hint.
from core import dots
screen = item("room-7"); item("Media cable",category="Network device")
assert not any(b["id"] == screen for p in offered().values() for b in p["because"])
# A switch called "Media" serves the screen in that room. It is part of the network and no sign of a service with films.
assert not any(b["name"] == "Media cable" for key,p in offered().items() if key != "network" for b in p["because"])
with patch.object(dots,"stored",lambda db,t:{screen:[dict(attribute="automation_roles",value="jellyfin",source="Automation",how="same IP address",state="seen"),dict(attribute="version",value="kodi",source="Automation",how="x",state="seen")]} if t == tenant else {}):
    media = offered()["media"]; assert media["sure"] and media["because"][0] == dict(id=screen,name="room-7",what="Virtual machine",sign="jellyfin",strong=True) and len(media["because"]) == 1
print("PASS typical services are proposed with a reason, in one list, and never twice")
