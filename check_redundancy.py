"""An invented club has two name servers, and one of them is enough. Only if a person said so, and only as long as that is true."""
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("keeper","editor"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="administrator")}))
import agent_read
import hours
import live
import planned
import proposals
import redundancy
import restart
from api import app, connect
from entitled import Who
from impact import hanging, impact, layers
from inventory import resolve, snapshot
import week

client = TestClient(app)
now = datetime.now(timezone.utc).replace(microsecond=0)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


def state():
    with connect() as db:
        found = snapshot(db,tenant)
    resolve(found)
    return found


def facts(ref, **fields):
    i = call("GET","/inventory")["item"][ref]
    save("item",ref=ref,name=i["name"],category=i["category"],fields={k:v for k,v in (i["fields"] | fields).items() if v})


def group(members, code=200, by="guide", **more):
    return call("POST","/inventory/redundancy",dict(dict(subject=club,members=members),**more),code,by)


def own(ref=None):
    return call("GET","/inventory/redundancy/"+(ref or club))["own"]


def change(**more):
    g = own()[0]
    return group(more.pop("members",[m["item"] for m in g["members"]]),record=g["ref"],revision=g["revision"],**dict(dict(enough=g["enough"],by_itself=g["by_itself"],tried=g["tried"] or None,article=g["article"] or None),**more))


stops = lambda ref,**v:{a["name"] for a in impact(state(),ref,**v)["affected"]}
kept = lambda ref,**v:[k["says"] for k in impact(state(),ref,**v)["kept"]]
ask = lambda ref,**v:restart.look(state(),ref,**v)

club = save("item",name="Club names",category="Business service")
first, second, third = (save("item",name=n,category="Virtual machine") for n in ("First name server","Second name server","Third name server"))
switch = save("item",name="Hall switch",category="Network device"); box = save("item",name="Hall box",category="Host"); gate = save("item",name="Gate list",category="Business service")
for name,target in (("depends on",first),("depends on",second)):
    save("relation",subject=club,name=name,target=target)
save("relation",subject=gate,name="depends on",target=club)

# Without a group everything stays as it is today: each of them stops the club.
assert stops(first) == stops(second) == {"Club names","Gate list"} and not kept(first) and set(hours.needed(state(),club)) == {club,first,second}
before = [dict(impact(state(),k),revision=0) for k in (first,second,club)]; d = call("GET","/inventory/redundancy/"+club)
assert d["own"] == d["member"] == d["changes"] == [] and {n["name"] for n in d["needs"]} == {"First name server","Second name server"} and d["manager"] is True
assert call("GET","/restart/"+first)["now"]["verdict"] == "ask" and call("GET","/restart/"+first)["kept"] == []

# What cannot be a group is refused, and whoever may only read saves nothing.
group([first],422); group([first,box],422); group([first,first],422); group([first,second],422,enough=2); group([first,second],422,subject=box); group([first,second],403,by="visitor"); group([first,second],403,by="far")
group([first,second],422,tried=(now+timedelta(days=3)).date().isoformat()); group([first,second],422,article=str(uuid4())); assert not own()

# One of these is enough: the club keeps its names, and there is no reserve meanwhile.
group([first,second],by_itself=True,by="keeper"); g, = own()
assert (g["says"],g["holds"],g["tried"],g["shared"]) == ("One of 2 is enough",True,"",[]) and call("GET","/inventory/redundancy/"+first)["member"][0]["subject"]["item"] == club
says = "Keeps running on Second name server. There is no reserve until First name server is back."
assert stops(first) == stops(second) == set() and kept(first) == [says] and impact(state(),first)["status"] == "enough left" and set(hours.needed(state(),club)) == {club}
d = ask(first,seen={second:dict(state="working",says="Running")}); assert d["now"]["verdict"] == "yes" and d["services"] == [] and (d["kept"][0]["name"],d["kept"][0]["says"],d["kept"][0]["tried"]) == ("Club names",says,""), d
# No tool is connected here. So nobody can say whether the other one runs, and that is no yes.
d = call("GET","/restart/"+first); assert d["now"]["verdict"] == "look" and "no tool can say whether Second name server works" in d["now"]["why"] and d["kept"][0]["says"] == says and d["services"] == [], d
group([first,second],422)    # One of them stands in a group already.

# Both down, or one down and the other one chosen: the club loses its names.
assert stops(first,down={second}) == {"Club names","Gate list"} and not kept(first,down={second})
d = ask(first,seen={second:dict(state="off",says="Off")}); assert d["now"]["verdict"] == "ask" and [s["name"] for s in d["services"]] == ["Club names","Gate list"] and d["down"][0]["name"] == "Second name server" and not d["kept"], d
with connect() as db:
    who = Who(db,tenant,state())
both = planned.effect(state(),[first,second],now,now+timedelta(hours=1),who); one = planned.effect(state(),[first],now,now+timedelta(hours=1),who)
assert both["services"] == ["Club names","Gate list"] and one["services"] == [] and both["may_use"]["unknown"] == ["Club names","Gate list"] and one["may_use"]["unknown"] == []
# An outage that somebody planned for the other one counts while it lasts, and afterwards the restart fits.
hour = lambda h:(now+timedelta(hours=h)).isoformat()
made = call("POST","/planned",dict(starts=hour(-1),ends=hour(2),why="New disk",items=[second]))
d = ask(first); assert [s["name"] for s in d["services"]] == ["Club names","Gate list"] and d["better"]["at"] == now+timedelta(hours=2), d
assert planned.about(state(),club,now) == [] and planned.about(state(),second,now)
other = call("POST","/planned",dict(starts=hour(-1),ends=hour(2),why="New disk",items=[first])); assert len(planned.about(state(),club,now)) == 2 and planned.should(state(),now)[club]["state"] == "maintenance"
for w in (made,other):
    call("POST",f"/planned/{w['record']}/stop",dict(revision=1))
assert stops(first) == set() and not planned.about(state(),club,now+timedelta(hours=1))

# The state now: what the tools say about one of them, and about both.
def told(**said):
    return [dict(title="Watcher",item=[],around=[dict(item=k,name=k,needed=True,state=s,says=s.capitalize(),since=None) for k,s in ((first,said["a"]),(second,said["b"]))])]
how = lambda **said:live.concluded(state(),club,told(**said))
assert how(a="working",b="working")["says"] == "Should work" and how(a="off",b="off")["says"] == "Probably does not work"
r = how(a="off",b="working"); assert (r["state"],r["says"]) == ("warning","Should work, without a reserve") and "First name server" in r["why"], r

# The cause of a fault: both together, never one of them while the other one runs. Whoever reports a fault can still choose one of them.
import impact as rules
import incidents
from features import outages
s = state(); why = lambda *failing:rules.reasons(s,rules.ways(s),club,{club,*failing})
assert why(first) == [] and why(second) == [] and set(why(first,second)) == {first,second}
desk = incidents.Desk.__new__(incidents.Desk); desk.state = s
report = lambda *bad:dict(service_is=club,guess=None,seen=dict(rows=[dict(item=k,state="off",planned=False) for k in bad]))
assert set(desk.likely(report(club,first,second))) == {first,second} and set(desk.likely(report(club,first))) == {club,first} and {first,second} <= set(desk.needed(report()))
with connect() as db:
    ago = lambda m:now-timedelta(minutes=m)
    with db.cursor() as c:
        c.executemany("INSERT INTO outage(tenant,item,provider,connection,number,starts,ends,seconds) VALUES (%s,%s,'uptimekuma','watch','1',%s,%s,1200)",[(tenant,k,ago(60),ago(40)) for k in (first,second)])
    assert {r["name"] for r in outages.about(db,tenant,s,club)["rows"]} == {"First name server","Second name server"}
    db.rollback()

# Two of three: one may fail, two may not.
save("relation",subject=club,name="depends on",target=third); assert stops(third) == {"Club names","Gate list"}, "a new one counts as needed until somebody says more"
change(members=[first,second,third],enough=2); assert own()[0]["says"] == "2 of 3 are enough"
assert stops(first) == set() and stops(first,down={third}) == {"Club names","Gate list"} and kept(first) == ["Keeps running on Second name server, Third name server. There is no reserve until First name server is back."]
change(enough=1); assert kept(first) == ["Keeps running on Second name server, Third name server."]

# Retired, planned or resting: whoever is not there is no reserve.
save("item",ref=third,action="life",life="retired",anyway=True); g, = own(); assert [m["out"] for m in g["members"]] == ["","","is retired, or not connected any more"] and g["says"] == "One of 2 is enough" and stops(first,down={second})
change(members=[first,second]); facts(second,operating_times="Daily 08:00-20:00 (UTC)"); g, = own()
assert g["holds"] is False and g["members"][1]["out"] == "does not run all the time" and stops(first) == {"Club names","Gate list"} and stops(second) == set() and set(hours.needed(state(),club)) == {club,first}, g

# Somebody has to switch: it stops until then, and the article says how. One that rests can be started by hand.
call("GET","/auth/me"); who_ = next(iter(call("GET","/knowledge/articles")["directory"]))
article = call("POST","/knowledge/articles",dict(revision=0,title="Switch the names",markdown="Turn on the second one.",status="published",steward=who_,links=[dict(kind="item",ref=club,inherit=False)],note="Checked"))["article"]
change(by_itself=False,article=article); g, = own(); assert g["holds"] is True and g["by_itself"] is False and g["article"] == article
assert stops(first) == {"Club names","Gate list"} and kept(first) == ["Stops until somebody switches to Second name server."] and kept(second) == ["Keeps running on First name server. There is no reserve until Second name server is back."] and stops(second) == set()
d = ask(first); assert all(s["switch"] for s in d["services"]) and d["kept"][0]["by_itself"] is False and d["kept"][0]["article"] == article and d["now"]["verdict"] == "ask", d
facts(second,operating_times=""); r = how(a="off",b="working"); assert (r["state"],r["says"]) == ("warning","May not work") and "switched" in r["why"], r
change(by_itself=True)

# Both hang on one switch: the group names it, and the switch still stops the club.
for m in (first,second):
    save("relation",subject=m,name="runs on",target=box)
save("relation",subject=box,name="depends on",target=switch)
g, = own(); assert [s["name"] for s in g["shared"]] == ["Hall box","Hall switch"], g
assert "Club names" in stops(switch) and set(hours.needed(state(),club)) == {club,box,switch} and [s["name"] for s in call("GET","/restart/"+switch)["services"]] == ["Club names","Gate list"]
# Every number on the map says the same as the list behind it.
s = state(); assert all(hanging(s).get(k,0) == len(impact(s,k)["affected"]) for k in s["item"])

# What something cannot do without is worked out in one go for all. In made-up worlds with circles and groups of every kind it is what the single failures say.
import random
for seed in range(40):
    dice = random.Random(seed); names = [f"n{n}" for n in range(14)]; links = {}
    for n,a in enumerate(names):
        for b in dice.sample(names,dice.randint(0,3)):
            if a != b: links[f"{a}-{b}"] = dict(subject=a,target=b,name=dice.choice(["depends-on","depends-on","runs-on"]),label="",active=True,revision=1)
    world = dict(s,item={n:dict(s["item"][box],name=n,resolved=dict(operating_times=dict(value=week.ON_DEMAND)) if dice.random() < .15 else {}) for n in names},relation=links,windows=[],redundancy={})
    for a in names:
        below = [e["target"] for e in links.values() if e["subject"] == a and e["name"] == "depends-on"]
        if len(below) > 1: world["redundancy"][a] = dict(subject=a,members=below,enough=dice.randint(1,len(below)-1),by_itself=dice.random() < .6,article="",tried="",revision=1)
    way = rules.ways(world)
    for a in names:
        assert hours.needed(world,a) == [k for k in hours.reached(world,a) if a in rules.stopping(way,[k])[0]], (seed,a)

# The map shows the group from both sides, and what goes on counts as nothing that stops.
up, down = layers(state(),first,"affects"), layers(state(),club,"needs"); rows = lambda x:{r["name"]:r for l in x["layers"] for r in l["rows"]}
assert rows(up)["Club names"]["effect"] == "kept" and rows(up)["Club names"]["reserve"] == "Keeps running without it" and up["enough"][0]["says"] == "One of 2 is enough" and len(up["enough"][0]["links"]) == 2 and up["stops"] == 0
assert rows(down)["First name server"]["reserve"] == "One of 2 is enough" and rows(down)["Hall box"]["reserve"] == "" and down["enough"][0]["shared"] == ["Hall box","Hall switch"]
assert {e["ref"] for e in call("GET","/graph")["edges"] if "ref" in e} >= set(up["enough"][0]["links"])

# An assistant gets the same answer, and what it suggests changes nothing until a person accepts it.
with connect() as db:
    r = agent_read.item(db,tenant,first); assert r["if_it_fails"]["enough_others"][0]["says"] == says and r["one_of_several"][0]["fail_together"] == ["Hall box","Hall switch"], r
    told_ = restart.everything(db,tenant,first,seen=restart.others_now(connect,tenant,first)); page = call("GET","/restart/"+first); assert (told_["kept"],told_["now"]["verdict"],told_["now"]["why"]) == (page["kept"],"look",page["now"]["why"]), told_
def suggest(code=200, members=None, **more):
    try:
        made = proposals.propose_enough(connect,tenant,"sky","Desk",club,members or [first,second],more.get("enough",1),more.get("by_itself",True),more.get("tried"),None,"They do the same work","My person said so")
        assert code == 200, made
        return str(made["proposal"])
    except HTTPException as e:
        assert e.status_code == code, (e.status_code,e.detail)
suggest(422); suggest(422,[first,box]); suggest(422,[first])
day = (now-timedelta(days=2)).date(); offer = suggest(tried=day); row = next(p for p in call("GET","/proposals")["open"] if str(p["id"]) == offer)
assert row["what"] == "One of 2 is enough for Club names" and "fail together with Hall box" in row["warn"][0] and own()[0]["tried"] == "" and ["Tried",day.isoformat()] in row["rows"], row
call("POST",f"/proposals/{offer}",dict(outcome="accepted",reason="")); assert own()[0]["tried"] == day.isoformat() and call("GET","/restart/"+first)["kept"][0]["tried"] == day.isoformat()

# Whoever changes an old state of it changes nothing, and every change stays readable.
g, = own(); group([first,second],409,record=g["ref"],revision=1); call("POST",f"/inventory/redundancy/{g['ref']}/end",dict(revision=1),409); call("POST",f"/inventory/redundancy/{g['ref']}/end",dict(revision=g["revision"]),403,"visitor")
# Two CIs that were one: the group follows to the one that stays, and ends if only one member is left.
copy = save("item",name="Second name server again",category="Virtual machine"); save("relation",subject=club,name="depends on",target=copy)
user = SimpleNamespace(tenant=tenant,subject="guide",role="administrator")
with connect() as db:
    redundancy.joined(db,user,second,copy)
assert [m["item"] for m in own()[0]["members"]] == [first,copy]
with connect() as db:
    redundancy.joined(db,user,copy,first)
assert not own() and stops(first) >= {"Club names"}
log = call("GET","/inventory/redundancy/"+club)["changes"]; assert log[0]["says"].endswith("All of them are needed.") and len(log) > 8 and log[-1]["by"] == "keeper", log
# Taken back, everything is as it was.
save("relation",action="undo",subject=club,name="depends on",target=copy)
call("GET","/inventory/redundancy/"+club,code=404,by="far")
print("redundancy ok")
