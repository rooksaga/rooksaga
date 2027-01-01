"""One search for CIs, articles and people of an invented observatory. Each organization finds only its own."""
import json
import os
import time
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
people = {"chair":"administrator","Altair":"reader","Kim":"guest"}
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:chair",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=token,role=r) for n,r in people.items()} | {"elsewhere":dict(tenant="other-"+tenant,token=token,role="administrator")}))
from fastapi.testclient import TestClient
import find
from api import app

client = TestClient(app)


def call(name, method, path, body=None, code=200):
    r = client.request(method,path,auth=(name,token),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (name,path,r.status_code,r.text)
    return r.json()


def item(name, category, **fields):
    return call("chair","POST","/inventory",dict(revision=call("chair","GET","/inventory")["revision"],kind="item",reason="Checked",name=name,category=category,fields=fields))["ref"]


gallery = item("Picture gallery","Technical service"); item("Gallery machine","Virtual machine",address="192.0.2.7"); item("Old gallery","Host")
friends = call("chair","POST","/directory",dict(kind="group",name="Gallery friends",purposes=["knowledge"],members=[]))["id"]
for title,status in (("Open the gallery","published"),("Gallery secrets","draft")):
    call("chair","POST","/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Press the button.",steward=friends,links=[dict(kind="item",ref=gallery)]))


def names(text, by="Altair"):
    """What the organization wrote. What comes with Rooksaga stands in a group of its own, and works() asks for it."""
    return {g:[r["name"] for r in v["rows"]] for g,v in call(by,"GET","/find?text="+text).items() if g != "lessons"}


def works(text, by="Altair"):
    return [r["id"] for r in call(by,"GET","/find?text="+text)["lessons"]["rows"]]


found = names("gallery")
assert found["items"][0] == "Gallery machine" and len(found["items"]) == 3, "a name that starts with the word comes first"
assert found["articles"] == ["Open the gallery"], "a draft is not found"
assert found["people"] == ["Gallery friends"]
assert names("picture gallery")["items"] == ["Picture gallery"] == names("PICTURE  Gallery")["items"] and names("192.0.2.7")["items"] == ["Gallery machine"]
assert names("button")["articles"] == ["Open the gallery"] and not any(names("comet").values())
assert not any(names("gallery","elsewhere").values()), "another organization finds nothing"
assert works("restart it")[0] == "may-i-restart-it" and "plan-an-outage" in works("maintenance window") and works("recovery key")[0] == "back-up-rooksaga-itself" == works("recovery key","elsewhere")[0]
assert works("connect uptime kuma")[0] == "connect-uptimekuma" and works("privsep")[0] == "connect-proxmox", "the article of an app is found like every other"
call("Kim","GET","/find?text=gallery",code=403); call("chair","GET","/find?text=",code=422); call("chair","GET","/find?text="+"x"*101,code=422)

# Many CIs do not make it slow. Only the reading from the database is left out here.
one = call("chair","GET","/inventory")["item"][gallery]
many = {str(n):dict(one,name=f"Sensor {n}",resolved={}) for n in range(5000)}
state = dict(item=many,**{"class":call("chair","GET","/inventory")["class"]})
real = (find.snapshot,find.resolve,find.published,find.stored,find.shown)
find.stored, find.shown = (lambda db,t:{}), (lambda db,user:[])
find.snapshot, find.resolve, find.published = (lambda db,t:state), (lambda s:None), (lambda db,t:[])
from core import articles
kept, articles.directory = articles.directory, lambda db,t:{}
began = time.monotonic(); r = find.find(None,tenant,"sensor 49"); took = time.monotonic()-began
find.snapshot, find.resolve, find.published, find.stored, find.shown = real; articles.directory = kept
assert r["items"]["rows"][0]["name"] == "Sensor 49" and r["items"]["total"] == 199 and took < .5, (r["items"]["total"],took)
# The whole way with 5,000 CIs in the database, in an organization of its own.
from psycopg.types.json import Jsonb
from api import connect
big = "big-"+tenant
with connect() as db, db.cursor() as c:
    c.executemany("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES (%s,'item',%s,%s,'guide')",
                  [(big,str(uuid4()),Jsonb(dict(name=f"Sensor {n}",category="Host",place="",reason="Measures",fields=dict(address=f"192.0.2.{n%250}")))) for n in range(5000)])
took_all = []
for text in ("sensor 49","192.0.2.7","nothing like this"):
    with connect() as db:
        began = time.monotonic(); r = find.find(db,big,text); took_all.append(time.monotonic()-began)
assert r["items"]["total"] == 0 and sorted(took_all)[1] < .5, took_all
print("PASS one search for CIs, articles and people, in",round(took*1000),"ms for 5000, with the database",round(max(took_all)*1000),"ms")
