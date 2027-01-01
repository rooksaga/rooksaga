"""An invented club: who owns something sees what it costs. Everybody else, and also a knowledge steward, does not."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4


tenant, token = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in dict(chair="administrator",**{n:"reader" for n in ("Vega","Lyra","Rigel","Altair","Mira","Keeper","Juno")}).items()}
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(accounts))
from fastapi.testclient import TestClient
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,token),json=body)
    assert r.status_code == code, (path,r.status_code,r.text)
    return r.json()


def save(kind, **values):
    return call("POST","/inventory",dict(revision=call("GET","/inventory")["revision"],kind=kind,reason=values.pop("reason","Checked"),**values)).get("ref")


names = ("Vega","Lyra","Rigel","Altair","Mira","Keeper","Juno")
person = {n:call("POST","/directory",dict(kind="user",name=n))["id"] for n in names}
with connect() as db:
    for n in names[:-1]:
        db.execute("INSERT INTO account_link(tenant,account,name,person,state,actor) VALUES (%s,%s,%s,%s,'linked','chair')",(tenant,n,n,person[n]))
    today = str(db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"])


def entries():
    from core.articles import directory
    with connect() as db:
        return directory(db,tenant)


def group(name, purpose, members, code=200, by="chair", ref=None):
    before = entries()[ref] if ref else {}
    return call("POST","/directory",dict(kind="group",name=name,purposes=[purpose],members=[person[m] for m in members]) | (dict(id=ref,revision=before["revision"]) if ref else {}),code,by).get("id")


def own(item, party):
    call("POST","/graph/records",dict(type="relationship",name="accountable for",source="directory:"+party,target="item:"+item,evidence="Agreed",authority="Club meeting",origin="declared"))


def seen(by):
    """What this person sees of each price, on the list and on the pages of the CIs."""
    d = call("GET","/owned",by=by)
    said = json.dumps(d); assert by == "chair" or not any(w in said for w in ("SER-","RECEIPT","club card","Quiet note")), by
    return {r["name"] for r in d["assets"]+d["contracts"] if r.get("amount") is not None}


nights = save("item",name="Star nights",category="Business service",reason="Evenings for visitors")
dome, shed = (save("item",name=n,category="Host",reason="Works") for n in ("Dome host","Shed host"))
for host in (dome,shed):
    save("relation",subject=nights,name="depends on",target=host)
crew = group("Night crew","ownership",["Vega","Lyra"])
own(nights,crew); own(shed,person["Rigel"])


def asset(name, item):
    a = call("POST","/owned/assets",dict(name=name,kind="Computer",amount=50000,currency="EUR",serial="SER-"+name,receipt="https://example.org/RECEIPT",note="Quiet note"))["record"]
    call("POST",f"/owned/assets/{a}/use",dict(use=0,item=item,since=today)); return a


asset("Dome box",dome); asset("Shed box",shed)
def contract(name, **v):
    return call("POST","/owned/contracts",dict(name=name,provider="Pigeon Post",renewal="none",amount=1200,currency="EUR",period=12,payment="club card",note="Quiet note") | v)["record"]


contract("Tickets",pays_for=[dict(kind="item",ref=nights)]); contract("Shed care",pays_for=[dict(kind="item",ref=shed)]); contract("Insurance",party=person["Altair"])
everything = {"Dome box","Shed box","Tickets","Shed care","Insurance"}
assert seen("chair") == everything
# The service is paid by it, or needs it. The shed has an owner of its own, so the crew does not see its price.
assert seen("Vega") == seen("Lyra") == {"Dome box","Tickets"}, (seen("Vega"),seen("Lyra"))
assert seen("Rigel") == {"Shed box","Shed care"} and seen("Altair") == {"Insurance"} and seen("Mira") == set(), (seen("Rigel"),seen("Altair"),seen("Mira"))
row = next(c for c in call("GET","/owned",by="Vega")["contracts"] if c["name"] == "Tickets"); assert row["cost"]["year"] == 1200 and "usage" not in row and "payment" not in row
on_page = lambda item,by:{c["name"]:c["cost"] and c["cost"]["year"] for c in call("GET","/owned/item/"+item,by=by)["contracts"]}
assert on_page(nights,"Vega") == {"Tickets":1200} and on_page(nights,"Rigel") == {"Tickets":None} and on_page(shed,"Vega") == {"Shed care":None}
# A steward keeps the knowledge and owns nothing.
call("POST","/knowledge/scopes",dict(service=nights,steward=person["Mira"]),by="chair"); assert seen("Mira") == set()

# Who only manages people cannot open this door: not the group, not its members, not a sign-in to one of them.
group("List keepers","people",["Keeper"]); entry = {e["name"]:e for e in entries().values()}
group("Night crew","ownership",["Vega","Lyra","Keeper"],403,"Keeper",crew)
call("POST","/directory",dict(id=person["Rigel"],revision=entry["Rigel"]["revision"],kind="user",name="Keeper two"),403,"Keeper")
call("POST","/directory",dict(id=person["Juno"],revision=entry["Juno"]["revision"],kind="user",name="Juno M"),by="Keeper")
assert seen("Keeper") == set()
# Who leaves the group does not see it any more, from the next look on.
group("Night crew","ownership",["Lyra"],ref=crew); assert seen("Vega") == set() and seen("Lyra") == {"Dome box","Tickets"}
print("Prices verified.")
