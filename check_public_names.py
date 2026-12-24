"""An invented club sees where its public names lead. The name service learns the names that a tool reported, and nothing else."""
from datetime import timedelta
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from psycopg.types.json import Jsonb
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(guide="administrator",reader="reader").items()}))
import public_names
from api import app, connect
from apps import publicnames

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


def store(action):
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "publicnames")
    call("POST","/apps/publicnames/"+action,dict(revision=key["revision"]))


asked, down = [], []
PUBLIC = {"club.example.org":[(1,"192.0.2.7")],"stars.example.org":[(5,"club.edge.example.net."),(1,"192.0.2.7"),(1,"192.0.2.8")],"moon.example.org":[(28,"2001:db8::7")],"book.example.org":[(1,"192.0.2.8")],
          "shop.example.org":[(5,"shops.example.com."),(1,"198.51.100.4")],"old.example.org":[(1,"192.0.2.7")],"attic.example.org":[(1,"192.0.2.7")]}


def fetch(name, kind):
    asked.append(name)
    if down:
        raise httpx.ConnectTimeout("secret address")
    rows = PUBLIC.get(name)
    if rows is None:
        return dict(Status=3)
    return dict(Status=0,Answer=[dict(name=name,type=t,TTL=60,data=v) for t,v in rows if t == 5 or t == {"A":1,"AAAA":28}[kind]])


def tell(item, value, state="seen", attribute="domains", source="Gate"):
    """What the club's own proxy reported, as the connected dots keep it."""
    with connect() as db:
        reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,Jsonb({"Gate":1}))).fetchone()["id"]
        db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,%s,%s,%s,'reported',%s,%s)",(tenant,item,attribute,Jsonb(value),source,state,reading))


rows = lambda:{r["name"]:r for r in call("GET","/inventory/names")["rows"]}
web, attic, shop = (save(name=n,category="Host") for n in ("Web hut","Attic box","Shop desk"))
for value in ("club.example.org","stars.example.org","moon.example.org","Book.Example.org.","old.example.org","inside.example.org","printer.local","*.example.org","hut","192.0.2.9"):
    tell(web,value)
tell(attic,"attic.example.org"); tell(shop,"shop.example.org")
with patch.object(publicnames,"fetch",fetch):
    # Off after an installation: nothing is asked and nothing is shown.
    public_names.tick(connect); off = call("GET","/inventory/names"); assert not asked and (off["on"],off["rows"]) == (False,[])
    # What the own tools say is there without asking anybody. Whether a content network is in front is unknown until a tool says so.
    cdn = lambda:{n["name"]:n["cdn"] for n in call("GET","/inventory/names")["names"]}
    assert set(cdn()) == {*PUBLIC,"inside.example.org"} and set(cdn().values()) == {""}
    tell(web,"club.example.org",attribute="cdn_domains"); tell(web,"book.example.org",attribute="cdn_domains"); tell(shop,"shop.example.org",source="Other gate")
    assert {n for n,c in cdn().items() if c == "yes"} == {"club.example.org","book.example.org"} and cdn()["stars.example.org"] == "no" and cdn()["shop.example.org"] == ""
    tell(web,"book.example.org","gone","cdn_domains"); tell(shop,"shop.example.org","gone",source="Other gate"); assert cdn()["book.example.org"] == cdn()["shop.example.org"] == "no" and not asked
    store("install"); store("enable"); public_names.tick(connect)
    # Only what a tool reported and what can be public. No address, no name for inside, no guess.
    assert set(asked) == {*PUBLIC,"inside.example.org"}, asked
    got = rows(); assert {n:r["what"] for n,r in got.items()} == {"club.example.org":"usual","stars.example.org":"usual","book.example.org":"usual","old.example.org":"usual","attic.example.org":"usual","moon.example.org":"other","shop.example.org":"other","inside.example.org":"inside"}, got
    assert got["stars.example.org"]["via"] == ["club.edge.example.net"] and got["shop.example.org"]["to"] == ["198.51.100.4"] and got["shop.example.org"]["item_name"] == "Shop desk" and got["moon.example.org"]["to"] == ["2001:db8::7"]
    # Once a day is enough. A person can ask at once.
    asked.clear(); public_names.tick(connect); assert not asked; call("POST","/inventory/names/refresh",{}); assert set(asked) == {*PUBLIC,"inside.example.org"}
    # A public name with an address of the own network gets nobody there from outside. It leads nowhere else.
    was = PUBLIC["moon.example.org"]; PUBLIC["moon.example.org"] = [(1,"10.0.0.7")]; call("POST","/inventory/names/refresh",{}); assert (rows()["moon.example.org"]["what"],rows()["moon.example.org"]["to"]) == ("inside",["10.0.0.7"])
    PUBLIC["moon.example.org"] = was; call("POST","/inventory/names/refresh",{}); assert rows()["moon.example.org"]["what"] == "other"
    # A person says that a name leads where it should. It is settled until it leads somewhere else, and can be asked again.
    yes = lambda name,code=200,by="guide",**v:call("POST","/inventory/names/right",dict(name=name,to=rows()[name]["to"])|v,code,by)
    a = yes("shop.example.org"); assert a["said"] == "“shop.example.org” leads to 198.51.100.4 on purpose." and rows()["shop.example.org"]["what"] == "fine" and rows()["moon.example.org"]["what"] == "other"
    yes("shop.example.org",409); yes("club.example.org",409); yes("moon.example.org",409,to=["192.0.2.1"]); yes("moon.example.org",403,"reader")
    PUBLIC["shop.example.org"], keep = PUBLIC["moon.example.org"], PUBLIC["shop.example.org"]; call("POST","/inventory/names/refresh",{}); assert rows()["shop.example.org"]["what"] == "other", "it leads somewhere else now"
    PUBLIC["shop.example.org"] = keep; call("POST","/inventory/names/refresh",{}); assert rows()["shop.example.org"]["what"] == "fine"
    call("POST","/tasks/undo",dict(answers=[rows()["shop.example.org"]["answer"]])); assert rows()["shop.example.org"]["what"] == "other"
    # The proxy no longer answers for a name, and a machine is retired. Both names are still public: they are left over and stand first.
    tell(web,"old.example.org","gone"); tell(web,"inside.example.org","gone")
    save(action="life",ref=attic,name="Attic box",life="retired",anyway=True)
    got = rows(); assert [r["name"] for r in call("GET","/inventory/names")["rows"]][:2] == ["attic.example.org","old.example.org"] and got["old.example.org"]["what"] == got["attic.example.org"]["what"] == "left", got
    assert got["old.example.org"]["why"] == "Gate no longer answers for it." and got["attic.example.org"]["why"] == "Attic box is marked as retired." and "inside.example.org" not in got
    # The record is removed outside, and nothing is left of it here.
    del PUBLIC["old.example.org"]; call("POST","/inventory/names/refresh",{}); assert "old.example.org" not in rows()
    # A mailbox at a provider never passes the own proxy, so a person writes its address. Where it leads is asked like for the others.
    save(name="Club mail",category="Software",fields=dict(web_addresses="https://mail.club.example.org/box, printer.local")); PUBLIC["mail.club.example.org"] = PUBLIC["shop.example.org"]; public_names.tick(connect)
    mail = rows()["mail.club.example.org"]; assert (mail["item_name"],mail["source"],mail["via"],mail["to"]) == ("Club mail","a person",["shops.example.com"],["198.51.100.4"]) and "printer.local" not in rows(), mail
    assert "mail.club.example.org" not in cdn(), "no tool answers for it"
    # No answer changes nothing that is known, says so, and does not go on asking. No address of the service gets out.
    down.append(1); before = rows(); asked.clear(); call("POST","/inventory/names/refresh",{}); assert len(asked) == 3
    after = rows(); assert {n:(r["what"],r["to"]) for n,r in after.items()} == {n:(r["what"],r["to"]) for n,r in before.items()} and sum(r["stale"] for r in after.values()) == 3 and "secret" not in json.dumps(after)
# With two names nobody can know a usual way.
import copy
two = {n:dict(name=n,item=web,source="Gate",answers=True) for n in ("club.example.org","shop.example.org")}
with connect() as db, patch.object(public_names,"known",lambda *a:copy.deepcopy(two)):
    assert {r["what"] for r in public_names.read(db,tenant,public_names.snapshot(db,tenant))} == {"usual"}
# Names of websites are for administrators, as all that is not decided yet.
call("GET","/inventory/names",code=403,by="reader"); call("POST","/inventory/names/refresh",{},403,"reader")
# A strange answer is refused, and a name that is none is never sent.
for wrong in ({"Status":2},{"Status":0,"Answer":[dict(type=1,data="no address")]}):
    with patch.object(publicnames,"fetch",lambda n,k:wrong):
        try: publicnames.look("club.example.org"); raise SystemExit("accepted a strange answer")
        except ValueError: pass
for bad in ("a b.example.org","club.example.org/x","-","hut","x"*300+".org"):
    assert not publicnames.NAME.fullmatch(bad), bad
text = open("public_names.py").read().casefold(); assert not [w for w in ("cloudflare","node64","ipv64","unifi","proxmox") if w in text]
print("PASS where public names lead, and which ones are left over")
