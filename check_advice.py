"""An invented observatory club connects things by hand. Rooksaga says what would be better, and the club decides."""
from datetime import date, timedelta
import json
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("reader","reader"))}))
import advice
from core import proposals
from api import app, connect
from core.inventory import snapshot, write

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (method,path,r.status_code,r.text[:300])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def tie(s, name, t, **more):
    return save("relation",subject=s,target=t,name=name,**more)


def before(s, name, t):
    return call("POST","/inventory/advice/before",dict(subject=s,name=name,target=t))["advice"]


def press(r, s, name, t, answer="better", code=200):
    return call("POST","/inventory/advice",dict(subject=s,name=name,target=t,mark=r["mark"],answer=answer),code)


show = lambda by="guide":call("GET","/inventory/advice",by=by)
edges = lambda:{(names[e["subject"]],e["name"],names[e["target"]]) for e in call("GET","/inventory")["relation"].values() if e["active"]}

call("GET","/auth/me"); guide = next(k for k,e in call("GET","/knowledge/articles")["directory"].items() if e["name"] == "guide")
box, shed, attic = (save(name=n,category="Host") for n in ("north/box","north/shed","attic01"))
photos, site, films = (save(name=n,category="Business service") for n in ("Family photos","Club website","Films"))
door = save(name="Sign-in",category="Technical service")
album, player = (save(name=n,category="Application instance",fields=dict(software=s)) for n,s in (("Picture album","Immich"),("Film player","Jellyfin")))
names = {k:i["name"] for k,i in call("GET","/inventory")["item"].items()}
tie(album,"runs on",box); tie(player,"runs on",box)

# Right things are left alone: the usual connections say nothing.
assert before(photos,"depends on",album) == [] and before(photos,"depends on",door) == [] and before(album,"depends on",door) == [] and before(photos,"depends on",shed) == []
assert before(door,"supports",album) == [], "a sign-in helps an application"

# A machine is chosen although the application stands in between. One press saves the application instead.
r, = before(photos,"depends on",box); assert r["rule"] == "between" and r["do"] == "Use Picture album instead" and r["better"]["says"] == "Family photos depends on Picture album", r
assert "Film player" not in r["says"], "only what is known for this work"
kept = edges(); assert show()["odd"] == [] and edges() == kept, "looking changes nothing"
assert press(r,photos,"depends on",box) == dict(done="better",saved="Family photos depends on Picture album",ended=[]) and edges() == kept | {("Family photos","depends-on","Picture album")}
r, = before(photos,"depends on",box); assert not r["do"] and "second time" in r["says"]; press(r,photos,"depends on",box,code=422)

# The same fact the other way round is found before saving. What says more may replace it.
r, = before(album,"supports",photos); assert r["rule"] == "twice" and not r["do"] and "“Family photos depends on Picture album” is saved already" in r["says"], r
tie(player,"supports",films); r, = before(films,"depends on",player); assert r["do"] == "Replace it", r
assert press(r,films,"depends on",player)["ended"] == ["Film player supports Films"] and ("Film player","supports","Films") not in edges() and ("Films","depends-on","Film player") in edges()

# The unusual direction offers to turn it round.
r, = before(site,"supports",door); assert r["rule"] == "backwards" and r["better"]["says"] == "Sign-in supports Club website" and r["do"] == "Turn it round", r

# A circle is named with every CI on it. No button guesses which connection is wrong.
tie(door,"depends on",shed); r, = before(shed,"depends on",door); assert r["rule"] == "circle" and not r["do"] and "north/shed → Sign-in → north/shed" in r["says"], r
tie(shed,"depends on",attic); r, = before(attic,"depends on",door); assert "attic01 → Sign-in → north/shed → attic01" in r["says"] and [a["name"] for a in r["about"]] == ["attic01","Sign-in","north/shed"]

# Only what is really odd stands in the list. Advice never blocks: every one of them could be saved.
assert show()["odd"] == []
old, new = (save(name=n,category="Application instance") for n in ("WordPress on attic","WordPress on north/box")); names |= {old:"WordPress on attic",new:"WordPress on north/box"}
tie(old,"runs on",attic); tie(new,"runs on",box); tie(site,"depends on",new); tie(site,"depends on",old)
assert show()["odd"] == [], "two that are both in use are nobody's mistake"
call("POST","/inventory",dict(kind="item",action="life",ref=attic,life="dormant",until=str(date.today()+timedelta(days=60)),party=guide,reason="Moved",revision=call("GET","/inventory")["revision"]))
tie(photos,"depends on",box); tie(site,"supports",door); tie(attic,"depends on",door)
odd = {r["what"]:r for r in show()["odd"]}
assert {k:r["rule"] for k,r in odd.items()} == {"Club website depends on WordPress on attic":"old","Family photos depends on north/box":"between","Club website supports Sign-in":"backwards","attic01 depends on Sign-in":"circle"}, odd.keys()
r = odd["Club website depends on WordPress on attic"]; assert "not in use any more (dormant)" in r["says"] and "WordPress on north/box is the same application" in r["says"] and r["do"] == "Remove this one", r["says"]

# "It is right like this" ends it, also after the next reading. It can be taken back.
press(odd["Family photos depends on north/box"],photos,"depends on",box,"fine"); now = show(); assert len(now["odd"]) == 3 and [r["what"] for r in now["fine"]] == ["Family photos depends on north/box"] and now["fine"][0]["by"]
tie(player,"depends on",door); assert len(show()["odd"]) == 3 and len(show()["fine"]) == 1
press(now["fine"][0],photos,"depends on",box,"again"); assert len(show()["odd"]) == 4 and show()["fine"] == []
# The better way is done in one step, and the history keeps what was there.
press(odd["Family photos depends on north/box"],photos,"depends on",box); press(r,site,"depends on",old); press(odd["Club website supports Sign-in"],site,"supports",door)
assert ("Family photos","depends-on","north/box") not in edges() and ("Club website","depends-on","WordPress on attic") not in edges() and ("Sign-in","supports","Club website") in edges() and ("Club website","supports","Sign-in") not in edges()
assert [r["rule"] for r in show()["odd"]] == ["circle"]; press(odd["Club website supports Sign-in"],site,"supports",door,code=409)
press(show()["odd"][0],attic,"depends on",door,code=422)

# A service straight on a machine, and nothing says which application does it. A person says it once.
wall = save(name="Club wall",category="Technical service"); film = save(name="grafana02",category="Virtual machine"); drawer = save(name="drawer",category="Storage system"); empty = save(name="annex",category="Virtual machine")
dash = save(name="Monitoring",category="Technical service"); names |= {wall:"Club wall",film:"grafana02",drawer:"drawer",empty:"annex",dash:"Monitoring"}
tie(dash,"depends on",film); tie(wall,"depends on",empty); tie(wall,"depends on",drawer)
gaps = {r["what"]:r for r in show()["odd"] if r["rule"] == "missing"}
assert {k:r["ask"]["likely"] for k,r in gaps.items()} == {"Monitoring depends on grafana02":"Grafana","Club wall depends on annex":""}, gaps
press(gaps["Club wall depends on annex"],wall,"depends on",empty,code=422); assert ("Club wall","depends-on","annex") in edges()
done = call("POST","/inventory/advice",dict(subject=dash,name="depends on",target=film,mark=gaps["Monitoring depends on grafana02"]["mark"],answer="better",application="Grafana")); assert done["saved"] == "Monitoring depends on Grafana, which runs on grafana02", done
now = call("GET","/inventory"); made = next(k for k,i in now["item"].items() if i["name"] == "Grafana"); names[made] = "Grafana"
assert now["item"][made]["category"] == "Application instance" and {("Monitoring","depends-on","Grafana"),("Grafana","runs-on","grafana02")} <= edges() and ("Monitoring","depends-on","grafana02") not in edges()
press(gaps["Club wall depends on annex"],wall,"depends on",empty,"fine"); assert not [r for r in show()["odd"] if r["rule"] == "missing"]

# The first tool called it a host, and another one knows that it is a virtual machine. Only the class changes, and only if a person says so.
def told(item, ref, category, feed):
    with connect() as db:
        user = SimpleNamespace(subject="basic:guide",tenant=tenant)
        write(db,user,"source",ref,dict(name=names[item],category=category,feed=feed,source="x",fields={},raw={})); write(db,user,"link",ref,dict(target=item,action="link",reason="Same machine"))


orbit, bare, twice, sub = (save(name=n,category="Host",fields=f) for n,f in (("orbit01",dict(software="Star charts")),("slate01",{}),("moon01",{}),("comet01",{})))
names |= {orbit:"orbit01",bare:"slate01",twice:"moon01",sub:"comet01"}
kinds = lambda:{r["what"]:r for r in show()["odd"] if r["rule"] == "class"}
told(orbit,"r1","Host","Watcher"); told(bare,"r2","Host","Watcher"); assert kinds() == {}, "a tool that calls every machine a host knows nothing better"
told(orbit,"r3","Virtual machine","Machine room"); told(twice,"r4","Virtual machine","Machine room"); told(twice,"r5","Container","Dock"); told(film,"r6","Virtual machine","Machine room"); told(sub,"r7","Virtual machine","Machine room")
assert set(kinds()) == {"orbit01","comet01"}, "two tools that say two things, and what fits already, are no advice"
r = kinds()["orbit01"]; assert r["says"] == "Machine room says that orbit01 is a Virtual machine. It is recorded as a Host." and r["better"]["says"] == "orbit01 is a Virtual machine", r
old = call("GET","/inventory")["item"][orbit]; press(dict(mark="other"),orbit,"","",code=409); press(r,orbit,"",""); new = call("GET","/inventory")["item"][orbit]
assert new["category"] == "Virtual machine" and all(new[k] == old[k] for k in ("name","reason","fields","place")) and set(kinds()) == {"comet01"}
call("POST","/inventory/advice",dict(subject=sub,name="",target="",mark=kinds()["comet01"]["mark"],answer="better"),403,"reader")
press(kinds()["comet01"],sub,"","","fine"); assert kinds() == {} and [r["what"] for r in show()["fine"] if r["rule"] == "class"] == ["comet01"] and call("GET","/inventory")["item"][sub]["category"] == "Host"

# Only people who may connect CIs decide. What an assistant suggests carries the same advice.
call("POST","/inventory/advice/before",dict(subject=photos,name="depends on",target=box),403,"reader"); assert show("reader")["manager"] is False
call("POST","/inventory/advice",dict(subject=photos,name="depends on",target=box,mark="x",answer="fine"),403,"reader")
with connect() as db:
    state = snapshot(db,tenant)
    said = dict(proposals.meant(state,dict(kind="relation",action="",subject=photos,name="depends on",target=box)))
    assert "says it a second time" in said["Worth a look"] and "needs north/box to work" in said["It would mean"], said
    assert "Worth a look" not in dict(proposals.meant(state,dict(kind="relation",action="",subject=photos,name="depends on",target=door)))
text = open("advice.py").read().casefold(); assert not [w for w in ("proxmox","unifi","node64","ansible","immich","nextcloud") if w in text]
print("Advice: names what would be better, never blocks, and is remembered.")
