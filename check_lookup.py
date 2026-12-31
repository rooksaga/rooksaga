"""An invented observatory wants to know how long its devices get updates. An assistant looks, a person decides."""
import asyncio
import json
import os
from datetime import date, timedelta
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}))
import lookup
import owned
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"

# How sure an answer is, by its evidence alone.
row = lambda named,link,status="ended":dict(maker="Acme Optics",model="Dome-Box 400",found=dict(status=status,named=named,link=link))
known = {"acmeoptics":{"acme.example"}}
level = lambda *a,**k:lookup.sure(row(*a,**k),known)[0]
assert level("DOME BOX 400","https://support.acme.example/end") == "maker" and level("dome-box","https://acme.example/x") == "likely"
assert level("Dome-Box 300, Dome-Box 400, Dome-Box 500","https://acme.example/list") == "likely" and level("Dome-Box 300","https://acme.example/x") == "open"
assert level("Dome-Box 400","https://endoflife.date/box") == "likely" and level("Dome-Box 4000","https://acme.example/x") == "open"
for link in ("https://acme.example.shop.example/x","https://notacme.example/x","https://acme.example@shop.example/x","http://acme.example/x","https://shop.example/acme.example"):
    assert level("Dome-Box 400",link) == "open", link
assert level("Dome-Box 400","https://acme.example/x",status="not found") == "open"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def asset(name, **v):
    return call("POST","/owned/assets",dict(name=name,kind="Storage")|v)["record"]


def seen(name):
    return next(a for a in call("GET","/owned")["assets"] if a["name"] == name)


def tasks():
    return [t for t in call("GET","/tasks")["tasks"] if t["kind"] == "lookup" and t["stays"]]


today = date.today()
first, second = asset("Secret star store",maker="Acme Optics",model="Dome-Box 400",serial="SN-1",note="Behind the mirror"), asset("Star store two",maker="acme optics",model="dome box 400")
lamp, plain, gone = asset("Lamp",maker="Glow",model="L1"), asset("Plain box"), asset("Old lamp",maker="Glow",model="L0",state="disposed")
page = call("GET","/lookups"); assert page["missing"] == 2 and page["rows"] == [] and not page["helpers"]
for who in ("Robin","Altair"):
    call("GET","/lookups",code=403,by=who); call("POST","/lookups",{},403,who)
call("POST","/lookups",dict(asset=plain),422); call("POST","/lookups",dict(asset=gone),422); call("POST","/lookups",dict(asset=str(uuid4())),422)
assert call("POST","/lookups",{})["asked"] == 2 and call("POST","/lookups",{})["asked"] == 0; call("POST","/lookups",dict(asset=second),409)
assert {len(r["devices"]) for r in call("GET","/lookups")["rows"]} == {1,2} and tasks() == []


async def main():
    for action in ("install","enable"):
        call("POST","/apps/mcp/"+action,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "mcp")["revision"]))
    who = call("POST","/graph/records",dict(type="entity",kind="Agent",name="Comet",evidence="Club decision",authority="Club"))
    group = call("POST","/agents/groups",dict(name="Writers",profile="maintain"))["group"]; call("POST","/agents/members",dict(agent=who["id"],group=group))
    call("POST","/agents/charge",dict(agent=who["id"],party=call("POST","/directory",dict(kind="user",name="Lyra"))["id"]))
    key = call("POST","/agents/tokens",dict(agent=who["id"],device="desk",days=3))["token"]; assert call("GET","/lookups")["helpers"]
    async with app.router.lifespan_context(app), httpx.AsyncClient(transport=httpx.ASGITransport(app),base_url="http://localhost") as client:
        async def ask(name, **arguments):
            r = await client.post("/mcp",json=dict(jsonrpc="2.0",id=1,method="tools/call",params=dict(name=name,arguments=arguments)),
                                  headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+key})
            result = r.json()["result"]; text = result["content"][0]["text"]
            return text if result.get("isError") else json.loads(text)
        # Maker and model leave, and nothing about the devices.
        told = await ask("list_lookups"); text = json.dumps(told)
        assert len(told["questions"]) == 2 and not any(x in text for x in ("Secret","SN-1","mirror",first,"Lamp"))
        box, light = (next(q["id"] for q in told["questions"] if fold in q["model"]) for fold in ("400","L1"))
        good = dict(id=box,status="ended",link="https://support.acme.example/end",named="Dome-Box 400",until=str(today-timedelta(days=30)),looked_on=str(today))
        for wrong in (dict(link="http://acme.example"),dict(named=""),dict(status="fine"),dict(until=str(today+timedelta(days=9))),dict(looked_on=str(today-timedelta(days=99))),
                      dict(looked_on=str(today+timedelta(days=2))),dict(id=str(uuid4())),dict(status="not found",until="",note=""),dict(until="soon")):
            assert isinstance(await ask("answer_lookup",**good|wrong),str), wrong
        # A page nobody knows is not the maker yet. One yes of a person changes that.
        assert (await ask("answer_lookup",**good))["how_sure"] == "Not known" and "answer already" in await ask("answer_lookup",**good)
        r = next(r for r in call("GET","/lookups")["rows"] if r["id"] == box); assert r["site"] == "support.acme.example" and r["level"] == "open" and len(tasks()) == 1
        call("POST","/lookups/decide",dict(chosen={box:r["seen"]},outcome="confirmed"),422)
        for host in ("acme","http://acme.example","acme.example/x","-a.example"):
            call("POST","/lookups/sites",dict(maker="Acme Optics",host=host),422)
        call("POST","/lookups/sites",dict(maker="ACME optics",host="acme.example")); call("POST","/lookups/sites",dict(maker="Acme Optics",host="acme.example"),409); call("POST","/lookups/sites",dict(maker="x",host="acme.example"),403,"Robin")
        r = next(r for r in call("GET","/lookups")["rows"] if r["id"] == box); assert r["level"] == "maker" and not r["site"] and seen("Lamp")["updates"] == ""
        # Nothing reliable is no proposal and no task.
        assert (await ask("answer_lookup",id=light,status="not found",looked_on=str(today),note="Only shops"))["status"] == "noted" and tasks()[0]["title"] == "How long devices get updates"
        dim = next(x for x in call("GET","/lookups")["rows"] if x["id"] == light); assert dim["level"] == "open" and dim["found"]["note"] == "Only shops"
        call("POST","/lookups/decide",dict(chosen={box:r["seen"],light:dim["seen"]},outcome="confirmed"),422); assert seen("Star store two")["updates"] == "", "nothing is saved if one is refused"
        call("POST","/lookups/decide",dict(chosen={box:r["seen"]-1},outcome="confirmed"),409); call("POST","/lookups/decide",dict(chosen={box:r["seen"]},outcome="rejected"),422); call("POST","/lookups/decide",dict(chosen={box:r["seen"]},outcome="confirmed"),403,"Robin")
        # One yes counts for every device of this model, and nothing else of them changes.
        assert call("POST","/lookups/decide",dict(chosen={box:r["seen"]},outcome="confirmed"))["devices"] == 2 and tasks() == []
        a = seen("Secret star store"); assert (a["updates"],a["updates_until"],a["updates_from"],a["updates_checked"],a["serial"],a["note"]) == ("ended",good["until"],good["link"],str(today),"SN-1","Behind the mirror")
        call("POST","/lookups/decide",dict(chosen={light:dim["seen"]},outcome="rejected",reason="Asked the shop")); assert call("GET","/lookups")["missing"] == 0 and (await ask("list_lookups"))["questions"] == []

        # The day somebody looked survives a new use. A year later the assistant looks first.
        lens = asset("Lens store",maker="Acme Optics",model="Lens 9",updates="full"); host = call("POST","/inventory",dict(kind="item",name="Dome host",category="Host",reason="x",revision=call("GET","/inventory")["revision"]))["ref"]
        call("POST",f"/owned/assets/{lens}/use",dict(use=0,item=host,since=str(today))); assert seen("Lens store")["updates_checked"] == str(today)
        call("POST","/lookups",dict(asset=lens)); q, = (await ask("list_lookups"))["questions"]; assert q["pages_of_the_maker"] == ["acme.example"]
        assert (await ask("answer_lookup",id=q["id"],status="full",link="https://acme.example/lens",named="Lens 9",looked_on=str(today)))["how_sure"] == "Confirmed by the maker"
        r, = call("GET","/lookups")["rows"]; call("POST","/lookups/decide",dict(chosen={r["id"]:r["seen"]},outcome="confirmed")); assert (await ask("list_lookups"))["questions"] == []
        with connect() as db:
            now = owned.records(db,tenant)[lens]; owned.updated(db,tenant,"chair",lens,now,dict(updates_checked=str(today-timedelta(days=340))))
        q, = (await ask("list_lookups"))["questions"]; assert q["model"] == "Lens 9" and len((await ask("list_lookups"))["questions"]) == 1
        assert (await ask("answer_lookup",id=q["id"],status="full",link="https://acme.example/lens",named="Lens 9",looked_on=str(today)))["status"] == "waiting"
        r, = call("GET","/lookups")["rows"]; assert r["same"] and not r["differs"]


asyncio.run(main())
print("PASS an assistant finds how long devices get updates, its evidence decides how sure that is, and a person confirms once per model")
