"""An invented stargazing club says once what a role installs. Every machine with the role gets the same suggestion."""
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Altair="reader").items()}))
from api import app, connect
from installed import guess

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **v):
    return call("POST","/inventory",dict(dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"]),**v)).get("ref")


def roles(host, text):
    """What the last accepted reading of the automation says about a machine."""
    ref = "ansible-"+host
    with connect() as db:
        for kind,body in (("source",dict(ref=ref,source="ansible_hosts",provider="Ansible",feed="Ansible",instance="club",name="x",external="x",category="Host",place="",raw=dict(automation_roles=text),fields=dict(automation_roles=text),state={})),
                          ("link",dict(target=host,action="link",reason="x"))):
            db.execute("INSERT INTO inventory_revision(tenant,kind,ref,body,actor) VALUES (%s,%s,%s,%s,'chair')",(tenant,kind,ref,Jsonb(body)))


def see():
    return call("GET","/inventory/installed")


def mean(code=200, by="chair", **v):
    return call("POST","/inventory/installed/roles",dict(roles=[dict(role=k.replace("_","-"),software=s) for k,s in v.items()]),code,by)


def decide(*rows, code=200, by="chair"):
    return call("POST","/inventory/installed",dict(choices=[dict(role=r,host=h,outcome=o)|(dict(item=i[0]) if i else {}) for r,h,o,*i in rows]),code,by)


offers = lambda:[(o["role"],o["name"],o["software"]) for o in see()["offers"]]
assert guess("club.sky.star_map") == "Star map" and guess("caddy") == "Caddy"
dome, pier, attic = (save("item",name=n,category="Host") for n in ("Dome pi","Pier pi","Attic pi"))
assert see() == dict(roles=[],offers=[],gone=[],machines=0)
roles(dome,"base, caddy, star-map"); roles(pier,"base, caddy, caddy-sites"); roles(attic,"base")
for who in ("Robin","Altair"):
    call("GET","/inventory/installed",code=403,by=who); mean(403,who,caddy="Caddy"); decide(("caddy",dome,"add"),code=403,by=who)
page = see(); assert page["machines"] == 3 and page["roles"][0]["role"] == "base" and page["roles"][0]["software"] is None and page["offers"] == []

# Said once. Nothing is created by that, and a role without software is not asked about again.
before = call("GET","/inventory")["revision"]; mean(409,moon="Moon"); mean(caddy="Caddy",caddy_sites="Caddy",star_map="Star map",base="")
assert call("GET","/inventory")["revision"] == before and offers() == [("caddy","Dome pi","Caddy"),("caddy","Pier pi","Caddy"),("star-map","Dome pi","Star map")]
assert next(r for r in see()["roles"] if r["role"] == "base")["software"] == ""

# Software that is on the machine already is offered first. Something from another machine is not.
known = save("item",name="Club Caddy",category="Application instance"); save("relation",subject=known,name="runs on",target=pier)
row = next(o for o in see()["offers"] if o["name"] == "Pier pi"); assert [t["name"] for t in row["there"]] == ["Club Caddy"] and not see()["offers"][0]["there"]
decide(("caddy",dome,"link",known),code=422); decide(("caddy",attic,"add"),code=409); decide(("caddy",dome,"add"),("caddy",dome,"not"),code=422)
assert decide(("caddy",dome,"add"),("caddy",pier,"link",known),("star-map",dome,"not"))["added"] == 1 and offers() == [], "caddy-sites means the same software"
now = call("GET","/inventory"); made = next(k for k,i in now["item"].items() if i["name"] == "Caddy on Dome pi")
assert now["item"][made]["category"] == "Application instance" and any(e["active"] and (e["subject"],e["target"]) == (made,dome) for e in now["relation"].values())
decide(("caddy",dome,"add"),code=409)

# The next machine with this role gets the same suggestion. "Not here" stays.
roles(attic,"base, caddy, star-map"); assert offers() == [("caddy","Attic pi","Caddy"),("star-map","Attic pi","Star map")]

# A role that went away is a question. A cut list proves nothing, and nothing is ever removed.
roles(dome,"base and 3 more"); assert see()["gone"] == []
before = call("GET","/inventory")["revision"]; roles(dome,"base"); lost = see()["gone"]
assert [(g["role"],g["software"]) for g in lost] == [("caddy","Caddy on Dome pi")] and call("GET","/inventory")["item"][made]["name"] == "Caddy on Dome pi"
decide(("caddy",dome,"stays")); assert see()["gone"] == []
# Retired software is suggested again when the role is given again.
roles(dome,"base, caddy"); assert ("caddy","Dome pi","Caddy") not in offers()
save("item",action="life",life="retired",anyway=True,ref=made); assert ("caddy","Dome pi","Caddy") in offers()

# A program that is a CI on each machine with its role needs no question. One machine without it is enough to ask.
asked = lambda:not next(r for r in see()["roles"] if r["role"] == "north-gallery")["recorded"]
roles(attic,"base, north-gallery"); assert asked()
shown = save("item",name="The north gallery",category="Application instance"); save("relation",subject=shown,name="runs on",target=attic); assert not asked()
roles(pier,"base, north-gallery"); assert asked()
save("relation",subject=shown,name="runs on",target=pier); assert not asked(); save("item",action="life",life="retired",anyway=True,ref=shown); assert asked()
print("PASS a role is explained once, machines get suggestions, and nothing disappears by itself")
