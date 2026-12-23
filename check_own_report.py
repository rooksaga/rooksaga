"""An invented workshop computer, connected through the dock of another maker, tells what it is."""
import json
import os
import subprocess
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))} | {"far":dict(tenant="far-"+tenant,token=login,role="administrator")}))
import dots
import integrations
from api import app, connect

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


def save(kind, **body):
    return call("POST","/inventory",dict(body,kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"])).get("ref")


def report(token, body, code=200, **more):
    r = client.post("/report",headers={"X-Rooksaga":"1","Authorization":"Bearer "+token},**(more or dict(json=body)))
    assert r.status_code == code, (r.status_code,r.text[:300])
    return r.json()


def facts(ref, by="guide"):
    return {f["attribute"]:(f["value"],f["source"]) for f in call("GET","/inventory/dots/"+ref,by=by)["facts"]}


mine = save("item",name="Workshop computer",category="Host",fields=dict(mac="02:00:00:00:00:01")); other = save("item",name="Dome computer",category="Host"); service = save("item",name="Star page",category="Service")


class Console:
    """Sees only the network card, and that belongs to the dock."""
    manifest = dict(name="Cable plan",dots=dict(things="is"),discovery={})
    def discover(self, settings):
        return [dict(ref="t:1",provider="T",instance="",source="things",external="1",name="x",fields=dict(mac="02:00:00:00:00:01",card_maker="Dock Maker Ltd",address="192.0.2.8"))], {}


own = dict(maker="Micro-Star International Co., Ltd.",model="Cube 7",serial="SN-0042",processor="Quick 9",cpu_count=8,memory_bytes=8589934592,software="Dome OS",version="27.3",mac="02:00:00:00:00:01, 02-00-00-00-00-02")
with patch.object(integrations,"REGISTRY",dict(plan=Console())), patch.object(integrations,"current",lambda db,t,p:dict(enabled=t == tenant)), patch.object(dots,"later",lambda c,t:dots.refresh(c,t)):
    token = call("POST",f"/own-report/{mine}/token",{})["token"]
    r = report(token,own); assert r["news"] and set(r["saved"]) == set(own) and not r["refused"]
    f = facts(mine); assert f["maker"] == ("MSI","The computer itself") and f["model"][0] == "Cube 7" and f["card_maker"] == ("Dock Maker","Cable plan") and f["address"][0] == "192.0.2.8" and f["memory_bytes"][0] == 8589934592
    # The serial number is for administrators, also in the search and for assistants.
    assert f["serial"][0] == "SN-0042" and "serial" not in facts(mine,"visitor") and [x["name"] for x in call("GET","/find?text=sn-0042")["items"]["rows"]] == ["Workshop computer"] and not call("GET","/find?text=sn-0042",by="visitor")["items"]["rows"]
    assert "SN-0042" not in json.dumps(call("GET","/inventory",by="visitor")) and "SN-0042" in json.dumps(call("GET","/inventory"))
    # The same again writes nothing. The gate says what it left out, and why.
    assert not report(token,own)["news"]
    r = report(token,dict(own,version="27.4",mac="no card",cpu_count="eight",serial="Default string",colour="red")); assert r["news"] and {x["attribute"] for x in r["refused"]} == {"mac","cpu_count","serial","colour"} and "MAC address" in json.dumps(r["refused"])
    report(token,dict(version="1"),422); report(token,dict(maker="None",model="To be filled by O.E.M."),422); report(token,None,422,content=b"[1]"); report(token,None,422,content=b"{"); report(token,None,413,content=b"x"*5000)

    # A token is for one computer and for nothing else. Another organization cannot see or end it.
    assert client.get("/inventory",headers={"Authorization":"Bearer "+token}).status_code == 401 and "model" not in facts(other)
    report("rkr_wrong",own,401); report("",own,401); assert client.post("/report",json=own,headers={"Authorization":"Bearer "+token}).status_code == 403
    call("GET","/own-report/"+mine,code=403,by="visitor"); call("POST",f"/own-report/{mine}/token",{},403,"visitor"); call("GET","/own-report/"+mine,code=403,by="far"); call("GET","/own-report/"+service,code=404)
    t = call("GET","/own-report/"+mine); assert len(t["tokens"]) == 1 and t["tokens"][0]["used"] and token not in json.dumps(t)
    call("POST",f"/own-report/{other}/token/{t['tokens'][0]['id']}/end",{},404); call("POST",f"/own-report/{mine}/token/{t['tokens'][0]['id']}/end",{}); report(token,own,401); call("POST",f"/own-report/{mine}/token/{t['tokens'][0]['id']}/end",{},404)
    with connect() as db:
        assert token not in json.dumps([dict(r) for r in db.execute("SELECT * FROM report_token WHERE tenant=%s",(tenant,)).fetchall()],default=str)

    # Without a token: a person pastes it. Two computers that swap their docks keep their own report.
    assert call("POST",f"/own-report/{other}/paste",dict(maker="Dell Inc.",model="Round 3",mac="02:00:00:00:00:09"))["news"] and facts(other)["maker"][0] == "Dell" and facts(mine)["model"][0] == "Cube 7"
    call("POST",f"/own-report/{other}/paste",dict(maker="Dell Inc.",model="Round 3",mac="02:00:00:00:00:01")); assert facts(other)["model"][0] == "Round 3" and facts(mine)["model"][0] == "Cube 7"

# The program itself: readable without signing in, it holds no secret, and it writes a report that fits.
script = client.get("/report/computer.sh"); assert script.status_code == 200 and script.text.startswith("#!/bin/sh") and "rkr_" not in script.text
said = subprocess.run(["sh"],input=script.text,capture_output=True,text=True,timeout=20); told = json.loads(said.stdout)
from own_report import accepted
good, refused = accepted(told); assert good["software"] and good["memory_bytes"] > 0 and set(told) <= {"maker","model","serial","processor","cpu_count","memory_bytes","software","version","mac"}, (said.stderr,refused)
print("PASS a computer tells what it is, and can do nothing else")
