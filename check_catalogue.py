"""An invented club has one name for each device model. The public list is downloaded as a whole and learns nothing."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(guide="administrator",reader="reader").items()}))
import catalogue
from api import app, connect
from apps import devicecatalogue

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


def store(action):
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "devicecatalogue")
    call("POST","/apps/devicecatalogue/"+action,dict(revision=key["revision"]))


asked, wrong = [], []
FILES = ["Skylink/Sky-Radio-5","Skylink/Sky-Radio-5-Max","Skylink/Sky-Radio-6","Skylink/Dome-Switch","Skylink/Skylink-Box-01","Skylink/Mast-Pro","Starworks Inc/U6-Lens","Starworks Inc/U6+"]


def fetch():
    asked.append(1)
    if wrong == ["down"]:
        raise httpx.ConnectTimeout("secret address")
    return dict(truncated=wrong == ["cut"],tree=[dict(type="blob",path=f"device-types/{f}.yaml") for f in FILES]+[dict(type="tree",path="device-types/Skylink"),dict(type="blob",path="elevation-images/Skylink/sky.front.png"),dict(type="blob",path="README.md")])


def asset(name, maker, model, **more):
    return call("POST","/owned/assets",dict(name=name,kind="Network device",maker=maker,model=model,**more))["record"]


own = lambda by="guide":{a["name"]:a for a in call("GET","/owned",by=by)["assets"]}
open_ = lambda:{r["model"]:r for r in call("GET","/owned")["models"]}
hits = lambda model,maker="":[(r["maker"],r["model"]) for r in call("GET","/owned/models?"+str(httpx.QueryParams(maker=maker,model=model)))["rows"]]
old = lambda:[(r["body"] is not None,r["problem"]) for r in rows_of()]


def rows_of():
    with connect() as db:
        return db.execute("SELECT body,problem FROM device_list WHERE tenant=%s ORDER BY id",(tenant,)).fetchall()


for name,model in (("Roof","Radio 5"),("Yard","radio-5"),("Attic","Radio 5"),("Gate","sky radio 5"),("Barn","Club special"),("Shed","Pro")): asset(name,"Skylink",model)
with patch.object(devicecatalogue,"fetch",fetch), patch.object(devicecatalogue,"LEAST",5):
    # Off after an installation: nothing is asked, but models that are here already are suggested.
    catalogue.tick(connect); assert not asked and not open_() and hits("radio") == [("Skylink","Radio 5"),("Skylink","sky radio 5")], hits("radio")
    store("install"); store("enable"); assert catalogue.tick(connect) and len(asked) == 1 and not catalogue.tick(connect), "once a month"
    # Another way to write it is the same model. What looks alike is one question for all of them. What has no entry stays as it is.
    q = open_(); assert set(q) == {"Radio 5"}, q
    assert q["Radio 5"]["devices"] == ["Attic","Roof","Yard"] and q["Radio 5"]["options"] == ["Sky-Radio-5","Sky-Radio-5-Max"], q
    # Which spelling stands in the question never depends on the order of the records.
    same = [dict(maker="Skylink",model=m,name=n) for m,n in (("radio-5","Yard"),("Radio 5","Roof"),("Radio 5","Attic"))]
    with connect() as db: assert {catalogue.questions(db,tenant,o)[0]["model"] for o in (same,same[::-1])} == {"Radio 5"}
    # While typing: unfinished words, in any order, with the maker in either field and in any spelling. An exact name comes first.
    assert hits("rad 5","sky")[0] == ("Skylink","Radio 5") and ("Skylink","Sky-Radio-5-Max") in hits("max radio") and hits("skylink box") == [("Skylink","Box-01")]
    assert hits("u6+") == [("Starworks","U6+")] and hits("u6") == [("Starworks","U6+"),("Starworks","U6-Lens")] and hits("dome switch","Skylink Ltd")[0] == ("Skylink","Dome-Switch")
    assert hits("radio 5","Starworks") == [] and hits("s") == [] and len(hits("sk")) <= 6
    # One answer counts for every asset with this text, also for the next one. The text itself stays.
    call("POST","/owned/models",dict(maker="Skylink",model="Radio 5",name="Radio 9"),422)
    call("POST","/owned/models",dict(maker="skylink inc.",model="RADIO 5",name="Sky-Radio-5")); assert not open_(); asset("Mast","Skylink","Radio 5")
    seen = own(); assert {n:seen[n]["called"] for n in ("Roof","Yard","Attic","Mast")} == dict.fromkeys(("Roof","Yard","Attic","Mast"),"Sky-Radio-5") and seen["Roof"]["model"] == "Radio 5" and seen["Yard"]["model"] == "radio-5"
    assert own("reader")["Roof"]["called"] == "Sky-Radio-5" and "models" in call("GET","/owned",by="reader") and call("GET","/owned",by="reader")["models"] == []
    # Five radios in two spellings are one question about how long they get updates, with the agreed name.
    assert call("GET","/lookups")["missing"] == 3; call("POST","/lookups",{})
    models = sorted(r["model"] for r in call("GET","/lookups")["rows"]); assert len(models) == 3 and any(m in ("Sky-Radio-5","sky radio 5") for m in models) and "Radio 5" not in models, models
    # Changing something else does not save the agreed name in the place of the text.
    roof = own()["Roof"]; call("POST","/owned/assets",dict({k:roof[k] for k in ("name","kind","maker","model","record","revision")},state="in stock",note="Moved")); assert own()["Roof"]["model"] == "Radio 5"
    with connect() as db: assert not db.execute("SELECT 1 FROM owned_revision WHERE tenant=%s AND body ? 'called'",(tenant,)).fetchone()
    # It can be taken back, and "none of them" is remembered.
    call("POST","/owned/models",dict(maker="Skylink",model="Radio 5",name=None)); assert set(open_()) == {"Radio 5"} and own()["Roof"]["called"] == "Radio 5"
    call("POST","/owned/models",dict(maker="Skylink",model="Radio 5",name="")); assert not open_() and own()["Roof"]["called"] == "Radio 5"; call("POST","/owned/models",dict(maker="Skylink",model="Radio 5",name=""),409)
    # The list cannot be read, is cut off or far too short: the one before stays in use. The same list is not kept twice.
    def later():
        with patch.object(catalogue,"FRESH",catalogue.timedelta(0)), patch.object(catalogue,"AGAIN",catalogue.timedelta(0)): assert catalogue.tick(connect)
    later(); assert old() == [(True,""),(False,"")]
    for fault in ("down","cut"):
        wrong[:] = [fault]; later(); assert old()[-1] == (False,"The catalogue could not be read.") and hits("dome")[0] == ("Skylink","Dome-Switch")
    wrong.clear(); FILES[:] = FILES[:2]; later(); assert old()[-1][1] and hits("dome")
    FILES.extend(f"Skylink/New-{n}" for n in range(9)); later(); assert old()[-1] == (True,"") and hits("new 8") == [("Skylink","New-8")] and not hits("dome")
    store("disable"); assert not catalogue.tick(connect) and not hits("new 8") and not open_()
# Two devices whose names differ by a plus are two models.
assert catalogue.fold("U6+") == catalogue.fold("u6 plus") != catalogue.fold("U6")
call("GET","/owned/models?model=radio",code=403,by="reader"); call("POST","/owned/models",dict(maker="Skylink",model="Radio 5",name=None),403,"reader"); call("GET","/owned/models?model="+"x"*201,code=422)
# The request is always the same and has no place for a device.
assert devicecatalogue.fetch.__code__.co_argcount == 0 and "?" not in devicecatalogue.URL.split("recursive=1")[0].rstrip("?")
text = open("catalogue.py").read().casefold(); assert not [w for w in ("netbox","github","ubiquiti","unifi","proxmox") if w in text]
print("PASS one name for each model, and suggestions while typing")
