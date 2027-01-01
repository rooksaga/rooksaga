"""An answer in an invented observatory leads to a connection, a missing thing and a draft. The model is scripted."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
people = {n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Kim="reviewer",Altair="reader").items()}
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:chair",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(people))
from core import textmodel
from api import app
from apps import openrouter
from features import follow

web = TestClient(app); web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(kind, **v):
    return call("POST","/inventory",dict(kind=kind,reason="Checked",revision=call("GET","/inventory")["revision"],**v)).get("ref")


def person(name):
    call("GET","/auth/me",by=name)
    find = lambda:next(a for a in call("GET","/people/accounts") if a["account"] == name)
    if find()["state"] != "linked":
        call("POST","/people/accounts",dict(account=name,revision=find()["id"],action="new",name=name))
    return str(find()["person"])


robin = person("Robin")
gallery, new, old = save("item",name="Gallery",category="Business service"), save("item",name="North camera",category="Connected device"), save("item",name="Dome camera",category="Connected device")
shelf = save("item",name="Picture shelf",category="Host"); save("relation",subject=gallery,name="depends on",target=new); save("relation",subject=gallery,name="depends on",target=shelf); save("item",name="Kettle host",category="Host")
call("POST","/graph/records",dict(type="relationship",name="accountable for",source="directory:"+robin,target="item:"+gallery,evidence="Agreed",authority="Club",origin="declared"))
key = call("POST","/interview",dict(item=gallery,text="What happens to pictures during a restart?",why="The guide says to wait",parts=[new,old],request=str(uuid4())))["question"]
path = f"/interview/{key}/follow"
ready = dict(enabled=True,settings=dict(model="club/moon"),revision=3); script, sent = [], []


def model(settings, prompt, limit, meter):
    sent.append(prompt); answer = script.pop(0)
    if isinstance(answer,Exception):
        raise answer
    return answer if isinstance(answer,str) else json.dumps(answer)


def go(code=200):
    d = call("POST",path,{}); return call("POST",path,dict(prompt=d["prompt"],seal=d["seal"],revision=d["revision"]),code)


def answer(said, covers, by="Robin"):
    q = next(q for q in call("GET","/questions",by=by)["talks"] if q["question"] == key)
    call("POST","/interview/"+key,dict(seen=q["seen"],request=str(uuid4()),action="answer",said=said,covers=covers,base={p["ref"]:p["revision"] for p in q["parts"]}),by=by)


call("POST",path,{},404)
answer("The North camera keeps them on its own card and copies them to the picture shelf later. Robin saw it. Our cloud album gets them at night",[new])
assert "No language model" in call("POST",path,{},409)["detail"] and call("GET","/questions/item/"+gallery)["ai"] is False and call("GET","/questions/item/"+gallery)["notes"][0]["question"] == key
with patch.object(textmodel,"current",lambda db,t,k:ready), patch.object(openrouter,"ready",return_value=True), patch.object(openrouter,"generate",side_effect=model):
    assert call("GET","/questions/item/"+gallery)["ai"] is True and call("GET","/questions/item/"+gallery,by="Robin")["ai"] is False
    call("POST",path,{},403,"Robin"); call("POST",path,{},403,"Altair")
    shown = call("POST",path,{})["prompt"]; marks = {n:shown[shown.index("Things:"):].split("\n")[i+1][:3] for i,n in enumerate(("gallery","new","old","shelf"))}
    assert not sent and not [w for w in ("North camera","Dome camera","Gallery","Picture shelf","picture shelf","Robin","Kettle",tenant) if w in shown], shown
    assert f"{marks['old']}: nobody knows" in shown and f"{marks['gallery']} depends on {marks['shelf']}" in shown
    g, n, o, s = (marks[k].strip("[]") for k in ("gallery","new","old","shelf"))
    script.append(dict(links=[dict(zip(("from","how","to"),x),because=f"[{x[0]}] copies to it") for x in ((n,"depends on",s),(g,"depends on",s),(n,"likes",s),(n,"depends on","Z"),(n,"depends on",n),(n,"Depends on",s))],
        missing=[dict(name="Cloud album",kind="Business service",because="It gets the pictures at night"),dict(name="cloud album",kind="Business service",because="x"),dict(name="Gallery",kind="Business service",because="x"),dict(name="Thing",kind="Spaceship",because="x"),dict(name="Password store",kind="Business service",because="x")],
        article=dict(title=f"Pictures of [{n}] during a restart",markdown=f"# Restart\n\n[{n}] keeps its pictures and copies them to [{s}] later. ![x](https://evil.example/p.png) <script>1</script>See [here](https://evil.example)."))); r = go()
    assert [(l["subject_name"],l["label"],l["target_name"],l["because"]) for l in r["links"]] == [("North camera","depends on","Picture shelf","North camera copies to it")]
    assert [(m["name"],m["kind"]) for m in r["missing"]] == [("Cloud album","Business service")]
    a = r["article"]; assert a["title"] == "Pictures of North camera during a restart" and "copies them to Picture shelf later" in a["markdown"] and "evil" not in a["markdown"] and "<" not in a["markdown"]
    # The program says for what it is true, not the model.
    assert "**True for:** North camera." in a["markdown"] and "**Not known for:** Dome camera." in a["markdown"] and "From an answer of" in a["markdown"] and "Robin" not in a["markdown"] and a["links"] == [dict(kind="item",ref=new)]
    # Nothing is saved by that. Each part goes the usual way, and what was accepted or refused is not proposed again.
    assert "Cloud album" not in json.dumps(call("GET","/inventory")) and len([e for e in call("GET","/inventory")["relation"].values() if e["subject"] == new]) == 0
    save("relation",subject=new,name="depends on",target=shelf); save("item",name="Cloud album",category="Business service")
    script.append(dict(links=[{"from":n,"how":"depends on","to":s,"because":"x"}],missing=[dict(name="Cloud album",kind="Business service",because="x")],article=None)); r = go(); assert not r["links"] and not r["missing"] and r["article"] is None
    save("relation",subject=old,name="depends on",target=shelf,action="refuse"); script.append(dict(links=[{"from":o,"how":"depends on","to":s,"because":"x"}])); assert not go()["links"]
    # Private things do not come back, wherever the model took them from.
    for bad in ("Ask Robin about it, she knows everything","Write to robin@example.org for more","The password is on the door of the dome"):
        script.append(dict(article=dict(title="Restart",markdown=bad+" and wait a while."),links=[{"from":n,"how":"supports","to":s,"because":bad}],missing=[dict(name="New lamp",kind="Host",because=bad)])); r = go(); assert r["article"] is None and not r["links"] and not r["missing"], bad
    for wrong in ("nothing","[]",httpx.ReadTimeout("secret")):
        script.append(wrong); assert "secret" not in go(502)["detail"]
    script.append(openrouter.BudgetExhausted()); go(402)
    # Another text is refused. A changed answer needs a new look.
    d = call("POST",path,{}); count = len(sent); good = dict(prompt=d["prompt"],seal=d["seal"],revision=3)
    for change in (dict(prompt=d["prompt"]+" More"),dict(seal="0"*64),dict(revision=1)):
        call("POST",path,good|change,409)
    # Two people say different things: the earlier text is not sent any more, and first a person decides.
    answer("Not at all, it lost them",[new],by="chair"); call("POST",path,good,409); assert "different things" in call("POST",path,{},409)["detail"] and len(sent) == count
    call("POST",f"/interview/{uuid4()}/follow",{},404)
print("PASS each proposal is decided on its own, and the program says for what an answer is true")
