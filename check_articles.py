"""Integration checks with a fictional birdwatching group and simulated AI."""
import base64
import io
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

tenant,token=uuid4().hex,uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:editor",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:{"tenant":tenant if n!="guest" else "other","token":token,
                                          "role":"agent" if n=="helper" else "reviewer"}
                                      for n in ("editor","guest","reader","helper")}))
from api import app
from core.articles import render
client=TestClient(app)
url="/knowledge/articles"
headers={"X-Rooksaga":"1"}
assert client.get(url).status_code==401
client.auth=("editor",token)


def post(path,body,code=200):
    response=client.post(path,headers=headers,json=body)
    assert response.status_code==code,(path,response.status_code)
    return response.json()


def save(**changes):
    global draft
    result=post(url,dict(draft,**changes))
    draft.update(result)
    draft.pop("uploads",None)


def published():
    return client.get(url).json()["published"]


image=io.BytesIO()
Image.new("RGB",(25,25),"navy").save(image,format="PNG")
identifier=uuid4().hex
media="/knowledge/images/"+identifier
text="## Setup\n\n**Bird camera**\n\n| Part | Test |\n|---|---|\n| Lens | Clear |\n\n![Camera diagram]("+media+")\n\n<script>bad()</script>"
draft=dict(revision=0,status="draft",title="Garden camera",markdown=text,
           review_on="2001-01-01",uploads={identifier:base64.b64encode(image.getvalue()).decode()},
           links=[{"kind":"class","ref":"Host","inherit":True}])
post(url,dict(draft,links=[{"kind":"item","ref":"unknown"}]),422)
post(url,dict(draft,uploads={identifier:"AAAA"}),422)
post(url,dict(draft,uploads={}),422)
for src in ("https://camera.invalid/a.png","//camera.invalid/t","file.png"):
    post("/knowledge/preview",{"markdown":"![lens]("+src+")"},422)
html=post("/knowledge/preview",{"markdown":text})["html"]
# Where a picture can stand: after each block, and inside a point of a list, never in a sentence or a table.
where=lambda markdown:post("/knowledge/preview",{"markdown":markdown})["spots"]
assert where("One\nstill one\n\n\nTwo") == [dict(start=0,end=2,indent=0,points=[]),dict(start=4,end=5,indent=0,points=[])] and where("") == []
steps=where("1. Open it\n2. Wait\n   a bit\n\n   more\n\n| a |\n|---|\n| b |\n")
assert steps == [dict(start=0,end=5,indent=0,points=[dict(start=0,end=1,indent=3),dict(start=1,end=5,indent=3)]),dict(start=6,end=9,indent=0,points=[])], steps
assert len(where("```\n\nno place in here\n\n```\n\n> said\n\n---\n## End")) == 4
assert "<script>" not in html and "<table>" in html and "<strong>" in html
# A column on the right says so without a style of its own, which a browser would refuse (policy.py).
assert "style=" not in (sided:=render("| Part | Count |\n|---|---:|\n| Lens | 2 |")[0]) and sided.count('data-side="right"')==2
save()
path=url+"/"+draft["article"]
assert not published() and client.get(path).status_code==404
assert client.get(path+"?revision=1").json()["html"]==html
client.auth=("reader",token)
assert client.get(media).status_code==404 and client.get(path+"?revision=1").status_code==404
post(url,draft,403)
assert client.get(path+"/history").status_code==403
client.auth=("editor",token)
post(url,dict(draft,status="published"),422)
member=post("/directory",dict(name="Sparrow",kind="user"))["id"]
team=dict(name="Bird club",kind="group",members=[member])
owner=post("/directory",team)["id"]
post("/directory",dict(team,name="Duplicate",members=[owner]),422)
post("/directory",dict(team,name="Other",members=[str(uuid4())]),422)
client.auth=("reader",token)
post("/directory",team,403)
client.auth=("guest",token)
assert not client.get(url).json()["directory"]
client.auth=("editor",token)
draft.update(steward=owner,cadence=90)
post(url,dict(draft,status="published",expires="2001-01-01"),422)
save(status="published")
article=published()[0]
assert article["approved_by"] and article["cadence"]==90 and not article["overdue"]
post(url,dict(draft,revision=1),409)
save(markdown="Revised instructions")
client.auth=("reader",token)
assert client.get(path).json()["revision"]==2
assert client.get(media).headers["content-type"]=="image/png"
assert client.get(path+"?revision=3").status_code==404
client.auth=("guest",token)
assert not published() and client.get(media).status_code==404 and client.get(path).status_code==404
client.auth=("editor",token)
save(status="archived")
assert not published()
client.auth=("reader",token)
assert client.get(media).status_code==404
client.auth=("editor",token)
save()
save(status="published")
assert len(client.get(path+"/history").json())==6
post("/collections",dict(source="Garden",batch="1",rows=[dict(service_id="1",name="Bird camera")]))
target=client.get("/observations").json()[0]["id"]
review=dict(answer="Ask the bird club",proposal="Bird club",confirmed=True)
decision=post(f"/observations/{target}/reviews",review)["id"]
with patch("core.textmodel.current",return_value=dict(enabled=True,revision=7,settings={"model":"club/birds"})),patch("apps.openrouter.ready",return_value=True),patch("apps.openrouter.generate",return_value="## Review") as ai:
    route="/knowledge/proposal"
    initial=post(route,{"decision_id":decision})
    assert not ai.called and initial["app"]==client.get("/inventory").json()["ai"]=="OpenRouter", "people are told who reads what they send"
    args=dict(decision_id=decision,confirmed=True,revision=7,prompt=initial["prompt"])
    post(route,dict(args,prompt="edited"),409)
    assert post(route,args)["markdown"]=="## Review"
    assert ai.call_count==1 and len(client.get(path+"/history").json())==6
    post(f"/observations/{target}/reviews",dict(review,confirmed=False))
    post(route,args,409)
    route="/knowledge/analysis"
    ids=[draft["article"]]
    client.auth=("reader",token)
    post(route,dict(articles=ids),403)
    client.auth=("editor",token)
    post(route,dict(articles=ids*2),409)
    first=post(route,dict(articles=ids))
    assert "unanswered" in first["prompt"] and ai.call_count==1
    other=post(url,dict(revision=0,status="published",title="Nest",markdown="Keep camera off",steward=member))
    ids.append(other["article"])
    pair=post(route,dict(articles=ids))
    assert "contradictions" in pair["prompt"]
    request=dict(articles=ids,prompt=pair["prompt"],revision=7,confirmed=True)
    assert post(route,request)["suggestion"]=="## Review"
    save(status="published")
    post(route,request,409)
    assert ai.call_count==2
print("PASS articles")

service=post("/inventory",dict(revision=0,kind="item",name="Telescope time",
             category="Technical service",reason="Observe stars"))["ref"]
scope="/knowledge/scopes"
post(scope,dict(service=service,steward=owner))
evenings=post(scope,dict(service=service,offering="Evening"))["id"]
article=dict(revision=0,title="Viewing",markdown="Align scope",scope=evenings,
             links=[dict(kind="item",ref=service)],status="published",cadence=30,steward=owner)
post(url,dict(article,steward=member),409)
post(url,dict(article,links=[]),422)
key=post(url,article)["article"]
graph=client.get("/knowledge/graph").json()
assert all(e["source"] in graph["nodes"] and e["target"] in graph["nodes"] for e in graph["edges"])
assert any(e["source"]=="article:"+key and e["target"]=="directory:"+owner and e["inherited"] for e in graph["edges"])
assert any(e["relation"]=="member of" for e in graph["edges"])
route="/graph/records"
def govern(**values):
    return dict(authority="Sky club",evidence="Reviewed club charter",**values)

def entity(kind,name,**extra):
    return "entity:"+post(route,govern(type="entity",kind=kind,name=name,**extra))["id"]

org=entity("Organization","Telescope club")
unit=entity("Organizational unit","Visitors")
person=entity("Person","Sky guide")
login=entity("User account","Guide account")
role=entity("Role","Session coordinator")
post(route,govern(type="relationship",source=person,name="signs in as",target=login))
post(route,govern(type="relationship",source=unit,name="belongs to",target=org))
post(route,govern(type="relationship",source=person,name="belongs to",target=unit))
offering="item:"+evenings.replace("-","")
assert graph["nodes"][offering]["parent_service"]=="item:"+service
post(route,govern(type="portfolio",target=offering,outcome="Weekend viewing",criticality="Moderate"))
post(route,govern(type="assignment",role=role,source=person,target=offering,until="2099-01-01"))
post(route,govern(type="assignment",role=role,source=person,target=offering,until="2099-01-01"),422)
verify=govern(type="verification",source=offering,target="item:"+service,name="offering of",confidence=90)
post(route,verify,409)
basis=next(e["basis"] for e in graph["edges"] if e["source"]==offering and e["relation"]=="offering of")
post(route,dict(verify,basis=basis))
post(route,govern(type="relationship",source=unit,name="may use",target="item:missing"),422)
data=client.get("/graph").json()
assert data["nodes"][offering]["portfolio"]["criticality"]=="Moderate"
assert any(e.get("review",{}).get("confidence")==90 for e in data["edges"])
assert any(e.get("role")==role for e in data["edges"])
service_account=entity("Service account","Sky automation")
client.auth=("reader",token)
suggest=url+"/"+key+"/suggest"
change=dict(markdown="Check focus",revision=1,rationale="Clarify first step")
post(suggest,change,403)
with patch.dict(os.environ,KNOWLEDGE_AGENT="basic:helper"):
    client.auth=("helper",token)
    post(suggest,change,403)
    assert client.get("/graph").status_code==403
    client.auth=("editor",token)
    agent=entity("Agent","Sky helper",binding="default")
    post(route,govern(type="relationship",source=agent,name="uses account",target=service_account))
    client.auth=("helper",token)
    assert client.get("/graph").status_code==200
    assert client.get("/inventory").status_code==403
    post(suggest,change,403)
    client.auth=("editor",token)
    grant=govern(type="delegation",source=agent,target="article:"+key,until="2099-01-01",policy="Propose draft")
    post(route,dict(grant,until="2000-01-01"),422)
    saved=post(route,grant)
    client.auth=("helper",token)
    post(suggest,dict(change,status="published"),422)
    post(suggest,change)
    post(suggest,change,409)
    client.auth=("editor",token)
    assert client.get("/graph/manage").json()["drafts"][0]["delegation"]==saved["id"]
    post(route,dict(grant,**saved,active=False))
    post(route,dict(grant,**saved,active=False),409)
    client.auth=("helper",token)
    post(suggest,change,403)
assert client.get("/graph").status_code==403
client.auth=("reader",token)
assert client.get(url+"/"+key).json()["markdown"]=="Align scope"
client.auth=("editor",token)
assert client.get(url+"/"+key+"/history").json()[0]["status"]=="draft"
post(scope,dict(service=service,steward=member,revision=1))
assert "assignment changed" in client.get("/knowledge/graph").json()["nodes"]["article:"+key]["flags"]
client.auth=("guest",token)
assert "article:"+key not in client.get("/knowledge/graph").json()["nodes"]
print("PASS stewardship, graph and attributed suggestions")
client.auth=("editor",token)
inv=client.get("/inventory").json()
post("/inventory",dict(revision=inv["revision"],kind="item",ref=service,name="Sky time",
             category="Technical service",reason="Observe stars"))
changed=client.get("/graph").json()
assert any(e.get("review",{}).get("stale") for e in changed["edges"])
assert len([n for n in changed["nodes"].values() if n.get("parent_service")=="item:"+service])==1
assert all(e["source"] in changed["nodes"] and e["target"] in changed["nodes"] for e in changed["edges"])
branch=entity("Organizational unit","Guides")
sub=entity("Organizational unit","Weekend guides")
post(route,govern(type="relationship",source=sub,name="belongs to",target=branch))
post(route,govern(type="relationship",source=branch,name="belongs to",target=sub),422)
client.auth=("reader",token)
post(route,govern(type="entity",kind="Role",name="Instructor"),403)
assert "history" not in client.get("/graph/manage").json()
print("PASS graph integrity, stale reviews and hierarchy")
