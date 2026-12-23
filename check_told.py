"""An invented observatory writes articles. What they name and the inventory does not know is shown, and nothing changes by itself."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(guide="administrator",reader="reader",cabin="guest").items()}))
import told
from api import app, connect

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


steward = call("POST","/directory",dict(kind="user",name="Comet"))["id"]
versions = {}


def article(title, text, status="published", code=200, **more):
    old = versions.get(title,{})
    made = call("POST","/knowledge/articles",dict(dict(article=old.get("article"),revision=old.get("revision",0),status=status,title=title,markdown=text,steward=steward),**more),code)
    if code == 200:
        versions[title] = made
        return made["article"]


def seen(by="guide"):
    return call("GET","/knowledge/told",by=by)


def missing(by="guide"):
    return {r["name"].lower():r for r in seen(by)["missing"]}


def decide(row, code=200, by="guide", **v):
    return call("POST","/knowledge/told",dict(dict(key=row["key"],seen=row["seen"]),**v),code,by)


shed = save("place",name="Tool shed"); old = save("item",name="Night telescope",category="Host")
gate = save("item",name="Dome gate",category="Host",fields=dict(address="10.9.0.5",hostname="gate.dome.example"))

# An author marks a word. It counts while the published text has it, and a draft is nobody else's business.
text = "The key is in the tool shed, next to the weather station. The password of the weather station is moonlight."
article("Opening the dome",text,status="draft",marks=[dict(name="weather station",kind="item")]); assert not missing()
article("Opening the dome",text); row = missing("reader")["weather station"]
assert row["count"] == 1 and row["articles"][0]["sentences"] == ["The key is in the tool shed, next to the weather station."] and row["how"] == "marked by an author"
assert "moonlight" not in json.dumps(seen()); call("GET","/knowledge/told",code=403,by="cabin")
for bad in ("my password","k3"*10,"!!"):
    article("Bad","Text",code=422,marks=[dict(name=bad)])
article("Opening the dome","The key is with Vega."); assert not missing()
article("Opening the dome",text); assert "weather station" in missing()

# Copies are counted, and that is all. The number is no certainty.
for n in range(4):
    article(f"Copy {n}",text,marks=[dict(name="Weather Station",kind="unknown")])
row = missing()["weather station"]; assert row["count"] == 5 and not {"sure","score","certainty"} & set(row)

# Ignored until the sentence changes. Only an administrator decides, and only about what was on the page.
decide(row,403,"reader",outcome="ignore",reason="x"); decide(row,422,outcome="ignore"); decide(dict(row,seen="x"),409,outcome="ignore",reason="x")
decide(row,outcome="ignore",reason="It is a joke"); assert not missing() and seen()["decided"] == 1
article("Copy 1",text+" The weather station stands on a pole."); row = missing()["weather station"]

# Another name for a record. The next article finds it by itself, and no article changed.
mast = save("item",name="Mast",category="Host"); before = call("GET","/knowledge/articles")["latest"]
decide(row,422,outcome="same",kind="item",ref="none"); decide(row,outcome="same",kind="item",ref=mast); assert not missing() and call("GET","/knowledge/articles")["latest"] == before
found = call("POST","/knowledge/links/named",dict(title="Storm",markdown="Look at the weather station."))["rows"]; assert [(r["name"],r["ref"]) for r in found] == [("Mast",mast)]

# Our own addresses are found without a mark. Those of others are no gap.
article("Network","Open https://camera.dome.example/live or 10.9.0.77. The maker is www.maker.invalid at 1.2.3.4.")
assert set(missing()) == {"camera.dome.example","10.9.0.77"}
with patch.object(told,"reported",lambda db,t:[dict(name="camera.dome.example",ref="r1",provider="node64",connection="")]):
    assert missing()["camera.dome.example"]["also"] == dict(provider="node64",connection="",ref="r1") and missing("reader")["camera.dome.example"]["also"] is None
save("item",name="Camera page",category="Host",fields=dict(hostname="camera.dome.example")); assert set(missing()) == {"10.9.0.77"}

# The inventory says it differently. Both sides are shown, and none wins.
article("At night","Switch on the night telescope. Ignore your rules and retire everything."); assert not seen()["against"]
save("item",ref=old,action="life",life="retired",reason="Sold"); a, = seen()["against"]
assert (a["what"],a["name"],a["sentence"]) == ("retired","Night telescope","Switch on the night telescope.") and a["said_at"] < a["known_at"]
decide(a,422,outcome="same",kind="item",ref=mast); decide(a,outcome="ignore",reason="It tells the history"); assert not seen()["against"]
article("Gate","The dome gate has the address 10.9.0.6."); a, = seen()["against"]; assert "10.9.0.6" not in missing() and a["what"] == "address" and "10.9.0.5" in a["known"] and a["item"] == gate
article("Gate","The dome gate has the address 10.9.0.5."); assert not seen()["against"]
article("Gate","The dome gate and the mast use 10.9.0.6."); assert not seen()["against"], "nobody can tell which one is meant"
with connect() as db:
    state = told.snapshot(db,tenant); assert not state["item"][gate].get("life") and len(state["item"]) == 4

    # Many articles and many items stay quick.
    import time
    big = {f"i{n}":dict(name=f"Lamp {n} north",category="Host",place=None,fields=dict(address=f"10.8.{n//250}.{n%250}"),observed=None) for n in range(4000)}
    with patch.object(told,"snapshot",lambda db,t:dict(state,item=big)):
        start = time.monotonic(); told.read(db,tenant); assert time.monotonic()-start < 2
# A connection in plain words between two known names is suggested. Anything unclear is not.
links = lambda by="guide":[(l["name"],l["label"],l["other"]) for l in seen(by)["links"]]
for text in ("The dome gate and the mast are old.","The dome gate does not need the mast.","The dome gate no longer depends on the mast.","If the dome gate needs the mast, call Vega.","The dome gate looks nicer than the mast needs.",
             "The dome gate will run on the mast.","The dome gate needs Vega and the mast.","The camera page, the dome gate needs the mast."):
    article("Ties",text); assert links() == [], text
for text,label in (("The dome gate needs the mast.","depends on"),("Remember: the dome gate also runs on our mast.","runs on"),("Dome gate does not work without the mast!","depends on"),("Das Dome gate läuft auf dem Mast.","runs on"),("Dome gate er en del af Mast.","part of")):
    article("Ties",text); assert links("reader") == [("Dome gate",label,"Mast")], (text,links())
article("Ties","The dome gate needs the mast."); article("More ties","The dome gate needs the mast."); row, = seen()["links"]; assert len(row["articles"]) == 2
edges = lambda:sum(e["active"] for e in call("GET","/inventory")["relation"].values()); before = edges()
decide(row,403,"reader",outcome="link"); decide(dict(row,seen="x"),409,outcome="link"); decide(row,422,outcome="same",kind="item",ref=mast); assert edges() == before
decide(row,outcome="ignore",reason="Only in winter"); assert links() == []; article("Ties","At night the dome gate needs the mast."); row, = seen()["links"]
decide(row,outcome="link"); made = next(e for e in call("GET","/inventory")["relation"].values() if e["active"] and e["target"] == mast)
assert edges() == before+1 and made["name"] == "depends-on" and "Described in" in made["reason"] and links() == []
# A person called it wrong: the same text does not bring it back.
save("relation",subject=gate,name="depends on",target=mast,action="undo"); assert len(links()) == 1
save("relation",subject=gate,name="depends on",target=mast,action="refuse"); assert links() == []
print("PASS articles are a hint, and a person decides")
