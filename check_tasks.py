"""An invented stargazing club. Each person sees what waits for them and why, and nothing they should not."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

tenant, token = uuid4().hex, uuid4().hex
roles = {"chair":"administrator","Robin":"reviewer","Kim":"reviewer","Vega":"reviewer","Altair":"reader","helper":"agent"}
accounts = {n:dict(tenant=tenant,token=token,role=r) for n,r in roles.items()}
accounts["elsewhere"] = dict(tenant="other-"+tenant,token=token,role="administrator")
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:nobody",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts),GRAPH_AGENTS=json.dumps({"camera":"basic:helper"}))
from fastapi.testclient import TestClient
from api import app, connect
from core.rights import Principal

client = TestClient(app)
today, now = date.today(), datetime.now(timezone.utc)


def call(name, method, path, body=None, code=200):
    r = client.request(method,path,auth=(name,token),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (name,path,r.status_code,r.text)
    return r.json()


def post(path, body, code=200, by="chair"):
    return call(by,"POST",path,body,code)


def every(name):
    return call(name,"GET","/tasks")["tasks"]


def mine(name):
    return {t["key"]:t for t in every(name) if t["mine"] and not t["later"]}


def titles(name):
    return sorted(t["title"] for t in mine(name).values())


def save(kind, **values):
    revision = call("chair","GET","/inventory")["revision"]
    return post("/inventory",dict(revision=revision,kind=kind,reason="Checked",**values)).get("ref")


def item(name, category):
    return save("item",name=name,category=category)


def link(a, name, b, **k):
    return save("relation",subject=a,name=name,target=b,**k)


def owner(person, ref, origin="declared", **k):
    return post("/graph/records",dict(type="relationship",name="accountable for",source="directory:"+person,target="item:"+ref,
                                      evidence="Agreed at the club evening",authority="Club",origin=origin,**k))


def retire(record, person, ref, origin="declared"):
    post("/graph/records",dict(type="relationship",name="accountable for",source="directory:"+person,target="item:"+ref,origin=origin,
                               evidence="No longer",authority="Club",id=record["id"],revision=record["revision"],active=False))


def article(title, steward="", status="published", links=(), **k):
    made = post("/knowledge/articles",dict(revision=0,status=status,title=title,markdown="Steps for "+title,steward=steward,
                links=[dict(kind="item",ref=r) for r in links],**k))
    return made["article"]


def age(key, days):
    """The calendar moves on: the same revision content, due some days ago."""
    with connect() as db:
        db.execute("""INSERT INTO knowledge_revision(tenant,article,revision,title,markdown,status,links,images,review_on,note,author,steward,cadence,approved_by,scope)
            SELECT tenant,article,revision+1,title,markdown,status,links,images,CURRENT_DATE-%s,note,author,steward,cadence,approved_by,scope
            FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1""",(days,tenant,key))


people = {n:call(n,"GET","/auth/me")["person"]["id"] for n in ("chair","Robin","Kim","Vega","Altair")}
assert not every("chair") and not every("Robin")
# Here a responsibility only says who gets a task. What it allows beyond that is in check_decides.py.
post("/duties/decides",dict(decides=False),403,"Robin"); post("/duties/decides",dict(decides=False))

# An overdue article reaches its steward and nobody else.
guide = article("Setting up the telescope",people["Robin"],cadence=90)
other = article("Cleaning mirrors",people["Kim"],cadence=90)
age(guide,3); age(other,2)
assert titles("Robin") == ["Setting up the telescope"] and titles("Kim") == ["Cleaning mirrors"]
assert not every("Vega") and not every("elsewhere") and not mine("chair")
assert {t["title"] for t in every("chair")} == {"Setting up the telescope","Cleaning mirrors"}
key = "article:"+guide
t = mine("Robin")[key]
assert t["overdue"] and t["since"] == (today-timedelta(days=3)).isoformat() and "Robin keeps this article up to date" in t["why"]
call("helper","GET","/tasks",code=403); call("helper","POST","/tasks/still-correct",dict(article=guide,revision=2),403)

# Robin says it is correct. That is a statement; an administrator saves it, on exactly this revision.
post("/tasks/still-correct",dict(article=guide,revision=2),403,"Robin")
agree = dict(key=key,version="2",action="agree")
post("/tasks",agree,409,"Kim"); post("/tasks",dict(agree,version="1"),409,"Robin"); post("/tasks",agree,by="Robin")
assert key not in mine("Robin") and "Robin checked it" in mine("chair")[key]["why"]
post("/tasks/still-correct",dict(article=guide,revision=1),409)
post("/tasks/still-correct",dict(article=guide,revision=2))
assert not mine("chair") and key not in {t["key"] for t in every("chair")}
latest = next(a for a in call("chair","GET","/knowledge/articles")["published"] if a["article"] == guide)
assert latest["revision"] == 3 and latest["review_on"] == (today+timedelta(days=90)).isoformat() and latest["approved_by"] == "chair"
assert call("chair","GET","/knowledge/articles/"+guide)["markdown"] == "Steps for Setting up the telescope"
# A change after the statement brings the question back.
age(guide,1); post("/tasks",dict(agree,version="4"),by="Robin"); age(guide,1)
assert key in mine("Robin")
post("/tasks/still-correct",dict(article=guide,revision=5))

# Without an interval the next date must be chosen.
once = article("Winter opening",people["Robin"],review_on=today.isoformat())
age(once,1)
post("/tasks/still-correct",dict(article=once,revision=2),422)
post("/tasks/still-correct",dict(article=once,revision=2,review_on=today.isoformat()),422)
post("/tasks/still-correct",dict(article=once,revision=2,review_on=(today+timedelta(days=30)).isoformat()))
assert not mine("Robin")

# Later hides it for one person until then. It stays due.
k2 = "article:"+other
later = dict(key=k2,version="2",action="later")
for until in (None,today.isoformat(),(today+timedelta(days=400)).isoformat()):
    post("/tasks",dict(later,until=until),422,"Kim")
post("/tasks",dict(later,until=(today+timedelta(days=7)).isoformat()),by="Kim")
assert not mine("Kim") and [t["later"] for t in every("Kim")] == [(today+timedelta(days=7)).isoformat()]
assert next(a for a in call("chair","GET","/knowledge/articles")["published"] if a["article"] == other)["overdue"]
call("Altair","POST","/tasks",dict(later,until=(today+timedelta(days=7)).isoformat()),403)
post("/tasks/still-correct",dict(article=other,revision=2))

# Without a steward: the administrators, then the last line of the rules once it names somebody.
draft = article("Star party",status="draft")
dk = "article:"+draft
assert "no active steward" in mine("chair")[dk]["why"] and not every("Vega")
empty = post("/directory",dict(kind="group",name="Empty team"))["id"]
stranger = post("/directory",dict(kind="user",name="Never here"))["id"]
team = post("/directory",dict(kind="group",name="Night team",members=[people["Vega"],stranger]))["id"]
def last(party, code=200, by="chair"):
    post("/assign",dict(revision=call("chair","GET","/assign")["revision"],lines=[],rest=dict(party=party)),code,by)


last(empty,422); last(stranger,422); last(team,403,"Vega"); last(team)
assert titles("Vega") == ["Star party"] and not mine("chair") and mine("Vega")[dk]["for"] == "Night team"
# The last person who can sign in cannot leave the group of the last rule, in any way.
vega = dict(id=people["Vega"],revision=1,kind="user",name="Vega")
post("/directory",dict(vega,active=False),422)
post("/directory",dict(id=team,revision=1,kind="group",name="Night team",members=[stranger]),422)
post("/directory",dict(id=team,revision=1,kind="group",name="Night team",members=[people["Vega"]],active=False),422)
link_row = next(a for a in call("chair","GET","/people/accounts") if a["account"] == "Vega")
post("/people/accounts",dict(account="Vega",revision=link_row["id"],action="unlink"),422)
assert titles("Vega") == ["Star party"]
post("/directory",dict(id=team,revision=1,kind="group",name="Night team",members=[people["Vega"],people["Kim"],stranger]))
# In a group, the first to take it is shown.
take = dict(key=dk,version="1",action="take")
post("/tasks",take,by="Vega"); post("/tasks",take,409,"Kim")
assert mine("Kim")[dk]["taken_name"] == "Vega" and mine("Vega")[dk]["you_took"] and not mine("Kim")[dk]["you_took"]
post("/tasks",dict(take,action="release"),by="Kim"); post("/tasks",take,by="Kim")
# A steward who never signed in would never see it.
silent = article("Old charts",stranger,status="draft")
assert "cannot sign in here" in mine("Vega")["article:"+silent]["why"]
for a in (draft,silent):
    row = next(x for x in call("chair","GET","/knowledge/articles")["latest"] if x["article"] == a)
    post("/knowledge/articles",dict(article=a,revision=row["revision"],status="archived",title=row["title"],markdown="x"))
assert not mine("Vega") and not mine("Kim")

# Discovery results follow the services. The reasons say how.
server, machine = item("Dome server","Host"), item("Camera computer","Virtual machine")
booking, album, shop = (item(n,"Technical service") for n in ("Telescope booking","Star album","Club shop"))
link(machine,"runs on",server); needs = link(booking,"depends on",machine)
reported = [dict(provider="proxmox",connection="dome",run=None,findings=[],
                 missing=[dict(ref="r1",item=server,item_name="Dome server",missed=2,last_seen=now-timedelta(days=1))])]
first = owner(people["Robin"],booking)
with patch("core.findings.sources",return_value=reported):
    assert not mine("Vega") and "Robin looks after Telescope booking, which relies on Dome server" in mine("Robin")["missing:r1"]["why"]
    assert mine("Robin")["missing:r1"]["services"] == 1
    # A suggestion is not an owner. A confirmed owner of the item itself comes first.
    hint = owner(people["Kim"],server,"inferred")
    assert "missing:r1" in mine("Robin") and not mine("Kim")
    retire(hint,people["Kim"],server,"inferred")
    own = owner(people["Kim"],server)
    assert "missing:r1" in mine("Kim") and not mine("Robin")
    retire(own,people["Kim"],server)
    assert "missing:r1" in mine("Robin")
    # Three services with different owners: one task, for the last line of the rules.
    link(album,"depends on",machine); link(shop,"depends on",machine)
    second, third = owner(people["Kim"],album), owner(people["chair"],shop)
    assert "different owners: Club shop, Star album, Telescope booking" in mine("Vega")["missing:r1"]["why"]
    assert not mine("Robin") and sum(t["key"] == "missing:r1" for t in every("chair")) == 1
    retire(second,people["Kim"],album); retire(third,people["chair"],shop)
    assert "missing:r1" in mine("Robin")
    link(booking,"depends on",machine,action="undo")
    assert mine("Vega")["missing:r1"]["why"] == "Night team helps through the rule “Everything else”" and not mine("Robin")
    # Waiting too long reaches the last line of the rules as well.
    link(booking,"depends on",machine)
    reported[0]["missing"][0]["last_seen"] = now-timedelta(days=20)
    assert "missing:r1" in mine("Robin") and "more than two weeks" in mine("Vega")["missing:r1"]["why"]
    post("/tasks",dict(key="missing:r1",version="2",action="take"),by="Robin")
    assert "missing:r1" in mine("Robin") and not mine("Vega")
    # New records are one task, however many there are.
    reported[0]["missing"] = []
    reported[0]["findings"] = [dict(ref=f"n{i}",name=f"Guest {i}",source="pve_qemu",external=str(i),fields=dict(cpu_count=2),action="create",reason="New",first_seen=now,changed=now) for i in range(24)]
    fresh = mine("Vega")
    assert len(fresh) == 1 and next(iter(fresh.values()))["count"] == 24 == len({c["question"] for c in next(iter(fresh.values()))["cards"]})
    # New details of machines that are known already are one decision too, and it says what is new.
    from core import findings
    from core.inventory import snapshot as plain
    def linked(db, who):
        state = plain(db,who)
        if who == tenant:
            for i,ref in enumerate((server,machine)):
                state["source"][f"k{i}"] = dict(raw=dict(cpu_count=2,power_state="running"),fields=dict(cpu_count=2),feed="Proxmox",provider="Proxmox",name="x",source="pve_qemu",actor="guide",observed=now-timedelta(days=9)); state["link"][f"k{i}"] = dict(target=ref,action="link")
        return state
    known = lambda i,action="refresh",reason="New details of a CI that you know",**f: dict(ref=f"k{i}",name="x",source="pve_qemu",external=str(i),action=action,reason=reason,fields=dict(cpu_count=2)|f,first_seen=now-timedelta(days=9),changed=now)
    with patch("core.tasks.snapshot",linked):
        reported[0]["findings"] = [known(0,mac="02:00:00:00:00:01"),known(1,mac="02:00:00:00:00:02")]
        one, = [t for t in every("chair") if t["kind"] == "finding"]
        assert one["title"].startswith("Update 2 CIs with what Proxmox") and one["count"] == 2 and "same as before" in one["ask"] or "more than your inventory" in one["ask"] and one["since"] == today.isoformat(), one
        assert [[v for v in c["values"] if v["attribute"] == "mac"] for c in one["cards"]] == [[dict(attribute="mac",before=None,after=f"02:00:00:00:00:0{i}")] for i in (1,2)] and one["version"] == findings.mark(reported[0]["findings"])
        reported[0]["findings"][1] = known(1,cpu_count=4); two, = [t for t in every("chair") if t["kind"] == "finding"]
        assert "new values" in two["ask"] and two["version"] != one["version"] and dict(attribute="cpu_count",before=2,after=4) in two["cards"][1]["values"], two
        # What is not sure stays a question of its own, in words that a person understands.
        reported[0]["findings"][1] = known(1,"review","It has the same MAC address as Copy. Is it the same machine, or was one copied from the other",mac="02:00:00:00:00:01")
        sure, twin = sorted((t for t in every("chair") if t["kind"] == "finding"),key=lambda t:t["key"])
        assert sure["title"] == "Update “Dome server” with 1 new detail?" and twin["cards"][0]["doubt"].endswith("Is it the same machine, or was one copied from the other?") and twin["cards"][0]["values"] and not twin["cards"][0]["sure"]
assert not mine("Vega")

# A resting item comes back to the person who promised to look again.

save("item",action="life",ref=shop,life="dormant",until=(today+timedelta(days=30)).isoformat(),party=people["Kim"])
assert not mine("Kim")
with connect() as db:
    db.execute("""INSERT INTO inventory_revision(tenant,kind,ref,body,actor) SELECT tenant,kind,ref,
        jsonb_set(body,'{life,until}',to_jsonb((CURRENT_DATE)::text)),actor FROM inventory_revision
        WHERE tenant=%s AND kind='item' AND ref=%s ORDER BY revision DESC LIMIT 1""",(tenant,shop))
rest = mine("Kim")["state:"+shop]
assert rest["title"] == "Club shop" and rest["ask"].startswith("Dormant until now") and "Kim was chosen" in rest["why"]
save("item",action="life",ref=shop,life="dormant",until=(today+timedelta(days=30)).isoformat(),party=people["Kim"])
assert not mine("Kim") and not mine("Vega")

# Two records with one local ID, and a sign-in that needs a decision.
for source in ("Club list","Door list"):
    post("/collections",dict(source=source,batch="1",rows=[dict(service_id="7",name="Gallery")]))
assert mine("Vega")["same:evidence"]["count"] == 1 and mine("Vega")["same:evidence"]["stays"]
pair = call("chair","GET","/identity")[0]
post("/identity",dict(first=pair["first"],second=pair["second"],previous_id=0,outcome="separate"))
assert "same:evidence" not in mine("Vega")
accounts["robin.star"] = dict(tenant=tenant,token=token,role="reader")
with patch.dict(os.environ,ACCOUNTS=json.dumps(accounts)):
    from core.people import arrive
    arrive(connect,Principal(tenant,"robin.star","robin.star","reader",None),"reader")
assert mine("chair")["sign-ins"]["count"] == 1 and "sign-ins" not in mine("Vega")
# What only administrators decide cannot be passed on. Everything else can.
stay = mine("chair")["sign-ins"]; assert {t["kind"] for t in mine("chair").values() if t.get("stays")} == {"sign-in"}
post("/handover",dict(task=stay["key"],version=stay["version"],party=people["Kim"]),422)
assert not any("robin" in json.dumps(t).lower() for t in mine("chair").values())
last(None)

# A part that breaks in the middle of its work on the database is named, nothing half of it stays, and all the rest is there.
from core import tasks
whole = call("chair","GET","/tasks")
assert whole["missing"] == [] and "sign-ins" in {t["key"] for t in whole["tasks"]}
def half(db, *_):
    yield dict(key="mail:half",version="1",title="Half a secret",ask="Look")
    db.execute("SELECT secret FROM no_such_table")
def gone(*_):
    raise KeyError("a secret name")
def bad(name, waits):
    return [p._replace(waits=waits) if p.name == name else p for p in tasks.PARTS]
with patch.object(tasks,"PARTS",bad("Mail domains",half)), patch("core.reconcile.collisions",gone), patch.object(tasks.log,"warning") as warned:
    rest = call("chair","GET","/tasks")
    assert rest["missing"] == ["Mail domains","Duplicates"], rest["missing"]
    assert rest["tasks"] == whole["tasks"] and "Half a secret" not in json.dumps(rest)
    assert [c.args[0] % c.args[1:] for c in warned.call_args_list][:2] == [f"The tasks of the part “{n}” could not be read: {e}" for n,e in (("Mail domains","UndefinedTable"),("Duplicates","KeyError"))]
    # A task that is only not readable now is not called done, and the first page says it too.
    held = dict(key="same:evidence",version="1",action="later",until=(today+timedelta(days=7)).isoformat())
    assert "may still be open" in post("/tasks",held,409)["detail"]
    assert call("chair","GET","/overview")["for_you"]["missing"] == ["Mail domains","Duplicates"]
assert call("chair","GET","/tasks") == whole

# Who gets it: whoever a part names, or else who is recorded for what it names. A part that says "nobody" is not corrected.
lens = item("Spare lens","Host"); owner(people["Kim"],lens)
post("/graph/records",dict(type="relationship",name="supports",source="directory:"+people["Altair"],target="item:"+lens,evidence="Agreed at the club evening",authority="Club",origin="declared"))
link(item("Lens hire","Business service"),"depends-on",lens)
told = dict(looks=dict(who=("owner",lens)),knows=dict(item=lens),reads=dict(who=("article",article("Lens care",people["Robin"]))),named=dict(item=lens,party=people["Robin"],why="you sent this"),
            keeps=dict(party=people["Vega"],because="keeps the lenses"),empty=dict(item=lens,party=None,why="Nobody repairs it"),alone=dict(why="Nobody owns the sky"))
part = tasks.Part("Lenses","lens",lambda *_:[dict(key="lens:"+k,version=1,title=k,ask="Look") | v for k,v in told.items()],lambda key:key.startswith("lens:"),lambda *_:{lens:2})
with patch.object(tasks,"PARTS",[part]):
    seen = {t["title"]:t for t in every("chair") if t["kind"] == "lens"}
    assert {k:(t["for"],t["why"],t["services"],t["urgent"]) for k,t in seen.items()} == dict(
        looks=("Kim","Kim looks after Spare lens",1,0),knows=("Altair","Altair helps with Spare lens",1,2),reads=("Robin","Robin keeps this article up to date",0,0),named=("Robin","you sent this",1,2),
        keeps=("Vega","Vega keeps the lenses",0,0),empty=("Administrators","Nobody repairs it",1,2),alone=("Administrators","Nobody owns the sky",0,0)), seen
    assert {t["title"] for t in every("Kim") if t["kind"] == "lens" and t["mine"]} == {"looks"}
with connect() as db:
    assert db.execute("SELECT count(*) AS n FROM task_event WHERE tenant=%s",(tenant,)).fetchone()["n"] == 7
print("PASS tasks reach the closest responsible person, say why, and disappear with their reason")
