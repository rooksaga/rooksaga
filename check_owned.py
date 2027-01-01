"""An invented stargazing club buys, replaces and pays for things. Its items keep their history."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4


tenant, token = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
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


dome = save("place",name="Dome")
host = save("item",name="Dome host",category="Host",reason="Moves the dome",place=dome)
booking = save("item",name="Booking",category="Business service",reason="Members book the dome")
news = save("item",name="Newsletter",category="Business service",reason="Tells members what is on")
save("relation",subject=booking,name="depends on",target=host)
with connect() as db:
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
def on(days):
    return (today+timedelta(days=days)).isoformat()
vega = call("POST","/directory",dict(kind="user",name="Vega"))["id"]


def rows(kind, by="chair"):
    return {r["name"]:r for r in call("GET","/owned",by=by)[kind]}


def asset(name, code=200, by="chair", **v):
    return call("POST","/owned/assets",dict(name=name,kind="Computer")|v,code,by)


def contract(name, code=200, by="chair", **v):
    return call("POST","/owned/contracts",dict(name=name,provider="Pigeon Post",renews_on=on(60),renew_months=12)|v,code,by)


history, reach = call("GET","/inventory/history/item/"+host), call("GET","/inventory/impact/"+host)
# Only the name and kind are needed. A spare lamp has no item, and an item without a device is fine.
asset("Spare lamp",kind="Other",quantity=20)
assert call("GET","/owned/item/"+booking) == dict(devices=[],earlier=[],contracts=[])
old = asset("Small computer 2021",maker="Acme",serial="SN-1",supplier="Shop",amount=39900,currency="EUR",warranty_until=on(60),warranty_from="receipt",party=vega,place=dome)["record"]
# Who is responsible for it has a duty like every other, and its name is known where somebody writes about it.
with connect() as db:
    from core.duties import held, holders, holding
    from core.texts import words
    from core.written import called
    assert vega in holding(db,tenant)-holders(db,tenant) and held(db,tenant)[vega] == 1 and called(db,tenant)[tuple(words("Small computer 2021"))] == "Small computer 2021"
for person in ("Robin","Altair","elsewhere"):
    asset("Other",403,by=person) if person != "elsewhere" else None
    contract("Other",403,by=person) if person != "elsewhere" else None
call("POST",f"/owned/assets/{old}/use",dict(use=0,item=host,since=on(-400)),403,by="elsewhere")
for bad in (dict(amount=5),dict(currency="EUR"),dict(warranty_until=on(9)),dict(place="none"),dict(party=str(uuid4())),dict(part_of=str(uuid4())),dict(receipt="javascript:x"),dict(kind="Rocket"),dict(quantity=0),dict(amount=-1,currency="EUR")):
    asset("Bad",422,**bad)
# The device gets an item. It serves one at a time.
call("POST",f"/owned/assets/{old}/use",dict(use=0,item=host,since=on(-400)))
a = rows("assets")["Small computer 2021"]
assert a["state"] == "in use" and a["item"] == host and [s["name"] for s in a["services"]] == ["Booking"] and a["dates"] == [dict(what="Warranty ends",on=on(60))]
call("POST",f"/owned/assets/{old}/use",dict(use=0,item=booking,since=on(0)),409); call("POST",f"/owned/assets/{old}/use",dict(use=a["use"],item=host,since=on(0)),422)
call("POST",f"/owned/assets/{old}/use",dict(use=a["use"],item=None,since=on(-500)),422); call("POST",f"/owned/assets/{old}/use",dict(use=a["use"],item=None,since=on(1)),422)
# A reader learns that it exists, no price and no number, anywhere.
seen = rows("assets","Altair")["Small computer 2021"]
assert not {"serial","amount","currency","supplier","receipt","note","actor"} & set(seen) and seen["maker"] == "Acme" and seen["responsible"] == "Vega"
everything = json.dumps([call("GET",p,by="Altair") for p in ("/owned","/owned/item/"+host,"/inventory","/graph","/tasks","/overview")])
assert "SN-1" not in everything and "39900" not in everything and rows("assets","elsewhere") == {}
# The box of a CI on the map says which device it is, for everybody, and nothing else about the device.
box = lambda ref,by="Altair":(call("GET",f"/inventory/layers/{ref}?way=needs",by=by)["devices"],next(r["devices"] for l in call("GET","/inventory/landscape",by=by)["layers"] for r in l["rows"] if r["item"] == ref))
one = [dict(record=old,name="Small computer 2021",kind=next(a["kind"] for a in rows("assets").values() if a["record"] == old))]
assert box(host) == (one,one) and box(booking) == ([],[]), box(host)
assert next(r["devices"] for l in call("GET",f"/inventory/layers/{booking}?way=needs",by="Altair")["layers"] for r in l["rows"] if r["item"] == host) == one
import owned
behind = lambda state="in use",**v:owned.behind({"a":dict(type="asset",state=state,name="Box 1",kind="Storage",maker="Acme",called=None)|v},{"a":[dict(item=host)]})
said = lambda name:{host:[dict(record="a",name=name,kind="Storage")]}
assert behind(called="Dome 5") == said("Acme Dome 5") and behind(called="Dome 5",maker="") == said("Dome 5") and behind() == said("Box 1") and behind("retired") == {}
assert owned.behind({"a":dict(type="asset",state="spare",name="Box 1",kind="Storage",maker="",called=None)},{"a":[dict(item=host),dict(item=None)]}) == {}
# The same number asks, and does not merge.
assert "already" in asset("Small computer 2026",409,serial="sn-1")["detail"]
twin = asset("Twin",serial="sn-1",two_devices=True)["record"]
# Parts, without a circle.
disk = asset("Disk 1",kind="Part",part_of=old)["record"]
# Something can be in use without standing behind a CI, such as a part of another device.
assert call("GET","/owned")["assets"] and asset("Fan",kind="Part",part_of=old,state="in use")["record"] and next(x for x in call("GET","/owned")["assets"] if x["name"] == "Fan")["state"] == "in use"
body = {k:v for k,v in rows("assets")["Small computer 2021"].items() if k in ("name","kind","maker","serial","amount","currency","warranty_until","warranty_from","party","place","state")}
call("POST","/owned/assets",dict(body,record=old,revision=a["revision"],part_of=disk),422)
call("POST","/owned/assets",dict(body,record=old,revision=a["revision"],state="disposed"),422)
call("POST","/owned/assets",dict(body,record=old,revision=1),409)

# Replace: the new one takes over, the old one is retired, the item is not touched.
new = asset("Small computer 2026",serial="SN-2")["record"]
swap = dict(revision=a["revision"],use=a["use"],by=new,by_revision=1,since=on(-1))
call("POST",f"/owned/assets/{old}/replace",swap|dict(by=old,by_revision=a["revision"]),422); call("POST",f"/owned/assets/{old}/replace",swap,403,by="Robin")
call("POST",f"/owned/assets/{old}/replace",swap); call("POST",f"/owned/assets/{old}/replace",swap,409)
now = rows("assets")
assert (now["Small computer 2021"]["state"],now["Small computer 2021"]["item"],now["Small computer 2026"]["item"]) == ("retired",None,host)
behind = call("GET","/owned/item/"+host)
assert [d["name"] for d in behind["devices"]] == ["Small computer 2026"] and behind["earlier"][0]["name"] == "Small computer 2021" and behind["earlier"][0]["until"] == on(-1)
assert call("GET","/inventory/history/item/"+host) == history and call("GET","/inventory/impact/"+host) == reach

# The mail contract: last day to cancel, yearly cost, both services.
pays = [dict(kind="item",ref=booking),dict(kind="item",ref=news)]
mail = contract("Mailboxes",notice_days=30,amount=1000,currency="EUR",period=1,pays_for=pays,party=vega,lines=[dict(name="Mailbox",quantity=5)],customer="C-77",payment="club card",usage_based=True)["record"]
c = rows("contracts")["Mailboxes"]
assert c["cancel_by"] == on(30) and c["cost"] == dict(year=12000,month=1000,currency="EUR") and [s["name"] for s in c["services"]] == ["Booking","Newsletter"] and not c["idle"]
contract("Yearly",amount=12000,currency="EUR",period=12); contract("Other money",amount=5000,currency="DKK",period=3); contract("Domain",amount=3000,currency="EUR",period=36)
now = rows("contracts")
assert now["Yearly"]["cost"] == c["cost"] and now["Other money"]["cost"] == dict(year=20000,month=1667,currency="DKK") and now["Domain"]["cost"]["year"] == 1000 and now["Yearly"]["idle"] is False
seen = rows("contracts","Altair")["Mailboxes"]
assert not {"amount","cost","currency","period","usage_based","lines","customer","contact","number","support","payment","payment_ends","document","note","actor"} & set(seen) and seen["cancel_by"] == on(30)
paid = call("GET","/owned/item/"+booking)["contracts"][0]
assert paid["cost"]["year"] == 12000 and paid["shared"] and call("GET","/owned/item/"+booking,by="Altair")["contracts"][0]["cost"] is None
for bad in (dict(renews_on=None),dict(renew_months=None),dict(renew_months=5),dict(start=on(5),end=on(1)),dict(pays_for=[dict(kind="item",ref="none")]),dict(website="http://x"),dict(amount=5)):
    contract("Bad",422,**bad)
# Due within a month: a task for the responsible person. A passed day stays visible until someone decides.
def task(name):
    return next((t for t in call("GET","/tasks")["tasks"] if t["kind"] == "owned" and t["title"] == name),None)
assert task("Mailboxes")["for"] == "Vega" and "Last day to cancel" in task("Mailboxes")["ask"] and task("Mailboxes")["services"] == 2 and task("Yearly") is None
late = contract("Late",notice_days=90)["record"]
assert rows("contracts")["Late"]["cancel_by"] == on(-30) and task("Late")["overdue"]
call("POST",f"/owned/contracts/{late}/keep",dict(revision=1),403,by="Altair"); call("POST",f"/owned/contracts/{late}/keep",dict(revision=1)); call("POST",f"/owned/contracts/{late}/keep",dict(revision=1),409)
assert date.fromisoformat(rows("contracts")["Late"]["renews_on"]).year == date.fromisoformat(on(60)).year+1 and task("Late") is None
# Every month: it can be cancelled any month. Nobody is asked, not even after its day, and the day moves by itself.
for name,n in (("Monthly soon",3),("Monthly before",-40)):
    contract(name,renews_on=on(n),renew_months=1)
    row = rows("contracts")[name]
    assert task(name) is None and row["cancel_by"] is None and row["goes_on"] == "" and [d["what"] for d in row["dates"]] == ["Renews by itself"] and 0 <= (date.fromisoformat(row["dates"][0]["on"])-date.fromisoformat(on(0))).days <= 31, row
# The task says how it ends, and carries the answer. One without a renewal to move does not offer it.
contract("Rent",renews_on=on(9),renewal="by hand"); contract("Short",renews_on=on(9),renewal="prepaid",renew_months=None); contract("Gone",renewal="none",renews_on=None,renew_months=None,end=on(4))
assert task("Mailboxes")["goes_on"] == "Keep it for another year" and "Keep it, or cancel it with" in task("Mailboxes")["ask"]
assert rows("contracts")["Mailboxes"]["goes_on"] == "Keep it for another year" and rows("contracts")["Yearly"]["goes_on"] == ""
assert task("Rent")["goes_on"] == "It is renewed for another year" and task("Short")["goes_on"] == task("Gone")["goes_on"] == "" and "set it to ended" in task("Gone")["ask"]
call("POST","/owned/contracts/"+task("Rent")["record"]+"/keep",dict(revision=task("Rent")["revision"])); assert task("Rent") is None
assert "goes_on" not in rows("contracts","Altair")["Mailboxes"] or not rows("contracts","Altair")["Mailboxes"]["goes_on"]
from owned import later, renews
assert [renews(dict(renewal="automatic",renew_months=m,renews_on="2026-01-31"),t) for m,t in ((1,date(2026,2,10)),(1,date(2026,3,1)),(1,date(2026,1,31)),(12,date(2026,3,1)))] == [date(2026,2,28),date(2026,3,31),date(2026,1,31),date(2026,1,31)]
assert later(date(2026,1,31),1) == date(2026,2,28) and later(date(2027,12,5),1) == date(2028,1,5) and later(date(2028,2,29),12) == date(2029,2,28)
# The map: every contract that pays for a CI, on each box, with what needs somebody first. No price, and the end of a payment method only for administrators.
def centre(ref, by="chair"):
    return {c["name"]:c for c in call("GET",f"/inventory/layers/{ref}?way=needs",by=by)["contracts"]}
def elsewhere(ref, by="chair"):
    return next([(c["name"],c["due"]) for c in r["contracts"]] for l in call("GET","/inventory/landscape",by=by)["layers"] for r in l["rows"] if r["item"] == ref)
assert centre(booking)["Mailboxes"] == dict(record=mail,name="Mailboxes",provider="Pigeon Post",what="Last day to cancel",on=on(30),days=30,due="soon") and elsewhere(news) == [("Mailboxes","soon")], centre(booking)
far = contract("Far away",renewal="by hand",renews_on=on(31),pays_for=[pays[0]])["record"]
assert centre(booking,"Altair")["Far away"]["due"] == "" and list(centre(booking)) == ["Mailboxes","Far away"] and elsewhere(booking,"Altair") == [("Mailboxes","soon"),("Far away","")]
card = contract("Card",renews_on=on(200),payment_ends=on(5),pays_for=[dict(kind="asset",ref=call("GET","/owned/item/"+host)["devices"][0]["record"])])["record"]
assert centre(host)["Card"]["what"] == "Payment method ends" and elsewhere(host) == [("Card","soon")] and centre(host,"Altair")["Card"]["what"] == "Last day to cancel" and elsewhere(host,"Altair") == [("Card","")]
assert next(r["contracts"] for l in call("GET",f"/inventory/layers/{booking}?way=needs",by="chair")["layers"] for r in l["rows"] if r["item"] == host)[0]["name"] == "Card"
call("GET",f"/inventory/layers/{host}?way=needs",None,404,by="elsewhere")
then, base = date(2030,5,10), dict(type="contract",state="active",name="Plan",provider="Pigeon Post",end=None,payment_ends=None,renewal="automatic",renews_on=None,notice_days=0,pays_for=[dict(kind="item",ref="x")])
said = lambda **v:[(c["what"],c["days"],c["due"]) for c in owned.paid({"c":base|v},{},then,True).get("x",[])]
assert said() == [("",None,"")] and said(state="ended") == [] and said(end="2030-05-09") == [("Contract ends",-1,"passed")] and said(end="2030-05-10") == [("Contract ends",0,"soon")]
assert said(end="2030-06-09") == [("Contract ends",30,"soon")] and said(end="2030-06-10") == [("Contract ends",31,"")]
# A renewal that comes by itself never warns, before its day or after it. The day to cancel before it does, until it has passed.
assert said(renews_on="2030-05-20",notice_days=30) == [("Renews by itself",10,"")] and said(renews_on="2030-05-01") == [("",None,"")] and said(renews_on="2030-06-05",notice_days=10) == [("Last day to cancel",16,"soon")]
assert said(renewal="by hand",renews_on="2030-05-01") == [("Must be renewed",-9,"passed")] and owned.paid({"c":base|dict(pays_for=[dict(kind="asset",ref="a")])},{},then,True) == {}
# Retired services leave a contract that pays for nothing. It can still be saved.
for key,name in ((news,"Newsletter"),(booking,"Booking")):
    save("item",ref=key,action="life",life="retired",anyway=True,reason="Club decision")
c = rows("contracts")["Mailboxes"]
assert c["idle"] and c["services"] == []
contract("Mailboxes",record=mail,revision=c["revision"],pays_for=pays,state="ended"); assert task("Mailboxes") is None
with connect() as db:
    db.execute("""INSERT INTO owned_revision(tenant,record,kind,revision,body,actor,recorded_at)
        SELECT tenant,record,kind,revision+1,body,actor,now()-interval '400 days' FROM owned_revision WHERE record=(SELECT record FROM owned_revision WHERE tenant=%s AND body->>'name'='Domain')""",(tenant,))
assert "Not confirmed for a year" in task("Domain")["ask"]

# Updates from the maker. A date needs the page it comes from, and "not known" is never fine and never a warning.
page = "https://maker.invalid/support"
def shelf(name):
    return rows("assets")[name]
night = save("item",name="Night log",category="Technical service",reason="Notes of the night",place="")
box = asset("Star shelf",kind="Storage",maker="Acme",model="Box 9")["record"]
assert shelf("Star shelf")["updates"] == "" and shelf("Star shelf")["updates_checked"] is None and not shelf("Star shelf")["dates"]
for bad in (dict(updates="full",updates_until=on(60)),dict(updates_until=on(60),updates_from=page),dict(updates="maybe"),dict(updates="full",updates_from="http://maker.invalid")):
    asset("Star shelf",422,record=box,revision=1,**bad)
call("POST",f"/owned/assets/{box}/checked",dict(revision=1),422)
asset("Star shelf",record=box,revision=1,kind="Storage",updates="security",updates_until=on(20),updates_from=page)
now = shelf("Star shelf"); assert now["updates_checked"] == today.isoformat() and [(d["what"],d["on"]) for d in now["dates"]] == [("Security updates end",on(20))]
assert rows("assets","Altair")["Star shelf"]["updates_from"] == page
call("POST",f"/owned/assets/{box}/use",dict(use=0,item=night,since=today.isoformat()))
from owned import due
def says():
    with connect() as db:
        return {w["name"]:w for w in due(db,tenant,today)}.get("Star shelf")
assert says()["what"] == "Security updates end" and [s["name"] for s in says()["services"]] == ["Night log"]
assert call("GET","/owned/item/"+night)["devices"][0]["updates"] == "security"
# Nobody looked for a year: a question. Another change to the record does not answer it, a look does.
revision = shelf("Star shelf")["revision"]
asset("Star shelf",record=box,revision=revision,kind="Storage",state="in use",updates="full",updates_from=page)
with connect() as db:
    db.execute("""INSERT INTO owned_revision(tenant,record,kind,revision,body,actor) SELECT tenant,record,kind,revision+1,
        body||jsonb_build_object('updates_checked',(CURRENT_DATE-400)::text),actor FROM owned_revision WHERE tenant=%s AND record=%s ORDER BY revision DESC LIMIT 1""",(tenant,box))
assert "not checked for a year" in says()["what"]
asset("Star shelf",record=box,revision=revision+2,kind="Storage",state="in use",updates="full",updates_from=page,note="Moved"); assert "not checked for a year" in says()["what"]
call("POST",f"/owned/assets/{box}/checked",dict(revision=revision+3)); assert says() is None and shelf("Star shelf")["updates_checked"] == today.isoformat()
call("POST",f"/owned/assets/{box}/checked",dict(revision=1),409); call("POST",f"/owned/assets/{box}/checked",dict(revision=revision+4),403,"Robin")
# Records from before these fields still open and can be replaced.
with connect() as db:
    db.execute("""INSERT INTO owned_revision(tenant,record,kind,revision,body,actor) SELECT tenant,record,kind,revision+1,
        body-'updates'-'updates_until'-'updates_from'-'updates_checked',actor FROM owned_revision WHERE tenant=%s AND record=%s ORDER BY revision DESC LIMIT 1""",(tenant,box))
assert shelf("Star shelf")["updates"] == ""; call("POST",f"/owned/assets/{box}/use",dict(use=shelf("Star shelf")["use"],item=None,since=today.isoformat()))
# Devices one can touch and that no asset stands behind, all in one step. A place, a service and a virtual machine are none.
switch = save("item",name="Dome switch",category="Network device",reason="Connects the dome",fields=dict(maker="Acme",model="S 8")); save("item",name="Night machine",category="Virtual machine",reason="Records the night")
gone = save("item",name="Old box",category="Host",reason="Was here"); save("item",ref=gone,action="life",life="retired",reason="Gone")
call("GET","/owned/suggested",code=403,by="Robin"); open_ = {x["name"]:x for x in call("GET","/owned/suggested")["assets"]}
assert open_["Dome switch"] == dict(item=switch,name="Dome switch",kind="Network device",maker="Acme",model="S 8",place="") and not {"Night machine","Old box","Booking"} & set(open_), open_
call("POST","/owned/suggested",dict(items=[switch]),403,"Robin"); call("POST","/owned/suggested",dict(items=[switch,switch]),409); call("POST","/owned/suggested",dict(items=[gone]),409)
assert call("POST","/owned/suggested",dict(items=[switch])) == dict(added=1); made = rows("assets")["Dome switch"]
assert made["item"] == switch and made["state"] == "in use" and made["maker"] == "Acme" and call("GET","/owned/item/"+switch)["devices"][0]["name"] == "Dome switch"
assert "Dome switch" not in {x["name"] for x in call("GET","/owned/suggested")["assets"]}; call("POST","/owned/suggested",dict(items=[switch]),409)
# A device gets its CI in one step. Both are saved, or nothing.
from owned import CLASS_OF, KINDS
assert set(CLASS_OF) == set(KINDS)-{"Other"} and set(CLASS_OF.values()) <= set(call("GET","/inventory")["class"])
card = asset("Picture card",kind="Part")["record"]
fresh = dict(use=0,name="Picture unit",category="Hardware component",purpose="Draws the sky on the big screen",since=on(0))
count = lambda: len(call("GET","/inventory")["item"])
had = count()
call("POST",f"/owned/assets/{card}/item",fresh,403,by="Robin"); call("POST",f"/owned/assets/{uuid4()}/item",fresh,404); call("POST",f"/owned/assets/{card}/item",fresh|dict(use=7),409)
for bad in (dict(since=on(1)),dict(category="nonsense"),dict(purpose=" "),dict(place="none")):
    call("POST",f"/owned/assets/{card}/item",fresh|bad,422)
assert count() == had and rows("assets")["Picture card"]["item"] is None
made = call("POST",f"/owned/assets/{card}/item",fresh)["item"]
assert count() == had+1 and rows("assets")["Picture card"]["item"] == made and rows("assets")["Picture card"]["state"] == "in use" and call("GET","/owned/item/"+made)["devices"][0]["name"] == "Picture card"
call("POST",f"/owned/assets/{card}/item",fresh|dict(use=rows("assets")["Picture card"]["use"],name="Second"),422)
call("POST",f"/owned/assets/{asset('Other card',kind='Part')['record']}/item",fresh|dict(name="picture  UNIT"),409); assert count() == had+1
print("PASS devices change, items stay, and nothing ends unnoticed")
