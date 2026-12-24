"""An invented observatory has a support contract for its telescope mount. Who may call is known before something fails."""
import json
import os
from datetime import date, timedelta
from uuid import uuid4


tenant, token = uuid4().hex, uuid4().hex
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in dict(chair="administrator",Vega="reader",Altair="reader").items()}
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


scope = save("item",name="Mount controller",category="Host",reason="Turns the telescope")
other = save("item",name="Coffee corner",category="Host",reason="Keeps visitors awake")
people = {}
for name in ("Vega","Lyra"):
    people[name] = call("POST","/directory",dict(kind="user",name=name))["id"]
people["Night team"] = call("POST","/directory",dict(kind="group",name="Night team",members=[people["Vega"]]))["id"]
with connect() as db:
    # The account Vega is the person Vega. The page does this under People.
    db.execute("INSERT INTO account_link(tenant,account,name,person,state,actor) VALUES (%s,'Vega','Vega',%s,'linked','chair')",(tenant,people["Vega"]))
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
mount = call("POST","/owned/assets",dict(name="Mount M2",kind="Computer",serial="S-1"))["record"]
call("POST",f"/owned/assets/{mount}/use",dict(use=0,item=scope,since=str(today)))


def rows(by="chair"):
    return {r["name"]:r for r in call("GET","/owned",by=by)["contracts"]}


def contract(code=200, **v):
    return call("POST","/owned/contracts",dict(name="Mount care",provider="Polar Optics",kind="support",renewal="none") | v,code)


help_ = dict(channels=[dict(how="phone",address="+1 555 0100",when="Only if the dome cannot close, day and night"),dict(how="portal",address="https://help.example.org",when="Everything else")],
             may_contact=[people["Night team"],people["Lyra"]],ask_for="Serial number and the log of the last hour",promise="sla",hours="Monday to Friday, 8 to 17",
             times=[dict(priority="Dome open",answer="30 minutes",repair="8 working hours"),dict(priority="",answer="1 working day",repair="")])
made = contract(support=help_,number="A-7",customer="C-77",amount=90000,currency="EUR",period=12,pays_for=[dict(kind="asset",ref=mount)],lines=[dict(name="Gold support",quantity=1,sku="GS-24")])
c = rows()["Mount care"]
assert c["support"] == help_ and c["lines"] == [dict(name="Gold support",quantity=1,sku="GS-24")] and (c["kind"],c["number"]) == ("support","A-7"), c
# Saved again just as it is, nothing changes. A renewal belongs to every type.
fields = lambda c:{k:c[k] for k in ("name","provider","kind","support","number","customer","amount","currency","period","pays_for","lines","renewal")}
contract(record=made["record"],revision=1,**{k:v for k,v in fields(c).items() if k not in ("name","provider","kind","renewal")})
assert fields(rows()["Mount care"]) == fields(c)
contract(name="Renews",support=help_,renewal="automatic",renews_on=str(today+timedelta(days=90)),renew_months=12,notice_days=30)
assert rows()["Renews"]["cancel_by"] == str(today+timedelta(days=60))

# Each rule says what is missing.
def refused(word, **v):
    said = str(contract(422,name="Bad",**v)["detail"])
    assert word in said, (word,said)


refused("needs a way to contact"); refused("needs a way to contact",support=dict(help_,channels=[]))
refused("not a phone number",support=dict(help_,channels=[dict(how="phone",address="call us")]))
refused("not an email address",support=dict(help_,channels=[dict(how="email",address="help at example")]))
refused("with https",support=dict(help_,channels=[dict(how="portal",address="http://help.example.org")]))
refused("agreed times",support=dict(help_,times=[])); refused("belong to an SLA",support=dict(help_,promise="best effort"))
refused("is not a time",support=dict(help_,times=[dict(answer="soon")])); refused("Say the time",support=dict(help_,times=[dict(priority="High")]))
refused("not under People",support=dict(help_,may_contact=["Orion"]))
assert "Bad" not in rows()
# A subscription can include support, and a plain contract asks for nothing.
contract(name="Sky maps",kind="licence",support=dict(channels=[dict(how="forum",address="https://forum.example.org")]),lines=[dict(name="Seat",quantity=3,sku="SM-3")])
contract(name="Heating",kind="other"); assert rows()["Heating"]["helps"] is None and rows()["Sky maps"]["helps"]["channels"][0]["how"] == "forum"

# Who may contact sees how, and the numbers. Everybody else sees who that is. Nobody but administrators sees the price.
def closed(row):
    return {"amount","cost","currency","lines","support","payment","note"} & set(row)


inside, outside = rows("Vega")["Mount care"], rows("Altair")["Mount care"]
assert not closed(inside) and inside["helps"]["may"] and inside["helps"]["channels"][0]["address"] == "+1 555 0100" and inside["customer"] == "C-77" and inside["helps"]["number"] == "A-7", inside
said = json.dumps(outside)
assert not closed(outside) and not outside["helps"]["may"] and not any(w in said for w in ("555 0100","C-77","A-7","help.example.org","Serial number","90000")), outside
assert ["Who may contact","Night team, Lyra"] in outside["helps"]["rows"] and ["Support hours","Monday to Friday, 8 to 17"] in outside["helps"]["rows"]

# The CI shows the contract that covers its device. Another CI does not.
seen = call("GET","/owned/item/"+scope,by="Vega")["contracts"]
assert [(s["name"],s["support"]["channels"][1]["address"],s["cost"]) for s in seen] == [("Mount care","https://help.example.org",None)] and call("GET","/owned/item/"+other)["contracts"] == []
assert "channels" not in call("GET","/owned/item/"+scope,by="Altair")["contracts"][0]["support"]

# A contract from before: its support contact is the first way to contact, and it can be saved as it is.
from psycopg.types.json import Jsonb
import contracts, owned
old = {k:v for k,v in owned.Contract(name="From before",provider="Old Glass",renewal="none").model_dump(mode="json").items() if k not in ("kind","number","support")} | dict(contact="Ask for Juno, extension 4",customer="K-1",lines=[dict(name="Lens",quantity=2)])
key = uuid4()
with connect() as db:
    db.execute("INSERT INTO owned_revision(tenant,record,kind,revision,body,actor) VALUES (%s,%s,'contract',1,%s,'chair')",(tenant,key,Jsonb(old)))
now = rows()["From before"]
assert now["kind"] == "other" and now["customer"] == "K-1" and now["support"]["channels"] == [dict(how="other",address="Ask for Juno, extension 4",when="")] and "contact" not in now
contract(record=str(key),revision=1,**{k:now[k] for k in fields(now)})
assert fields(rows()["From before"]) == fields(now)

# A new field is one line. The form, the lines of a card and the tool have it at once.
from pydantic import Field
class Wider(contracts.Support):
    language: str = Field(default="",title="Language",description="What they speak",max_length=20)
assert contracts.described(Wider)[-1] == dict(key="language",label="Language",hint="What they speak",needed=False,most=20,value="",only=None)
assert ("Language","Danish") in contracts.rows(dict(help_,language="Danish"),{},model=Wider) and "language" in Wider.model_json_schema()["properties"]
# Each field explains itself in the form, and a password is never asked for.
shown = call("GET","/owned"); assert all(f["label"] and f["label"] != f["key"] for f in shown["support_fields"]+shown["line_fields"]) and "Never a password or PIN" in json.dumps(shown["support_fields"])
print("Contracts verified.")
