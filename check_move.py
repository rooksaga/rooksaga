"""An invented cabin moves its help pages here. Nobody reads more than before, and a second run creates nothing."""
import base64
import io
import json
import os
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:chair",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",reader="reader",Kim="guest").items()}))
from api import app, connect

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:300])
    return r.json()


out = io.BytesIO(); Image.new("RGB",(4,4),"red").save(out,"PNG"); picture = base64.b64encode(out.getvalue()).decode()
steward = call("POST","/directory",dict(kind="user",name="Vega"))["id"]
cabin = call("POST","/knowledge/libraries",dict(name="Cabin guide",audience=["everyone"],opens=True))["library"]
FILE = [dict(id="lamp-en",title="The lamp",markdown="Turn it on.\n\n![The switch](switch.png)",language="en",address="/help/lamp",audience="guests",images={"switch.png":picture},owner="ignored"),
        dict(id="lamp-da",title="Lampen",markdown="Tænd den.",language="da",translation_of="lamp-en",address="/da/hjaelp/lampe",audience="guests"),
        dict(id="router",title="Router",markdown="It is at 192.168.7.1. The password is in the drawer.",audience="guests"),
        dict(id="keys",title="Keys",markdown="In the shed.",audience="members"),
        dict(id="old",title="Old page",markdown="No rule.")]
rules = {"guests":cabin}


def names(rows):
    return [dict(r,images=list(r.get("images",{}))) for r in rows]


def preview(rows=FILE, code=200, **v):
    d = call("POST","/knowledge/move/preview",dict(dict(source="Old wiki",rules=rules,articles=names(rows)),**v),code)
    return {r["id"]:r for r in d["rows"]} if code == 200 else d


def take(a, code=200, library=None, by="chair"):
    return call("POST","/knowledge/move",dict(source="Old wiki",library=library or rules.get(a.get("audience","")),article=a),code,by)


for who in ("reader","Kim"):
    call("POST","/knowledge/move/preview",dict(source="x",articles=names(FILE)),403,who); take(FILE[0],403,by=who); call("GET","/knowledge/move",code=403,by=who)
# Without a decision about a word, everything stays with the team.
closed = preview(rules={}); assert all(not r["readers"] and r["library"] is None and r["state"] == "new" for r in closed.values())
seen = preview(); assert seen["lamp-en"]["readers"] == ["All guests"] and seen["keys"]["readers"] == [] and seen["old"]["look"] == ["It has no access rule. It stays with the team."]
assert len(seen["router"]["look"]) == 2 and "inside your network" in seen["router"]["look"][0] and not seen["lamp-en"]["look"]
assert preview([dict(FILE[1])])["lamp-da"]["look"] == ["Its original is not in the file."]
assert "not in the file" in preview([dict(FILE[0],images={})])["lamp-en"]["look"][0]
preview([FILE[0],FILE[0]],422); preview(rules={"guests":str(uuid4())},code=422); preview([dict(id="x",title="y")],422); assert call("GET","/knowledge/articles")["latest"] == []

# Everything arrives as a draft. A failure leaves nothing behind.
take(dict(FILE[0],images={}),422); take(dict(FILE[0],images={"switch.png":"AAAA"}),422); assert call("GET","/knowledge/move")["moved"] == []
made = {a["id"]:take(a)["article"] for a in FILE}; latest = {a["article"]:a for a in call("GET","/knowledge/articles")["latest"]}
assert len(latest) == 5 and all(a["status"] == "draft" for a in latest.values()) and len({json.dumps(r) for r in call("GET","/knowledge/move")["moved"]}) == 5
where = call("GET","/knowledge/libraries"); assert where["of"][made["lamp-en"]] == cabin and set(where["team_only"]) == {made["keys"],made["old"]}

# A second run: nothing. A change at the source becomes a new draft version. A change on both sides is left alone.
assert {r["state"] for r in preview().values()} == {"same"} and take(FILE[0])["state"] == "same" and len(call("GET","/knowledge/articles")["latest"]) == 5
changed = dict(FILE[3],markdown="Under the stone."); assert preview([changed])["keys"]["state"] == "update" and take(changed)["article"] == made["keys"]


def publish(key, **v):
    a = call("GET",f"/knowledge/articles/{key}?revision="+str(next(x["revision"] for x in call("GET","/knowledge/articles")["latest"] if x["article"] == key)))
    return call("POST","/knowledge/articles",dict(article=key,revision=a["revision"],status="published",title=a["title"],markdown=a["markdown"],steward=steward,**v))


for key in ("lamp-en","lamp-da","keys","old"):
    publish(made[key])
again = dict(FILE[3],markdown="In the tree."); assert preview([again])["keys"]["state"] == "both" and "changed here" in take(again,409)["detail"]

# Guests read what they could read before, and nothing more. Translations lead to each other, pictures are there.
def guest(key, code=200):
    return call("GET","/reading/articles/"+made[key],code=code,by="Kim")
lamp = guest("lamp-en"); assert lamp["others"] == [dict(article=made["lamp-da"],language="da",title="Lampen")] and "/knowledge/images/" in lamp["html"]
image = lamp["html"].split('src="')[1].split('"')[0]; assert web.get(image,auth=("Kim",login)).status_code == 200
for key in ("router","keys","old"):
    guest(key,404)
both = call("GET","/knowledge/articles")["translations"]; assert both[made["lamp-da"]]["others"] == [dict(article=made["lamp-en"],language="en")]
# A translation that is for the team only is not mentioned to a guest.
call("POST",f"/knowledge/articles/{made['lamp-da']}/library",dict(before=cabin,library=cabin,team_only=True)); assert guest("lamp-en")["others"] == []
old = {m["id"]:m for m in call("GET","/knowledge/move")["moved"]}; assert old["lamp-en"] == dict(source="Old wiki",id="lamp-en",address="/help/lamp",article=made["lamp-en"])
print("PASS articles move with their audience, and nothing opens by accident")
