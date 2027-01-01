"""An invented club wants to restart its picture store. The answer depends on who uses what, and it never guesses."""
import json
import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="administrator")}))
from core import hours, planned
from api import app, connect
from features import restart
from core.inventory import resolve, snapshot

client = TestClient(app)
now = datetime.now(timezone.utc).replace(microsecond=0)
at = lambda h:(now+timedelta(hours=h)).isoformat()


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"},**({} if method != "GET" else {}))
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, code=200, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"]),code).get("ref")



def state():
    with connect() as db:
        found = snapshot(db,tenant)
    resolve(found)
    return found


def facts(ref, **fields):
    i = call("GET","/inventory")["item"][ref]
    save("item",ref=ref,name=i["name"],category=i["category"],fields=i["fields"] | fields)


# A Wednesday, so that the days of the week are the same in every run.
DAY = datetime(2027,3,3,tzinfo=timezone.utc)
clock = lambda hour,days=0:DAY+timedelta(days=days,hours=hour)
ask = lambda hour,ref=None,days=0,at=None:restart.look(state(),ref or store,at,clock(hour,days))
store = save("item",name="Picture store",category="Storage system"); vault = save("item",name="Copy vault",category="Virtual machine")
album = save("item",name="Album",category="Business service"); news = save("item",name="Club news",category="Business service"); lamp = save("item",name="Lamp",category="Host")
save("relation",subject=vault,name="runs on",target=store); save("relation",subject=album,name="depends on",target=vault)

# Nothing hangs on the lamp. A service itself is nothing that somebody restarts.
d = ask(20,lamp); assert (d["now"]["verdict"],d["services"],d["better"]) == ("yes",[],None) and "as far as recorded" in d["now"]["why"], d
call("GET","/restart/"+album,code=422); call("GET","/restart/"+store,code=404,by="far")

# Nobody said when the album is used: never a yes, now or later.
d = ask(20); assert d["now"]["verdict"] == "ask" and "Nobody said when Album is used" in d["now"]["why"] and d["better"] is None and [s["name"] for s in d["services"]] == ["Album"], d
assert [o["name"] for o in d["others"]] == ["Copy vault"] and (d["minutes"],d["known"]) == (15,False)

# It is used until 22:00. Then it fits, also exactly at the end.
facts(album,operating_times="Mon-Sun 08:00-22:00 (UTC)")
d = ask(20); assert d["now"]["verdict"] == "no" and "Album is in use until 2027-03-03T22:00Z" in d["now"]["why"] and d["better"]["at"] == clock(22) and d["better"]["verdict"] == "yes", d
assert ask(22)["now"]["verdict"] == "yes" and ask(20,at=clock(23))["chosen"]["verdict"] == "yes" and ask(20,at=clock(9,1))["chosen"]["verdict"] == "no"
# It has to be over before the first person comes.
assert ask(7.9)["now"]["verdict"] == "no"; facts(store,startup_seconds=120); d = ask(7.9); assert d["now"]["verdict"] == "yes" and (d["minutes"],d["known"]) == (2,True), d

# A second service that nobody described takes the yes away again, and it is named.
save("relation",subject=news,name="depends on",target=store); d = ask(23); assert d["now"]["verdict"] == "ask" and "Club news" in d["now"]["why"] and "Album" not in d["now"]["why"], d
facts(news,operating_times="Mon-Sun 10:00-23:30 (UTC)"); d = ask(20); assert "Album and Club news are in use" in d["now"]["why"] and d["better"]["at"] == clock(23.5), d

# What was agreed counts more than what is used.
facts(store,maintenance_window="Sun 03:00-05:00 (UTC)"); d = ask(23.7); assert d["now"]["verdict"] == "no" and "outside of the maintenance window" in d["now"]["why"] and d["better"]["at"] == clock(3,4), d
assert "inside the maintenance window" in ask(4,days=4)["now"]["why"]

# A planned outage says yes, for as long as it goes on. A called off one does not.
starts = now+timedelta(days=1); made = call("POST","/planned",dict(starts=starts.isoformat(),ends=(starts+timedelta(hours=2)).isoformat(),why="Replace a disk",items=[store]))
at_ = lambda h:restart.look(state(),store,starts+timedelta(hours=h),now)["chosen"]
assert "Replace a disk" in at_(1)["why"] and at_(1)["verdict"] == "yes" and "Replace a disk" not in at_(1.99)["why"]
call("POST",f"/planned/{made['record']}/stop",dict(revision=1)); assert "Replace a disk" not in at_(1)["why"]

# Everybody who sees the CI gets the answer. Only who keeps the records may plan.
seen, mine = call("GET","/restart/"+store,by="visitor"), call("GET","/restart/"+store)
assert seen["manager"] is False and mine["manager"] is True and seen["now"]["verdict"] == mine["now"]["verdict"] and "guides" not in seen and seen["tell"] == []
call("GET","/restart/"+store+"?at="+(now-timedelta(days=1)).isoformat().replace("+","%2B"),code=422); call("GET","/restart/"+store+"?at=2027-03-03T10:00",code=422)
print("restart ok")
