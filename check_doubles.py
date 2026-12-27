"""An invented observatory club wrote some things down twice. Rooksaga finds them, joins them after a yes, and leaves real pairs alone."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("reader","reader"))}))
from api import app, connect

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(dict(reason="Checked"),**body,kind=kind,revision=call("GET","/inventory")["revision"])).get("ref")


tie = lambda s,name,t:save("relation",subject=s,target=t,name=name)
show = lambda by="guide":call("GET","/inventory/doubles",by=by)["pairs"]
seen = lambda:{(p["goes"]["name"],p["stays"]["name"]) for p in show()}
pair = lambda p:dict(goes=p["goes"]["item"],stays=p["stays"]["item"])


def edges():
    s = call("GET","/inventory"); n = lambda k:s["item"][k]["name"]
    return {(n(e["subject"]),e["name"],n(e["target"])) for e in s["relation"].values() if e["active"]}


call("GET","/auth/me"); guide = next(k for k,e in call("GET","/knowledge/articles")["directory"].items() if e["name"] == "guide")
north, old = save(name="north01",category="Virtual machine"), save(name="north",category="Virtual machine")
site, door, help_ = (save(name=n,category=c) for n,c in (("Club website","Business service"),("Sign-in","Technical service"),("Star chat","Business service")))
# The same application three times: without a machine, on the new one and on the old one.
plain, here, there = save(name="Page Maker",category="Application",reason="Writes the pages"), save(name="Page Maker on north01",category="Application instance"), save(name="Page on north",category="Application instance")
tie(here,"runs on",north); tie(there,"runs on",old)
for a in (plain,here,there): tie(site,"depends on",a)
tie(plain,"supports",site); tie(help_,"depends on",plain); tie(plain,"depends on",door)

# Only the one that says nothing about its machine is the same thing. A reader is not asked.
one, = show(); assert (one["goes"]["name"],one["stays"]["name"]) == ("Page Maker","Page Maker on north01") and one["why"] == ["the same name, without the machine in it"], one
assert one["stays"]["runs_on"] == ["north01"] and one["left"] == [] and sorted(one["moves"]) == ["Page Maker on north01 depends on Sign-in","Star chat depends on Page Maker on north01"], one
assert show("reader") == [] and call("POST","/inventory/doubles/join",pair(one),403,"reader")
# Both pages point to each other, so nobody misses what is written on the other one.
assert call("GET",f"/inventory/dots/{plain}",by="reader")["twin"] == dict(item=here,name="Page Maker on north01") and call("GET",f"/inventory/dots/{here}")["twin"]["item"] == plain and call("GET",f"/inventory/dots/{north}")["twin"] is None
assert any(t["key"] == "same:twice" and t["count"] == 1 for t in call("GET","/tasks")["tasks"])

# What hangs on it moves along: the article, the contract, the device and the link of a tool. What no rule can move is named, and nothing is joined before.
article = call("POST","/knowledge/articles",dict(revision=0,status="published",title="Write a page",markdown="Press New.",steward=guide,links=[dict(kind="item",ref=plain)]))["article"]
device = call("POST","/owned/assets",dict(name="Page box",kind="Computer",state="in stock"))["record"]
call("POST",f"/owned/assets/{device}/use",dict(item=plain,use=0,since=str(__import__("datetime").date.today())))
deal = call("POST","/owned/contracts",dict(name="Page care",provider="Club shop",renewal="none",pays_for=[dict(kind="item",ref=plain)]))["record"]
p, = show(); assert p["left"] == [] and p["along"] == ["The purpose “Writes the pages”","The article “Write a page”","The device Page box","The contract Page care"], p
store = save(name="Page store",category="Storage system"); plan = dict(what="machine",hours=24,reason="Every night",target=plain,store=store)
record = call("POST","/backups",plan)["record"]; p, = show(); assert [x["page"] for x in p["left"]] == ["Backups"], p["left"]
before = edges(); assert "backup plan" in call("POST","/inventory/doubles/join",pair(one),422)["detail"] and edges() == before
rev = next(x for x in call("GET","/backups")["plans"] if x["record"] == record)["revision"]; call("POST","/backups",dict(plan,target=here,record=record,revision=rev))

# One yes: the connections move, nothing is said twice, and the other one is retired with its history.
done = call("POST","/inventory/doubles/join",pair(one)); assert done["retired"] == "Page Maker" and sorted(done["moved"]) == sorted(one["moves"]), done
assert edges() == {("Page Maker on north01","runs-on","north01"),("Page on north","runs-on","north"),("Club website","depends-on","Page Maker on north01"),("Club website","depends-on","Page on north"),
                   ("Star chat","depends-on","Page Maker on north01"),("Page Maker on north01","depends-on","Sign-in")}, edges()
gone = call("GET","/inventory")["item"][plain]; assert gone["life"]["state"] == "retired" and "written down twice" in gone["life"]["reason"] and gone["reason"] == "Writes the pages"
links = lambda a:[l["ref"] for l in next(x for x in call("GET","/knowledge/articles")["published"] if x["article"] == a)["links"]]
own = call("GET",f"/owned/item/{here}"); assert links(article) == [here] and [d["name"] for d in own["devices"]] == ["Page box"] and [c["name"] for c in own["contracts"]] == ["Page care"], own
assert show() == [] and call("POST","/inventory/doubles/join",pair(one),409) and call("GET",f"/inventory/dots/{here}")["twin"] is None

# Two installations on two machines, a part with the same name, another family, and three of a kind are no mistake.
south = save(name="south01",category="Host"); two = save(name="Page Maker on south01",category="Application instance"); tie(two,"runs on",south)
save(name="Page Maker",category="Software component"); save(name="Page Maker",category="Network device")
for n in ("lens 1","lens 2"): save(name=n,category="Host")
for _ in range(3): save(name="Dome lamp",category="Connected device")
assert show() == [], seen()

# The same number is a clear sign, also with another name. A person says that they are two, and is not asked again.
a, b = save(name="Box in the shed",category="Host",fields=dict(serial="STAR-0001")), save(name="shed01",category="Storage system",fields=dict(serial="star-0001"))
p, = show(); assert p["why"] == ["the same serial number"] and {p["goes"]["item"],p["stays"]["item"]} == {a,b}
call("POST","/inventory/doubles/apart",pair(p),403,"reader"); call("POST","/inventory/doubles/apart",pair(p)); assert show() == []

# One tool that lists both says that they are two, also when one is a copy of the other. Two connections of it can see the same thing, but its name alone is no sign.
from inventory import snapshot
import copy, doubles
one, two = save(name="Moon desk",category="Virtual machine",fields=dict(uuid="0a0a0a0a-1111-4222-8333-444444444444")), save(name="moon-desk",category="Virtual machine")
with connect() as db:
    plainly, answered = snapshot(db,tenant), doubles.kept(db,tenant)
def lists(a, b, uuid=False):
    s = copy.deepcopy(plainly)
    for ref,(k,(kind,at)) in enumerate(((one,a),(two,b))):
        s["source"][f"s{ref}"] = dict(source=kind,instance=at,name=s["item"][k]["name"],fields={},raw={},feed="Star tool"); s["link"][f"s{ref}"] = dict(target=k,action="link")
    if uuid: s["item"][two]["fields"]["uuid"] = s["item"][one]["fields"]["uuid"]
    return len(doubles.pairs(s,answered))
assert lists(("pve_qemu","a"),("hosts","")) == 1, "two tools with one name each are asked about"
assert [lists(("pve_qemu","a"),("pve_qemu",at),uuid) for at in "ab" for uuid in (False,True)] == [0,0,0,1]
assert lists(("kuma_checks","a"),("kuma_checks","a")) == 1, "names that lead to a thing do not count things"
p, = show(); call("POST","/inventory/doubles/apart",pair(p)); assert show() == []
# People and teams have a list of their own. A CI is never asked about there, so nobody answers twice.
call("POST","/graph/records",dict(type="entity",kind="Person",name="guide",evidence="Club list",authority="Club"))
names = lambda:call("GET","/graph/manage")["candidates"]
c, = names(); assert not c["source"].startswith("item:") and any(t["key"] == "same:graph" and "same name" in t["ask"] for t in call("GET","/tasks")["tasks"])
call("POST","/graph/records",dict(type="identity",name="distinct identities",source=c["source"],target=c["target"],basis=c["basis"],origin="confirmed",authority="A person looked at both",evidence="Two different ones")); assert names() == []

# A fact that only the other one has is never lost. Where both say something else, a person chooses, and can keep either of them.
x, y = save(name="Rain gauge",category="Connected device",fields=dict(model="RG-1")), save(name="rain-gauge",category="Connected device"); tie(y,"depends on",north)
p, = show(); assert p["goes"]["item"] == x and "RG-1" in p["along"][0] and p["differs"] == [] and p["why"] == ["the same words in the name"], p
save(ref=y,name="rain-gauge",category="Connected device",fields=dict(model="RG-2",firmware="4"))
p, = show(); assert [(f["field"],f["mine"],f["theirs"]) for f in p["differs"]] == [("model","RG-1","RG-2")] and p["along"] == [], p
turned = p["other"]; assert (turned["goes"]["item"],turned["stays"]["item"]) == (y,x) and any("4" in a for a in turned["along"]) and [f["mine"] for f in turned["differs"]] == ["RG-2"], turned
call("POST","/inventory/doubles/join",dict(pair(p),take=["serial"]),409); assert call("GET","/inventory")["item"][x].get("life",{}).get("state") != "retired"
call("POST","/inventory/doubles/join",dict(pair(turned),take=["model"])); now = call("GET","/inventory")["item"]
assert now[x]["fields"] == dict(model="RG-2",firmware="4") and now[y]["life"]["state"] == "retired" and ("Rain gauge","depends-on","north01") in edges(), now[x]

# The device was written down twice as well. One record stays, gets what only the other one knows, and nothing is lost.
box_, big = save(name="Star store",category="Storage system"), save(name="star-store",category="Host"); day_ = str(__import__("datetime").date.today())
own_ = lambda ref:[d["name"] for d in call("GET",f"/owned/item/{ref}")["devices"]]; asset = lambda key:next(a for a in call("GET","/owned")["assets"] if a["record"] == key)
def bought(ref, name, **more):
    key = call("POST","/owned/assets",dict(name=name,kind="Storage",state="in stock",**more))["record"]; call("POST",f"/owned/assets/{key}/use",dict(item=ref,use=0,since=day_)); return key
first, second = bought(box_,"Star store box",serial="ST-1",amount=39900,currency="EUR",supplier="Club shop"), bought(big,"star-store box",supplier="Star shop")
disk = call("POST","/owned/assets",dict(name="Star disk",kind="Part",state="in use",part_of=first))["record"]
care_ = call("POST","/owned/contracts",dict(name="Store care",provider="Club shop",renewal="none",pays_for=[dict(kind="asset",ref=first)]))["record"]
p, = show(); way = p if p["goes"]["item"] == box_ else p["other"]; assert way["left"] == [] and any("one device, so only the record “star-store box” stays" in x for x in way["along"]), way
# Two serial numbers are two devices. Then a person has to look, and nothing is joined.
rev = asset(second)["revision"]; body_ = dict(name="star-store box",kind="Storage",state="in use",supplier="Star shop",record=second)
call("POST","/owned/assets",dict(body_,serial="ST-2",revision=rev)); p, = show(); assert [x["page"] for x in p["left"]] == ["Assets"] and "does not fit one device" in p["left"][0]["text"], p["left"]
call("POST","/inventory/doubles/join",pair(p),422); assert own_(box_) == ["Star store box"]; call("POST","/owned/assets",dict(body_,revision=rev+1))
call("POST","/inventory/doubles/join",pair(way)); left, stays = asset(first), asset(second)
assert own_(big) == ["star-store box"] and own_(box_) == [] and (stays["serial"],stays["amount"],stays["currency"],stays["supplier"],stays["state"]) == ("ST-1",39900,"EUR","Star shop","in use"), stays
assert left["state"] == "retired" and "It is the same device as “star-store box”." in left["note"] and left["amount"] == 39900 and asset(disk)["part_of"] == second
assert next(c for c in call("GET","/owned")["contracts"] if c["record"] == care_)["pays_for"] == [dict(kind="asset",ref=second)] and show() == []

# The copy on a machine that is switched off is found by its words, although nobody knows this product.
from datetime import date, timedelta
call("POST","/inventory",dict(kind="item",action="life",ref=old,life="dormant",until=str(date.today()+timedelta(days=60)),party=guide,reason="Moved",revision=call("GET","/inventory")["revision"]))
r, = call("GET","/inventory/advice")["odd"]; assert r["what"] == "Club website depends on Page on north" and "Page Maker on north01 is the same application" in r["says"] and r["do"] == "Remove this one", r

# An assistant points out what no rule sees. It is held to the same limits, and joins nothing.
from fastapi import HTTPException
import doubles
def point(a, b, why="Both show the pictures of the dome."):
    try:
        return doubles.point(connect,tenant,"basic:guide","Star chat",a,b,why)
    except HTTPException as no:
        return no.detail
hints = lambda:[p for p in show() if p["hint"]]
album, photos, wall = save(name="Picture album",category="Application"), save(name="Photo library",category="Application instance"), save(name="Picture wall",category="Business service")
tie(photos,"runs on",south); tie(wall,"depends on",album); was = edges()
assert point(album,photos)["status"] == "waiting" and point(photos,album)["status"] == "known" and edges() == was
two, = hints(); assert (two["goes"]["name"],two["stays"]["name"]) == ("Picture album","Photo library") and two["hint"] == dict(by="Star chat",reason="Both show the pictures of the dome.") and two["why"] == [], two
assert two["moves"] == ["Picture wall depends on Photo library"], two
# A guess is no fact: the page of the CI does not say it to everybody.
assert call("GET",f"/inventory/dots/{album}")["twin"] is None
assert "two kinds" in point(album,wall) and "two installations" in point(photos,next(k for k,i in call("GET","/inventory")["item"].items() if i["name"] == "Page Maker on north01")) and "different CIs" in point(album,album)
assert "no CI" in point(album,"nothing") and "retired already" in point(album,plain) and "1 to 300" in point(album,photos," ") and "1 to 300" in point(album,photos,"x"*301)
# A person says that they are two. After that the assistant hears it too.
call("POST","/inventory/doubles/apart",pair(two)); assert hints() == [] and "two different things" in point(photos,album)
# Yes: joined like every other pair. And no pile of guesses.
chat, talk = save(name="Dome talk",category="Application"), save(name="Night chat",category="Application"); tie(wall,"depends on",talk)
point(chat,talk); one, = hints(); assert call("POST","/inventory/doubles/join",pair(one))["retired"] == "Dome talk" and hints() == []
many = [save(name=f"Tool {'abcdefghijkl'[n]*3}",category="Application") for n in range(12)]
assert [point(many[0],m)["status"] for m in many[1:11]] == ["waiting"]*10 and "wait already" in point(many[0],many[11]) and len(hints()) == 10
print("PASS one thing written down twice is found, joined after a yes, and real pairs are left alone")
