"""An invented club sees until when its software gets security updates. The list learns the name of a product and nothing else."""
from datetime import date, timedelta
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(guide="administrator",reader="reader").items()}))
import ends
from api import app, connect
from apps import endoflife

client = TestClient(app)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(kind="item", **body):
    return call("POST","/inventory",dict(body,kind=kind,reason=body.pop("reason","Checked"),revision=call("GET","/inventory")["revision"])).get("ref")


def store(action):
    key = next(a for a in call("GET","/apps")["apps"] if a["id"] == "endoflife")
    call("POST","/apps/endoflife/"+action,dict(revision=key["revision"]))


now = date.today(); near, far, past = (str(now+timedelta(days=n)) for n in (60,900,-40))
LISTED = [dict(name="star-os",label="Star OS",aliases=["starry"]),dict(name="moon-db",label="Moon DB",aliases=[]),dict(name="twin-a",label="Twin",aliases=[]),dict(name="twin-b",label="Twin",aliases=[])]
LINES = {"star-os":dict(label="Star OS",releases=[dict(name="9",eolFrom=None,isEol=False,latest=dict(name="9.3")),dict(name="8.4",eolFrom=near,isEol=False),dict(name="8",eolFrom=past,isEol=True),dict(name="7",eolFrom=None,isEol=True)]),
         "moon-db":dict(label="Moon DB",releases=[dict(name="1",eolFrom=far,isEol=False)])}
asked, down = [], []


def fetch(product=""):
    asked.append(product)
    if down:
        raise httpx.ConnectTimeout("secret address")
    return LISTED if not product else LINES[product]


def rows(by="guide"):
    return {r["name"]:r for r in call("GET","/inventory/ends",by=by)["rows"]}


host = save(name="Dome host",category="Host",fields=dict(software="Star OS",version="8.2-1"))
page = save(name="Telescope booking",category="Service"); save("relation",subject=page,target=host,name="depends on")
for name,software,version in (("Newer","starry","8.4.7"),("New","Star OS","v9.3.1"),("Oldest","Star OS","7.4"),("Table","Moon DB","1.2"),("Double","Twin","1"),("Own","Club tool","2"),("Vague","Star OS",""),("Odd","Star OS","55")):
    save(name=name,category="Host",fields={k:v for k,v in dict(software=software,version=version).items() if v})
with patch.object(endoflife,"fetch",fetch):
    # Off after an installation: nothing is asked and nothing is shown.
    ends.tick(connect); assert not asked and call("GET","/inventory/ends") == dict(on=False,manager=True,rows=[],products=[])
    store("install"); store("enable"); call("POST","/inventory/ends/refresh",{},403,"reader"); call("POST","/inventory/ends/match",dict(software="x",product=""),403,"reader")
    ends.tick(connect); assert asked == ["","moon-db","star-os"], asked
    r = rows("reader"); assert call("GET","/inventory/ends",by="reader")["products"] == []
    assert r["Dome host"]["ended"] and str(r["Dome host"]["ends"]) == past and r["Dome host"]["line"] == "8" and r["Dome host"]["services"] == ["Telescope booking"]
    assert not r["Newer"]["ended"] and r["Newer"]["line"] == "8.4" and r["Newer"]["days"] == 60 and r["Oldest"]["ended"] and r["Oldest"]["ends"] is None
    assert r["New"]["known"] and not r["New"]["ended"] and r["New"]["ends"] is None
    # What is not known is never fine: an unclear name, an unknown one, no version, a version the list does not have.
    assert [(r[n]["product"],r[n]["known"]) for n in ("Double","Own","Vague","Odd")] == [(None,False),(None,False),("star-os",False),("star-os",False)]

    # Once a week is enough. A failure keeps the last answer and says so, and is not tried again at once.
    asked.clear(); ends.tick(connect); assert not asked
    down.append(1); call("POST","/inventory/ends/refresh",{}); r = rows(); assert r["Dome host"]["ended"] and r["Dome host"]["stale"] and "secret" not in json.dumps(call("GET","/inventory/ends"))
    asked.clear(); ends.tick(connect); assert not asked; down.clear(); call("POST","/inventory/ends/refresh",{}); assert not rows()["Dome host"]["stale"]

    # A person says which entry is meant, or that there is none.
    call("POST","/inventory/ends/match",dict(software="Twin",product="unknown"),422); call("POST","/inventory/ends/match",dict(software="twin",product="moon-db")); assert str(rows()["Double"]["ends"]) == far
    call("POST","/inventory/ends/match",dict(software="Club tool",product="")); assert rows()["Own"]["product"] == ""

    # The page of the item and the overview say it. Something at rest or gone is left alone.
    def warned(ref):
        return [w["text"] for w in call("GET","/inventory")["item"][ref]["warnings"]]
    assert warned(host) == [f"Star OS 8 gets no more security updates since {past}, says endoflife.date."]
    assert host in {x.get("item") for x in call("GET","/overview?view=everything")["attention"]["rows"]}
    save(ref=host,action="life",life="retired",reason="Sold",anyway=True); assert "Dome host" not in rows() and warned(host) == []
    store("disable"); assert rows() == {}
# Only two kinds of requests exist, to one address, and only the product is in them.
seen = []


class Fake(httpx.BaseTransport):
    def handle_request(self, request):
        seen.append((request.method,str(request.url),request.content,request.headers.get("user-agent","")))
        return httpx.Response(200,json=dict(result=LINES["star-os"] if request.url.path.endswith("star-os") else LISTED))


real = httpx.Client
with patch("httpx.Client",lambda **k:real(transport=Fake(),**{x:v for x,v in k.items() if x != "verify"})):
    assert endoflife.versions("star-os")["releases"][2] == dict(name="8",ends=past,ended=True,newest="") and len(endoflife.products()) == 4
    for bad in ("../x","star os","a/b","https://x.invalid"):
        try:
            endoflife.versions(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
assert [s[:3] for s in seen] == [("GET","https://endoflife.date/api/v1/products/star-os",b""),("GET","https://endoflife.date/api/v1/products/",b"")]
for broken in (dict(label="x",releases=[dict(name="1",eolFrom="soon",isEol=False)]),dict(label="x",releases=[dict(name="1",eolFrom=None,isEol="no")])):
    with patch.object(endoflife,"fetch",lambda p:broken):
        try:
            endoflife.versions("x")
        except ValueError:
            continue
        raise AssertionError(broken)
print("PASS end dates come with their source, and unknown is said as unknown")
