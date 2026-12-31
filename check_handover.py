"""An invented garden club passes tasks and duties on. Nobody gets one without a yes, and none is lost."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Vega="reviewer",Altair="reader").items()}))
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def item(name, category="Business service"):
    return call("POST","/inventory",dict(kind="item",name=name,category=category,reason="Checked",revision=call("GET","/inventory")["revision"]))["ref"]


def owner(who, ref):
    call("POST","/graph/records",dict(type="relationship",name="accountable for",source="directory:"+who,target="item:"+ref,evidence="Agreed",authority="Club",origin="declared"))


def mine(who, later=False):
    return {t["title"]:t for t in call("GET","/tasks",by=who)["tasks"] if t["mine"] and bool(t["later"]) == later}


def give(t, code=200, by="Robin", **v):
    return call("POST","/handover",dict(dict(task=t["key"],version=t["version"]),**v),code,by).get("id")


def answer(key, said, code=200, by="Kim", **v):
    call("POST","/handover/"+str(key),dict(answer=said,**v),code,by)


def care(ref, by="Robin"):
    return call("GET","/handover/item/"+ref,by=by)


def name_of(who):
    return next(c["name"] for c in call("GET","/handover/choices") if c["id"] == who)


def rest(ref, days=1):
    """A state whose day to look again has come is a task for the one who looks after the item."""
    due = str(date.today()+timedelta(days=30))
    call("POST","/inventory",dict(kind="item",action="life",ref=ref,life="dormant",until=due,party=robin,reason="Repair",revision=call("GET","/inventory")["revision"]))
    with connect() as db:
        db.execute("""INSERT INTO inventory_revision(tenant,kind,ref,body,actor) SELECT tenant,kind,ref,jsonb_set(body,'{life,until}',to_jsonb((CURRENT_DATE-%s)::text)),actor
            FROM inventory_revision WHERE tenant=%s AND ref=%s ORDER BY revision DESC LIMIT 1""",(days,tenant,ref))


robin, kim, vega, chair = (call("GET","/auth/me",by=n)["person"]["id"] for n in ("Robin","Kim","Vega","chair")); call("GET","/auth/me",by="Altair")
pump, water, shed = item("Pump","Host"), item("Watering plan"), item("Tool shed"); owner(robin,pump); owner(robin,water)
team = call("POST","/directory",dict(kind="group",name="Bed team",members=[kim,vega]))["id"]; helpers = call("POST","/directory",dict(kind="group",name="Helpers",purposes=["support"],level=1,members=[kim]))["id"]
rest(pump); t = mine("Robin")["Pump"]
offered = {c["name"] for c in call("GET","/handover/choices",by="Robin")}; assert {"Kim","Vega","Bed team"} <= offered and "Helpers" not in offered

# Until there is a yes, it stays with Robin, but out of the way.
give(t,403,"Altair",party=kim); give(t,409,"Kim",party=vega); give(t,422,party=robin); give(t,422,party=helpers); give(t,422,party=str(uuid4())); give(dict(t,version="0"),409,party=kim)
first = give(t,party=kim,note="You built it"); assert "Pump" not in mine("Robin") and mine("Robin",later=True)["Pump"]["passed"]["to"] == "Kim"
seen = mine("Kim")["Pump"]; assert seen["offer"]["by"] == "Robin" and seen["offer"]["note"] == "You built it" and not seen["passed"] and "Pump" not in mine("Vega")
give(t,409,"Kim",party=vega); give(mine("Robin",later=True)["Pump"],422,party=vega); answer(first,"yes",403,"Vega"); answer(first,"withdrawn",403,"Vega"); answer(first,"maybe",422)
answer(first,"no",note="On holiday"); assert "Pump" not in mine("Kim") and "On holiday" in mine("Robin")["Pump"]["refused"]; answer(first,"yes",409)
back = give(t,party=team); assert {"Pump"} <= set(mine("Kim")) & set(mine("Vega")); answer(back,"withdrawn",by="Robin"); assert "Pump" in mine("Robin") and "Pump" not in mine("Kim")
again = give(t,party=team); answer(again,"yes",by="Vega"); assert "Vega took it" in mine("Vega")["Pump"]["why"] and "Pump" not in mine("Robin") and "Pump" not in mine("Kim")
assert care(pump)["name"] == "Robin" and care(pump)["here"], "once is not for ever"

# No answer for a week brings it back. "I do not know" leaves it with those who decide.
rest(water); t = mine("Robin")["Watering plan"]
with connect() as db:
    db.execute("INSERT INTO handover(id,tenant,task,version,party,person,actor,recorded_at) VALUES (%s,%s,%s,%s,%s,%s,'Robin',now()-interval '8 days')",(uuid4(),tenant,t["key"],t["version"],kim,robin))
assert "did not answer" in mine("Robin")["Watering plan"]["refused"] and "Watering plan" not in mine("Kim")
give(t,note="Ask the board"); assert "Watering plan" not in mine("Robin") and "Ask the board" in mine("chair")["Watering plan"]["why"]

# From now on: the owner hands it over, and a yes changes the one place that says who looks after it.
rest(water,2); t = mine("Robin")["Watering plan"]; give(t,422,lasting=True); lasting = give(t,party=kim,lasting=True); assert mine("Kim")["Watering plan"]["offer"]["lasting"] and care(water)["name"] == "Robin"
answer(lasting,"yes"); assert care(water)["name"] == "Kim" and "Watering plan" in mine("Kim") and not care(water)["may_ask"] and care(water,"Kim")["may_ask"]
history = [r for r in call("GET","/graph/manage")["records"].values() if r["type"] == "relationship" and r["target"] == "item:"+water] if isinstance(call("GET","/graph/manage").get("records"),dict) else []
assert not history or sum(r["active"] for r in history) == 1

# An administrator asks once for several items. Robin may not give away what is not theirs.
assert care(shed)["name"] is None and care(shed)["fallback"] == "the administrators" and not care(shed)["may_ask"]
call("POST","/handover",dict(items=[shed],party=vega),403,"Robin"); call("POST","/handover",dict(items=[shed]),422); call("POST","/handover",dict(items=["gone"],party=vega),422); call("POST","/handover",dict(items=[shed],party=vega),403,"Altair")
key = call("POST","/handover",dict(items=[shed,pump],party=vega,note="You have the key"))["id"]; call("POST","/handover",dict(items=[shed],party=kim),409)
wish = mine("Vega")["Tool shed and Pump"]; assert wish["kind"] == "care" and wish["note"] == "You have the key" and care(shed)["waiting"][0]["to"] == "Vega" and care(shed)["name"] is None
give(wish,422,"Vega",party=kim); assert "Tool shed and Pump" in mine("Vega"), "the question itself stays with the one who was asked"
assert "Tool shed and Pump" not in mine("Robin"); answer(key,"yes",by="Vega"); assert care(shed)["name"] == care(pump)["name"] == "Vega" and "Tool shed and Pump" not in mine("Vega")
no = call("POST","/handover",dict(items=[shed],party=kim),by="Vega")["id"]; answer(no,"no"); assert care(shed)["name"] == "Vega" and care(shed)["waiting"] == []
# Who chooses themselves is not asked. It is saved with that one press, and no task is left behind.
hut = item("Garden hut"); assert next(c for c in call("GET","/handover/choices",by="chair") if c["id"] == chair)["me"] and sum(c["me"] for c in call("GET","/handover/choices",by="chair")) == 1
missing = lambda ref:[m["what"] for m in call("GET","/inventory/missing/"+ref,by="chair")]; assert "owner" in missing(hut)
wait = call("POST","/handover",dict(items=[hut],party=kim),by="chair"); assert not wait["yours"] and "owner" not in missing(hut) and care(hut)["waiting"][0]["to"] == "Kim" and care(hut,"Kim")["waiting"][0]["mine"] and not care(hut,"chair")["waiting"][0]["mine"]
answer(wait["id"],"withdrawn",by="chair"); assert "owner" in missing(hut)
assert call("POST","/handover",dict(items=[hut],party=chair),by="chair")["yours"]; assert care(hut,"chair")["name"] == name_of(chair) and care(hut)["waiting"] == [] and not any("Garden hut" in t for t in mine("chair")) and "owner" not in missing(hut)
call("GET","/handover/item/none",code=404)
print("PASS a task or a duty moves only with a yes, and until then nobody loses it")
