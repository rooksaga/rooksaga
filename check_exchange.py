"""Disposable PostgreSQL, fictional astronomy club. No remote dependencies."""
import io
import json
import os
import zipfile
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:{"tenant":tenant if n!="guest" else "other","token":token,"role":"reviewer"}
                                      for n in ("guide","guest","viewer")}))
from api import app
from lessons import KIT, LESSONS
from model.validate import validate

client=TestClient(app)
assert client.get("/knowledge").status_code==401
assert client.get("/knowledge/kit").status_code==401
assert client.get("/knowledge/exchange").status_code==401
client.auth=("guide",token)
knowledge=client.get("/knowledge").json()
assert len(knowledge["references"])>=5
assert [l["id"] for l in knowledge["lessons"]]==[l["id"] for l in LESSONS] and len(LESSONS)>=9
# An article may belong to an app. The page of the app names it, so the app has to exist.
apps={a["id"]:a["name"] for a in client.get("/apps").json()["apps"]}
assert knowledge["apps"]=={k:apps[k] for l in LESSONS for k in l.get("apps",())} and "loki" in knowledge["apps"]
archive=zipfile.ZipFile(io.BytesIO(client.get("/knowledge/kit").content))
assert set(archive.namelist())==set(KIT)
assert token.encode() not in b"".join(archive.read(k) for k in KIT)
offered=client.get("/knowledge/exchange").json()
assert set(offered)=={"profiles","example"} and set(offered["profiles"])=={"generic","table"} and "profiles" not in knowledge
example=offered["example"]
assert example==knowledge["example"]
request={"profile":"exchange","file":json.dumps(example)}


def call(payload,expected=200):
    response=client.post("/knowledge/exchange",headers={"X-Rooksaga":"1"},json=payload)
    assert response.status_code==expected, response.status_code
    assert token not in response.text
    return response.json()


def accept(plan,index=0,expected=200):
    row=plan["rows"][index]
    decision=dict(revision=plan["revision"],action="create",category=row["category"],
                  ref=row["ref"],proof=row["proof"],reason="Review of telescope booking")
    call(dict(request,decision=decision),expected)


client.auth=("viewer",token)
call(request,403)
assert client.get("/knowledge/exchange").status_code==403
assert not client.get("/knowledge").json()["manager"]
client.auth=("guide",token)
plan=call(request)
assert len(plan["rows"])==2 and len(plan["edges"])==1
assert client.get("/inventory").json()["revision"]==0
accept(plan)
accept(plan,1,422)
plan=call(request)
assert plan["rows"][0]["unchanged"]
accept(plan,0,422)
accept(plan,1)
plan=call(request)
assert all(row["unchanged"] for row in plan["rows"])
call(dict(request,decision={"revision":plan["revision"],"action":"edge",
     "ref":plan["edges"][0]["ref"],"reason":"Check for schedule overlap."}))
assert call(request)["edges"][0]["exists"]
stored=list(client.get("/inventory").json()["relation"].values())[0]
assert (stored["name"],stored["label"])==("depends-on","depends on")
out=call({"profile":"export","namespace":"example:reviewed"})
validate(out)
assert len(out["items"])==2 and len(out["relationships"])==1
assert out["relationships"][0]["type"]=="depends-on"
# Imports take catalog keys only. Exchange files have no extension relationships.
for name in ("needs","depends on","x-borrows"):
    edge=dict(example["relationships"][0],type=name)
    call(dict(request,file=json.dumps(dict(example,relationships=[edge]))),422)
csv="sys_id,name,sys_class_name,host_name,unused\n7,Observing calendar,cmdb_ci_server,moon,omitted"
sn={"profile":"table","namespace":"club","file":csv}
row=call(sn)["rows"][0]
assert row["matches"] and row["category"]=="Host" and "omitted" not in str(row)
assert call(dict(sn,namespace="other"))["rows"][0]["ref"]!=row["ref"]
call(dict(sn,file=csv+"\n7,Duplicate,other,x,x"),422)
unknown=call(dict(sn,file=csv.replace("cmdb_ci_server","club_custom")))["rows"][0]
assert unknown["category"] is None
call(dict(request,file="{}"),422)
call(dict(request,file='{"items": [], "items": []}'),422)
call(dict(request,file=json.dumps(dict(example,version="next"))),422)
assert call({"profile":"generic","namespace":"garden","file":'[{"id":"7","name":"Camera","class":"host"}]'})["rows"][0]["category"]=="Host"
client.auth=("guest",token)
assert not client.get("/inventory").json()["item"]
call(request,403)
print("PASS knowledge, exchange and migration review")
