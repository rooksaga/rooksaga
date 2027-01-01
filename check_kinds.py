"""A kind of suggestion that the core has never heard of goes the whole way in an invented astronomy club, without a change in the core."""
import json
import os
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(chair="administrator",Robin="reviewer",Vega="reviewer").items()}))
from core import locations, proposals
from api import app, connect
from core.inventory import Change, change, snapshot

web = TestClient(app)
web.headers["X-Rooksaga"] = "1"


def call(method, path, body=None, code=200, by="chair"):
    r = web.request(method,path,auth=(by,login),json=body)
    assert r.status_code == code, (by,path,r.status_code,r.text[:400])
    return r.json()


def save(**v):
    return call("POST","/inventory",dict(reason="Checked",revision=call("GET","/inventory")["revision"])|v)["ref"]


def give(duty, party, by, *items):
    made = call("POST","/handover",dict(items=list(items),party=party,duty=duty))
    if not made["yours"]:
        call("POST","/handover/"+made["id"],dict(answer="yes"),by=by)


def motto(word, **more):
    """A kind that writes another purpose on a CI, with only the names that every kind has to have."""
    def apply(db, user, c, author, account, note):
        state = snapshot(db,user.tenant)
        old = state["item"][c["ref"]]
        saved = change(db,user,state,Change(revision=state["revision"],kind="item",ref=c["ref"],name=old["name"],category=old["category"],place=old["place"],fields=old["fields"],reason=c["motto"]),None)["ref"]
        return c["ref"], saved
    return SimpleNamespace(KIND=word,involved=lambda c:[c["ref"]],title=lambda state,c:f"{word}: {state['item'][c['ref']]['name']}",
                           rows=lambda state,c,responsible=True:[["Motto",c["motto"]]],warnings=lambda db,tenant,state,c:[],long=lambda c:False,apply=apply,**more)


def refused(kind, why):
    try:
        proposals.bring(kind)
    except ValueError as e:
        assert why in str(e), e
    else:
        raise AssertionError("brought: "+why)


def suggest(word, person, ref, said):
    return proposals.propose_pack(connect,tenant,person,"Desk","It fits","The club evening",lambda db,state,why:dict(kind=word,ref=ref,action="",reason=why,motto=said))["proposal"]


def way(key, ref, by, others, leads):
    """From the list to the accepted suggestion, as by who may decide, and not by anybody in others."""
    listed = next(p for p in call("GET","/proposals",by=by)["open"] if p["id"] == key)
    assert listed["may"] and listed["rows"] and listed["items"] == [dict(id=ref,name=call("GET","/inventory")["item"][ref]["name"])] and listed["warn"] == [], listed
    task = next(t for t in call("GET","/tasks",by=by)["tasks"] if t["key"] == "proposal:"+key)
    assert task["title"] == listed["what"] and task["page"] == "Proposals", task
    for person in others:
        call("POST","/proposals/"+key,dict(outcome="accepted"),403,person)
    shown = call("GET","/waiting/"+key,by=by)
    assert shown["may"] and shown["what"] == listed["what"] and shown["rows"] == listed["rows"] and not shown["long"], shown
    before = len(told)
    made = call("POST","/waiting/"+key,dict(outcome="accepted",seen=shown["seen"]),by=by)
    assert made["ref"] == ref and made["opens"] == [dict(page="Items",id=ref,name=call("GET","/inventory")["item"][ref]["name"]),*leads], made
    assert told[before:] == [(by,key,True)], told


call("GET","/auth/me",by="Vega")
robin = call("GET","/auth/me",by="Robin")["person"]["id"]
dome, mast = save(kind="item",name="Dome booking",category="Business service"), save(kind="item",name="Weather mast",category="Host")
give("owner",robin,"Robin",dome)

page = dict(page="Responsibilities",id=None,name="Responsibilities")
full = motto("motto",may=lambda rights,c:rights.has("owner",c["ref"]),leads=lambda db,tenant,c:[page],facts=lambda c:True,priced=lambda c:False)
told, before = [], dict(proposals.KINDS)
follow = lambda db,tenant,actor,proposal,accepted:told.append((actor,str(proposal),accepted))
try:
    proposals.AFTER.append(follow)
    without = motto("broken")
    del without.apply
    refused(without,"apply")
    assert "broken" not in proposals.KINDS
    proposals.bring(full)
    proposals.bring(motto("plain"))
    refused(motto("motto"),"already")
    for word in ("item","relation"):
        refused(motto(word),"already")

    # The assistant of a reviewer suggests only what this person may decide, and the kind says that.
    way(suggest("motto","Robin",dome,"Look up"),dome,"Robin",["Vega"],[page])
    assert call("GET","/inventory")["item"][dome]["reason"] == "Look up"

    # One that left out all optional names is for those who keep the records, and adds no page of its own.
    key = suggest("plain","chair",mast,"Measure the wind")
    assert not proposals.priced(dict(kind="plain")) and not proposals.facts(dict(kind="plain")) and not proposals.overtaken(None,tenant,dict(kind="plain"))
    way(key,mast,"chair",["Robin","Vega"],[])
    assert call("GET","/inventory")["item"][mast]["reason"] == "Measure the wind"

    # A kind may put its page first: after new locations the list of them opens, and then what stands there.
    key = locations.propose(connect,tenant,"chair","Desk",[locations.Location(name="Hill",type="Site")],[locations.There(ci=mast,location="Hill")],"It stands there","The club evening")["proposal"]
    made = call("POST","/waiting/"+key,dict(outcome="accepted",seen=call("GET","/waiting/"+key)["seen"]))
    assert made["opens"] == [dict(page="Locations",id=None,name="Locations"),dict(page="Items",id=mast,name="Weather mast")], made
finally:
    proposals.AFTER.remove(follow)
    for word in set(proposals.KINDS)-set(before):
        del proposals.KINDS[word]
print("PASS a new kind of suggestion needs no change in the core")
