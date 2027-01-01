"""An invented book club has its mail at a provider. Public DNS and the provider are compared, and nobody else learns anything."""
from datetime import date, timedelta
import json
import logging
import os
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps({n:dict(tenant=tenant,token=login,role=r) for n,r in dict(guide="administrator",keeper="editor",reader="reader").items()}))
from api import app, connect
from apps import publicnames, zohomail
from core import dots, schedule
import subscribed
from features import mailrecords

client, lines = TestClient(app), []


class Keep(logging.Handler):
    def emit(self, record): lines.append(self.format(record))


logging.getLogger().addHandler(Keep()); logging.getLogger().setLevel(logging.INFO)


def call(method, path, body=None, code=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == code, (path,r.status_code,r.text[:400])
    return r.json()


def save(**body):
    return call("POST","/inventory",dict(dict(kind="item",category="Service",reason="Checked"),**body,revision=call("GET","/inventory")["revision"]))["ref"]


PRIVATE = "club-check="+uuid4().hex
MX, SPF = [(15,"20 mx2.post.example.net."),(15,"10 MX.post.example.net.")], (16,'"v=spf1 include:post.example.net" " ~all"')
WATCH = [(16,'"v=DMARC1; p=none; rua=mailto:club@example.org"')]
ZONE = {"books.example.org":[*MX,SPF,(16,f'"{PRIVATE}"')],"_dmarc.books.example.org":WATCH}
asked, down = [], []


def fetch(name, kind):
    asked.append((name,kind))
    if down:
        raise httpx.ConnectTimeout("secret address") if down == [1] else ValueError()
    if name not in ZONE:
        return dict(Status=3)
    return dict(Status=0,Answer=[dict(name=name,type=t,TTL=60,data=v) for t,v in ZONE[name] if t == dict(MX=15,TXT=16)[kind]])


# What the provider says about each domain. True, False, or None for a word that the app does not know.
word = {}
account = dict(source="zohomail",app=zohomail,connection="club",settings={},account="a",title="Zoho Mail · club")
reading = lambda settings:dict(plan=dict(body={},problem=""),domains=dict(body=dict(domains=[dict(dict(name=n,verified=True,mx=True,spf=True,dkim=True),**w) for n,w in sorted(word.items())]),problem=""))
domains = ["books.example.org"]
mail = save(name="Club mail",fields=dict(mail_domains="Books.example.org")); hall = save(name="Club hall"); old = save(name="Old mail",fields=dict(mail_domains="old.example.org"))
call("POST","/inventory",dict(kind="item",action="life",ref=old,life="retired",reason="Gone",revision=call("GET","/inventory")["revision"]))


def have(*names):
    """These domains stand on the service now."""
    domains[:] = names
    save(ref=mail,name="Club mail",fields=dict(mail_domains=", ".join(names)))


def look(force=True):
    del asked[:]
    mailrecords.look(connect,tenant,force=force); subscribed.refresh(connect,tenant,force=True)


card = lambda ref=None,by="guide":call("GET","/mail-records/"+(ref or mail),by=by)
row = lambda name:next(r for r in card()["rows"] if r["name"] == name)
tasks = lambda kind="mailrecords",by="guide":[t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == kind]
lost = lambda:[t for t in tasks("mail") if "contracts" not in t]
broken = lambda:[t for t in tasks() if "plain" not in t]
with patch.object(publicnames,"fetch",fetch), patch.object(subscribed,"accounts",lambda db,t:[account]), patch.object(zohomail,"subscription",reading), patch.object(dots,"later",lambda *a:None):
    # Without the app nobody outside is asked. What the provider says is there, and nothing counts as missing.
    word["books.example.org"] = dict(mx=False); look(); off = card()
    assert not asked and not off["on"] and off["rows"][0]["says"] == dict(mx=False,spf=True,dkim=True) and off["rows"][0]["on"] is None and not tasks(), off
    for action in ("install","enable"):
        call("POST","/apps/publicnames/"+action,dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "publicnames")["revision"]))
    # Three questions for one domain, and none about a retired service. The same day nobody asks again. The schedule knows this work.
    assert "Mail records" in [n for n,_ in schedule.WORK]; mailrecords.tick(connect)
    assert sorted(asked) == [("_dmarc.books.example.org","TXT"),("books.example.org","MX"),("books.example.org","TXT")], asked
    look(force=False); assert not asked and "old.example.org" not in str(card(old))
    # Public DNS has it, and the provider says no: one task that names the provider. An unknown word is no contradiction.
    r = row("books.example.org"); assert (r["mx"],r["spf"],r["dmarc"],r["refused"],r["missing"]) == (["mx.post.example.net","mx2.post.example.net"],1,"none",["mx"],[]), r
    t, = tasks(); assert t["title"] == "books.example.org: Zoho Mail does not accept MX" and t["item"] == mail and "check again there" in t["ask"] and "missing" not in t["ask"] and t["since"], t
    word["books.example.org"] = dict(mx=None,spf=None); look(); assert not tasks()
    word["books.example.org"] = {}; look(); assert not tasks()
    # It is gone from public DNS, and the provider has not noticed. A second look makes no second task, and it goes when the record is back.
    ZONE["books.example.org"] = [SPF]; look(); look(); t, = tasks()
    assert t["title"] == "books.example.org: MX is not in order in public DNS" and "no mail arrives" in t["ask"] and "Zoho Mail still calls MX in order" in t["ask"] and t["since"] == str(date.today()), t
    # The provider notices it too: now it is the task of the provider, and there are not two about the same.
    word["books.example.org"] = dict(mx=False); look(); assert not tasks() and len(lost()) == 1
    ZONE["books.example.org"] = [*MX,SPF]; word["books.example.org"] = {}; look(); assert not tasks() and not lost()
    # It counts from the first day without it, not from an earlier time that is over.
    with connect() as db:
        for days,to in ((9,[]),(5,["mx.post.example.net"]),(3,[]),(2,[])):
            db.execute("INSERT INTO name_answer(tenant,name,body,recorded_at) VALUES (%s,'mail:late.example.org',%s,now()-%s*interval '1 day')",(tenant,Jsonb(dict(mx=to,spf=1,dmarc="none")),days))
    ZONE.update({"late.example.org":[SPF],"_dmarc.late.example.org":WATCH}); have("books.example.org","late.example.org"); look(); t, = tasks()
    assert t["title"].startswith("late.example.org") and t["since"] == str(date.today()-timedelta(days=3)), t
    have("books.example.org")
    # Two SPF records are as bad as none, and the words say so. Something else that is wrong is a new task after “This is intended”.
    ZONE["books.example.org"] = [*MX,SPF,SPF]; look(); t, = tasks(); assert "stands there 2 times" in t["ask"] and "is missing" not in t["ask"], t
    answer = dict(key=t["key"],version=t["version"]); call("POST","/tasks/mailrecords",answer,403,"reader"); call("POST","/tasks/mailrecords",dict(answer,version="else"),409)
    assert len(call("POST","/tasks/mailrecords",answer)["answers"]) == 1 and not tasks(); look(); assert not tasks(), "an intended one is asked again"
    ZONE["books.example.org"] = [SPF]; look(); assert [t["version"] for t in tasks()] == ["mx-missing"]
    ZONE["books.example.org"] = [(15,"0 ."),(16,'"v=spf10 no"')]; word.clear(); look(); t, = tasks(); assert "MX and SPF are not in order" in t["title"] and "still calls" not in t["ask"], t

    # If nobody answers, nothing is missing. The last answer stays with its date, and a domain without one is not judged.
    ZONE["books.example.org"] = [*MX,SPF]; look(); have("books.example.org","moon.example.org")
    for how in ([1],[2]):
        down[:] = how; look(); assert row("books.example.org")["stale"] and row("books.example.org")["mx"] and row("moon.example.org")["on"] is None and not tasks(), card()
    down.clear()
    # A zone that is broken is no “does not exist”.
    with patch.object(publicnames,"fetch",lambda *a:dict(Status=2)): look(); assert row("books.example.org")["stale"] and not tasks()

    # DMARC: a domain below another one follows it, two records count as none, and all without one are one task.
    ZONE.update({n:[*MX,SPF] for n in ("moon.example.org","sun.example.net","deep.sun.example.net","two.example.org","xn--bcher-kva.example.org")})
    ZONE["_dmarc.sun.example.net"] = [(16,'"v=DMARC1;p=reject;sp=quarantine"')]; ZONE["_dmarc.two.example.org"] = WATCH*2
    have("books.example.org","moon.example.org","sun.example.net","deep.sun.example.net","two.example.org","bücher.example.org","printer.local"); look()
    assert {r["shown"]:r["dmarc"] for r in card()["rows"]} == {"books.example.org":"none","moon.example.org":"","sun.example.net":"reject","deep.sun.example.net":"quarantine","two.example.org":"","bücher.example.org":""} and "local" not in str(asked)
    t, = tasks(); assert t["shown"] == ["moon.example.org","two.example.org","bücher.example.org"] and "bücher.example.org" in t["ask"] and "p=none" in t["ask"], t
    call("POST","/tasks/mailrecords",dict(key=t["key"],version=t["version"])); look(); assert not tasks()
    assert call("GET","/tasks")["lately"][0]["said"] == "moon.example.org, two.example.org, bücher.example.org stay without DMARC."
    ZONE["star.example.org"] = [*MX,SPF]; have(*domains,"star.example.org"); look(); t, = tasks(); assert t["shown"] == ["star.example.org"], "only the new one is asked about"
    ZONE["_dmarc.example.org"] = WATCH; look(); assert not tasks()

    # “Check again” asks now, only about this service. A reader sees the card and cannot ask. Any other CI has none.
    other = save(name="Choir mail",fields=dict(mail_domains="choir.example.org")); del asked[:]
    assert call("POST",f"/mail-records/{mail}",{},by="keeper")["may"] and asked and "choir" not in str(asked); call("POST",f"/mail-records/{mail}",{},403,"reader")
    assert card(by="reader")["rows"] and not card(by="reader")["may"] and card(hall)["rows"] == []; call("POST",f"/mail-records/{hall}",{},404); call("GET","/mail-records/nothing",code=404)
    # A tool that reported a domain and does not any more no longer counts.
    def tell(value, state):
        with connect() as db:
            reading = db.execute("INSERT INTO fact_reading(tenant,sources) VALUES (%s,%s) RETURNING id",(tenant,Jsonb({}))).fetchone()["id"]
            db.execute("INSERT INTO ci_fact(tenant,item,attribute,value,source,how,state,reading) VALUES (%s,%s,'mail_domains',%s,'Post','reported',%s,%s)",(tenant,hall,Jsonb(value),state,reading))
    tell("hall.example.org","seen"); assert [r["name"] for r in card(hall)["rows"]] == ["hall.example.org"]; tell("hall.example.org","gone"); assert not card(hall)["rows"]
    # Switched off again: old answers raise nothing.
    ZONE["books.example.org"] = []; look(); assert broken()
    call("POST","/apps/publicnames/disable",dict(revision=next(a for a in call("GET","/apps")["apps"] if a["id"] == "publicnames")["revision"])); assert not tasks() and not card()["on"]

with connect() as db: kept = str(db.execute("SELECT body,problem FROM name_answer WHERE tenant=%s",(tenant,)).fetchall())
for place in (kept,"\n".join(lines),json.dumps(card())):
    assert PRIVATE not in place and "secret address" not in place and "rua" not in place and "spf1" not in place
print("PASS mailrecords")
