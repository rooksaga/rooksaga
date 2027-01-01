"""An invented star club compares the mailboxes, licences and prepaid credit it pays for with what it uses."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Altair="reader").items()}))
import used
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"
with connect() as db:
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
ago = lambda n:today-timedelta(days=n)

# The end of a balance: average use, a payment in between is no use, and a week is needed.
assert used.lasts([(ago(10),1000),(ago(0),500)]) == today+timedelta(days=10) and used.lasts([(ago(6),1000),(ago(0),500)]) is None
assert used.lasts([(ago(20),500),(ago(10),0),(ago(9),2000),(ago(0),1550)]) == today+timedelta(days=1550*19//950) and used.lasts([(ago(9),5),(ago(0),5)]) is None and used.lasts([(ago(1),5)]) is None


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def contract(name, code=200, **v):
    return call("POST","/owned/contracts",dict(name=name,provider="Pigeon Post",renewal="none")|v,code).get("record")


def seen(name, by="chair"):
    return next(c for c in call("GET","/owned",by=by)["contracts"] if c["name"] == name)


def line(name="Mailboxes"):
    return seen(name)["usage"]["lines"][0]


def seat(ref, code=200, kind="party", by="chair", text="Mailbox", **v):
    call("POST",f"/owned/contracts/{mail}/seat",dict(line=text,kind=kind,ref=ref)|v,code,by)


def reading(record, kind, value, code=200, on=today, by="chair", **v):
    call("POST",f"/owned/contracts/{record}/reading",dict(kind=kind,value=value,on=str(on))|v,code,by)


def task(name):
    return next((t["ask"] for t in call("GET","/tasks")["tasks"] if t["kind"] == "owned" and t["title"] == name),None)


people = [call("POST","/directory",dict(kind="user",name=n))["id"] for n in ("Vega","Deneb","Mira")]
printer = call("POST","/inventory",dict(kind="item",name="Printer",category="Host",reason="Prints maps",revision=call("GET","/inventory")["revision"]))["ref"]
mail = contract("Mailboxes",lines=[dict(name="Mailbox",quantity=3)])
# Nobody counted: that is unknown, not unused.
assert (line()["used"],line()["free"],line()["over"]) == (None,None,0) and task("Mailboxes") is None
seat(people[0],403,by="Altair"); seat("nobody",422); seat(people[0],422,text="Pigeon"); seat("nothing",422,kind="item"); seat(people[0],409,active=False)
seat(people[0],text="  mailbox "); seat(people[0],409); seat(printer,kind="item")
assert (line()["used"],line()["free"]) == (2,1) and [w["name"] for w in line()["who"]] == ["Printer","Vega"]
# A reader learns that the contract exists, not who has a place and not what it costs.
plain = seen("Mailboxes",by="Altair"); assert not {"usage","lines","counts","cost"} & set(plain)
seat(people[1]); seat(people[2]); assert line()["over"] == 1 and "4 in use, 3 paid" in task("Mailboxes")
seat(people[2],active=False); assert (line()["over"],line()["free"]) == (0,0) and task("Mailboxes") is None
# Somebody leaves and still has a place.
vega = next(e for e in call("GET","/knowledge/articles")["directory"].values() if e["id"] == people[0])
call("POST","/directory",dict(id=people[0],revision=vega["revision"],kind="user",name="Vega",active=False)); assert "Vega has a place" in task("Mailboxes"); seat(people[0],active=False); assert task("Mailboxes") is None
# A number read later counts more than old notes. Without a change for 90 days the page asks whether it is needed.
with connect() as db:
    db.execute("INSERT INTO seat(tenant,contract,line,kind,ref,active,actor,recorded_at) VALUES (%s,%s,'phone','item',%s,true,'chair',now()-interval '100 days')",(tenant,mail,printer))
assert seen("Mailboxes")["usage"]["lost"] == 1
contract("Mailboxes",record=mail,revision=1,lines=[dict(name="Mailbox",quantity=3),dict(name="Phone",quantity=2)])
phone = lambda:seen("Mailboxes")["usage"]["lines"][1]; assert phone()["idle"] and phone()["free"] == 1 and seen("Mailboxes")["usage"]["lost"] == 0
reading(mail,"used",2,line="Phone"); assert phone()["used"] == 2 and not phone()["idle"]; reading(mail,"used",1,422,line="Fax"); reading(mail,"used",1,422,line="Phone",on=today+timedelta(days=2)); reading(mail,"used",1,403,line="Phone",by="Altair")

# Prepaid credit: a balance, an estimate and one task when it gets short.
credit = contract("Credit",renewal="prepaid",amount=5000,currency="EUR"); reading(mail,"balance",100,422)
reading(credit,"balance",5000,on=ago(20)); assert seen("Credit")["usage"]["balance"]["until"] is None and task("Credit") is None
reading(credit,"balance",1000); b = seen("Credit")["usage"]["balance"]; assert b["amount"] == 1000 and b["until"] == str(today+timedelta(days=5)) and "may run out" in task("Credit")
reading(credit,"balance",9000); assert task("Credit") is None

# Our own AI calls, exactly as on the Usage page.
ai = contract("Model calls",counts="ai",usage_based=True); assert seen("Model calls")["usage"]["ai"]["calls"] == 0 and seen("Credit")["usage"]["ai"] is None
from core import usage
from types import SimpleNamespace
with connect() as db:
    for charge,state in (("0.0123","confirmed"),("0.0077","confirmed"),(None,"unknown")):
        db.execute(usage.INSERT,dict(tenant=tenant,request_id=uuid4(),actor="chair",feature="sample",integration="openrouter",provider="x",model="m",provider_request_id=None,status="succeeded",
                                     input_tokens=1,output_tokens=1,currency="USD" if charge else None,charge=charge,charge_state=state))
mine, page = seen("Model calls")["usage"]["ai"], call("GET","/usage?integration=openrouter")
assert mine["calls"] == page["totals"]["calls"] == 3 and mine["money"][0]["amount"] == page["money"][0]["amount"] and mine["unknown"] == 1
contract("Wrong",422,counts="everything")

# The app reads the balance after a click, then once a day. A number by hand ends that, and a refusal changes nothing.
from decimal import Decimal
from unittest.mock import patch
import httpx
from apps import openrouter
def ask(record, code=200, by="chair"):
    return call("POST",f"/owned/contracts/{record}/balance",{},code,by)
credits = lambda **v:patch.object(openrouter,"request",return_value=dict(data=v))
with credits(total_credits=Decimal("20"),total_usage=Decimal("7.509")): assert openrouter.balance() == 1249
with credits(total_credits=5,total_usage=9): assert openrouter.balance() == 0
with credits(total_credits=5): assert openrouter.balance() is None
paid = contract("Star words",counts="ai",usage_based=True,amount=2000,currency="USD"); ask(paid,403,"Altair"); ask(paid,409)
with patch.object(used,"app_ready",return_value=True):
    ask(credit,422)
    refused = httpx.HTTPStatusError("no",request=httpx.Request("GET","https://x.invalid"),response=httpx.Response(403))
    with patch.object(openrouter,"balance",side_effect=refused): assert "management key" in ask(paid,409)["detail"] and used.tick(connect) == 0
    assert seen("Star words")["usage"]["balance"] is None
    with patch.object(openrouter,"balance",return_value=1249) as reads:
        assert ask(paid)["amount"] == 1249 and seen("Star words")["usage"]["balance"]["daily"] and used.tick(connect) == 0 and reads.call_count == 1
        with connect() as db: db.execute("INSERT INTO contract_reading(tenant,contract,kind,value,read_on,actor) VALUES (%s,%s,'balance',1300,%s,%s)",(tenant,paid,ago(8),used.BY_APP))
        # What could not be kept stays due, or nobody would hear that it fails.
        with patch.object(used,"keep_balance",side_effect=RuntimeError):
            for _ in range(2):
                try: used.tick(connect)
                except RuntimeError: continue
                raise AssertionError("it looks as if it worked")
        assert used.tick(connect) == 1 and used.tick(connect) == 0 and reads.call_count == 4
    b = seen("Star words")["usage"]["balance"]; assert (b["amount"],b["on"],b["daily"]) == (1249,str(today),True) and b["until"]
    reading(paid,"balance",1000); used.tried.clear(); assert not seen("Star words")["usage"]["balance"]["daily"]
    with patch.object(openrouter,"balance",side_effect=AssertionError("asked again")): assert used.tick(connect) == 0
print("PASS paid and used are compared, unknown stays unknown, and only what matters becomes a task")
