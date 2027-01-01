"""An invented observatory club pays for mailboxes. The answers have the form that Zoho documents, with names of people that must never be kept."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import tempfile
import threading
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
private = tempfile.TemporaryDirectory()
os.mkdir(private.name+"/zohomail",0o700)
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ZOHOMAIL_PRIVATE_DIR=private.name+"/zohomail",ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"),("keeper","editor"))}))
from api import app, connect
from apps import zohomail
from core import dots
import subscribed

client, asked, lines = TestClient(app), [], []
secret, code, lasting, person = "s"+uuid4().hex, "1000."+uuid4().hex, "1000."+uuid4().hex, "Quasar Quince"
ends = datetime(2031,3,14,22,30,tzinfo=timezone.utc)
domain = lambda name,**v:dict(dict(domainName=name,verificationStatus=True,mxstatus="enabled",spfstatus=True,dkimstatus=True,isExpired=False,primary=False,verifiedBy=person,adminEmail="quince@example.org"),**v)
plan = dict(currencyType="STARS",expiryTime=str(int(ends.timestamp()*1000)),subscriptionType=1,addOns=[dict(PLANNAME="Star Lite",PROPVALUE="10",ALLOTEDUSER=7,planCategory="mail"),dict(ADDONNAME="More space",PROPVALUE=5)])
now = dict(token={},plan=(200,plan),domains=(200,[domain("Stars.example.org"),domain("moon.example.org",mxstatus="something new")]))
DENIED = (401,dict(errorCode="INVALID_OAUTHSCOPE",moreInfo=person))


class Provider(BaseHTTPRequestHandler):
    def any(self):
        kind = urlsplit(self.path).path.split("/")[1]
        sent = parse_qs(self.rfile.read(int(self.headers.get("content-length") or 0)).decode()); asked.append((self.command,self.path,sent))
        def say(status, body):
            self.send_response(status); self.end_headers(); self.wfile.write(body if isinstance(body,bytes) else json.dumps(body).encode())
        if kind == "accounts":
            if now["token"]: return say(200,now["token"])
            if sent.get("client_secret") != [secret]: return say(200,dict(error="invalid_client"))
            first = sent["grant_type"] == ["authorization_code"]
            if sent.get("code" if first else "refresh_token") != [code if first else lasting]: return say(200,dict(error="invalid_code"))
            return say(200,dict(access_token="open",expires_in=3600,api_domain="https://elsewhere.example.org")|(dict(refresh_token=lasting) if first else {}))
        if self.headers.get("authorization") != "Zoho-oauthtoken open": return say(401,dict(data=dict(errorCode="INVALID_OAUTHTOKEN")))
        status, body = now["plan" if self.path.endswith("/api/organization/4711004711/subscriptionInfo") and kind == "mailadmin" else "domains"]
        if self.path.endswith("/domains") and status == 200 and isinstance(body,list): body = dict(domainVO=body)
        return say(status,body if isinstance(body,bytes) else dict(status=dict(code=status,description=person),data=body))
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = any

    def log_message(self, *_): pass


class Keep(logging.Handler):
    def emit(self, record): lines.append(self.format(record))


logging.getLogger().addHandler(Keep()); logging.getLogger().setLevel(logging.INFO); logging.getLogger("httpx").setLevel(logging.WARNING)
server = ThreadingHTTPServer(("127.0.0.1",0),Provider); threading.Thread(target=server.serve_forever,daemon=True).start()
patch.object(zohomail,"server",lambda kind,centre:f"http://127.0.0.1:{server.server_port}/{kind}/{centre}").start()
patch.object(dots,"later",lambda *_:None).start()


def call(method, path, body=None, status=200, by="guide"):
    r = client.request(method,path,auth=(by,login),headers={"X-Rooksaga":"1"},json=body)
    assert r.status_code == status, (method,path,r.status_code,r.text[:400])
    return r.json()


mine = lambda:next(a for a in call("GET","/apps")["apps"] if a["id"] == "zohomail")
store = lambda path,status=200,**body:call("POST","/apps/zohomail/"+path,dict(revision=mine()["revision"],**body),status)
FORM = dict(endpoint="https://mail.zoho.eu/zm/#mail/folder/inbox",cluster="club",organization="4711004711",client="1000.CLIENT01",secret=secret,code=code)
join = lambda status=200,**v:store("connect",status,**(FORM|v))
read = lambda:subscribed.refresh(connect,tenant,force=True)
def save(kind="item", **body):
    return call("POST","/inventory",dict(dict(reason="Checked"),**body,kind=kind,revision=call("GET","/inventory")["revision"])).get("ref")
def many(table):
    with connect() as db: return db.execute(f"SELECT count(*) AS n FROM {table} WHERE tenant=%s",(tenant,)).fetchone()["n"]

# Only addresses of Zoho are accepted, and what is asked does not depend on what a person typed. Every data centre has its own.
store("install")
for bad in (dict(endpoint="https://mail.zoho.eu.example.org"),dict(endpoint="https://example.org/mail.zoho.eu"),dict(endpoint="https://notzoho.eu"),dict(organization="4711004711/x"),dict(client="a b c d e f g h"),dict(code=""),dict(cluster="Not Good")):
    assert "https://mail.zoho.eu" in join(422,**bad)["detail"]
assert not asked and zohomail.validate(dict(FORM,endpoint="https://mail.zoho.com.au"))["centre"] == "zoho.com.au" and zohomail.validate(FORM)["endpoint"] == "https://mail.zoho.eu/organization/4711004711"
# Every failure is one sentence, nothing is saved, and nothing that was sent or answered is repeated.
for how,says in ((dict(secret="t"*20),"does not know this client"),(dict(code="1000.usedupalready"),"only once"),(dict(token=dict(error="something")),"only once"),(dict(token=dict(access_token="open")),"under Self Client"),
                 (dict(plan=DENIED,domains=DENIED),"ZohoMail.organization.domains.READ"),(dict(plan=(404,{}),domains=(500,b"<html>")),"enter it by hand"),(dict(plan=(200,b"<html>"),domains=(200,dict(other=1))),"another way than it documents")):
    kept = dict(now); now.update({k:v for k,v in how.items() if k in now}); said = join(502,**{k:v for k,v in how.items() if k not in now})["detail"]; now.update(kept)
    assert says in said and not any(x in said for x in (secret,code,lasting,person,"127.0.0.1","4711004711")), said
assert zohomail.connections() == {} and not mine()["enabled"] and many("provider_reading") == 0

# One reading works and one is not allowed. The answer names both, the missing permission, and nothing that Zoho wrote.
now["domains"] = DENIED; said = join()["message"]; assert many("provider_reading") > 0, "it is read at once, and not an hour later"
assert "Licences and end date: works." in said and "Mail domains: Not allowed." in said and "scope ZohoMail.organization.domains.READ" in said and person not in said, said
assert {m for m,p,_ in asked if "/accounts/" not in p} == {"GET"} and all("secret" not in p and lasting not in p and code not in p for _,p,_ in asked), "nothing secret stands in an address"
saved = zohomail.config("club"); assert "code" not in saved and saved["token"] == lasting and lasting not in str(saved) and secret not in str(saved)
assert code not in json.dumps(mine()) and lasting not in json.dumps(mine()) and "4711004711" not in json.dumps(call("GET","/apps",by="visitor"))
tokens = lambda:sum("/accounts/" in p for _,p,_ in asked)
n = tokens(); read(); read(); assert tokens() == n, "an access is used for as long as it is valid"

# A person says which contract pays for it. The page shows 10 paid, 7 in use, and that the end differs. The contract stays as it is.
mail, notes = save(name="Club mail",category="Technical service"), save(name="Newsletter",category="Business service"); save("relation",subject=notes,target=mail,name="depends-on")
made = call("POST","/owned/contracts",dict(name="Mailboxes",provider="Zoho",renews_on="2031-01-31",renew_months=12,amount=1200,currency="EUR",period=12,pays_for=[dict(kind="item",ref=mail)]))["record"]
other = call("POST","/owned/contracts",dict(name="Dome insurance",provider="Orbit",renews_on="2031-01-31",renew_months=12))["record"]
page = lambda record=made,by="guide":next(c for c in call("GET","/owned",by=by)["contracts"] if c["record"] == record)
before = {k:v for k,v in page().items() if k != "accounts"}
# Which contract pays is asked once, only of an administrator, and the one with the name of the maker is chosen already.
asks = lambda by="guide":[t for t in call("GET","/tasks",by=by)["tasks"] if "contracts" in t]
q, = asks(); assert q["title"] == "Which contract pays for Zoho Mail · club?" and [(c["record"],c["fits"]) for c in q["contracts"]] == [(made,True),(other,False)] and q["stays"] and not asks("visitor") and not asks("keeper"), q
# One contract with the whole name of the product needs no question, and nothing is saved about it. A second one is a question again, so is a second account.
def contract(name, **more):
    return call("POST","/owned/contracts",dict(dict(name=name,provider="Quasar Post",renews_on="2031-01-31",renew_months=12,pays_for=[dict(kind="item",ref=mail)]),**more))["record"]
def end(record):
    c = page(record); contract(c["name"],record=record,revision=c["revision"],state="ended",end="2030-12-31")
joined = lambda record:[(a["connection"],a["found"]) for a in page(record)["accounts"]["said"]]
sure = contract("Zoho-Mail for the club"); assert joined(sure) == [("club",True)] and joined(made) == [] and page(made)["accounts"]["free"] == [] and not asks() and many("provider_contract") == 0
with patch.object(zohomail,"connections",lambda c=zohomail.connections():c|{"dome":dict(c["club"],endpoint="https://mail.zoho.eu/organization/4711004712")}): assert joined(sure) == []
twin = contract("Zoho Mail of the dome"); q, = asks(); assert joined(sure) == joined(twin) == [] and not any(c["fits"] for c in q["contracts"])
near = contract("Zoho Mailing lists"); end(twin); assert joined(sure) == [("club",True)], "only the whole word is the name, and a contract that ended pays for nothing"
# What a person said comes first: after a no it is not joined again.
with patch.object(zohomail,"connections",lambda c=zohomail.connections():{"club":dict(c["club"],endpoint="https://mail.zoho.eu/organization/4711004713")}):
    assert joined(sure) == [("club",True)]; call("POST",f"/owned/contracts/{sure}/account",dict(source="zohomail",connection="club",on=False))
    assert joined(sure) == [] and page(sure)["accounts"]["free"][0]["fits"]
for x in (sure,near): end(x)
q, = asks(); none = dict(key=q["key"],version=q["version"]); call("POST","/tasks/mail",none,403,"visitor"); call("POST","/tasks/mail",none); assert not asks() and call("GET","/tasks")["lately"][0]["said"] == "No contract pays for Zoho Mail · club."
assert [a["fits"] for a in page()["accounts"]["free"]] == [True] and [a["fits"] for a in page(other)["accounts"]["free"]] == [False]
pays = lambda status=200,record=made,on=True,by="guide",connection="club":call("POST",f"/owned/contracts/{record}/account",dict(source="zohomail",connection=connection,on=on),status,by)
pays(403,by="visitor"); pays(409,connection="none"); pays(404,record=str(uuid4())); pays(409,on=False); pays(); pays(409); assert joined(made) == [("club",False)] and "Take it back there first" in pays(409,record=other)["detail"]
told = page()["accounts"]["said"][0]
assert told["plan"]["plans"] == [dict(name="Star Lite",paid=10,used=7)] and told["plan"]["ends"] == "2031-03-14" and told["differs"] == dict(own="2031-01-31") and told["plan"]["on"] and page(other)["accounts"] == dict(said=[],free=[]), told
assert told["domains"]["domains"] == [] and "Not allowed" in told["domains"]["problem"] and {k:v for k,v in page().items() if k != "accounts"} == before
assert "accounts" not in page(by="visitor") and "STARS" not in json.dumps(page()) and "Star Lite" not in json.dumps([call("GET",p,by="visitor") for p in ("/owned","/owned/item/"+mail,"/tasks","/inventory")])
# The same day, or one beside it in another zone, is no difference. As many in use as paid can mean two things, so only the paid number is shown.
import owned
assert subscribed.differs(dict(type="contract",state="active",renews_on="2031-03-15",renewal="by hand",end=None),"2031-03-14",owned.day("2030-01-01")) is None
assert zohomail.plan(dict(addOns=[dict(PLANNAME="A",PROPVALUE=3,ALLOTEDUSER="3")]))["plans"] == [dict(name="A",paid=3,used=None)]

# Zoho allows the domains now. They are facts of the service that the contract pays for. An unknown word says nothing.
now["domains"] = (200,[domain("Stars.example.org"),domain("moon.example.org",mxstatus="something new"),domain("draft.example.org",verificationStatus=False)]); read()
with connect() as db: feed = subscribed.feed(db,tenant)
row, = feed["app"].discover({})[0]; assert row["item"] == mail and row["fields"] == dict(mail_domains="moon.example.org, stars.example.org",mail_arriving="stars.example.org",mail_senders="moon.example.org, stars.example.org",mail_signed="moon.example.org, stars.example.org"), row
dots.refresh(connect,tenant); facts = {}
for f in call("GET","/inventory/dots/"+mail,by="visitor")["facts"]: facts.setdefault(f["attribute"],[]).append(f["value"])
assert "stars.example.org" in str(facts["mail_domains"]) and {"mail_arriving","mail_senders","mail_signed"} <= set(facts), facts

# A name with other letters is shown as people write it.
before = now["domains"]; now["domains"] = (200,[domain("xn--strne-hra.example.org")]); read(); assert [(d["name"],d["shown"]) for d in page()["accounts"]["said"][0]["domains"]["domains"]] == [("xn--strne-hra.example.org","stärne.example.org")]
now["domains"] = before; read()

# A record that was in order is gone: one task, and a second reading makes no second one. One that never was in order makes none.
tasks = lambda:[t for t in call("GET","/tasks")["tasks"] if t["kind"] == "mail"]
n = many("provider_reading"); read(); assert not tasks() and many("provider_reading") == n, "the same answer adds no row"
gone = lambda **v:now.update(domains=(200,[domain("Stars.example.org",**v),domain("moon.example.org",mxstatus="expired")])); gone(dkimstatus=False); read(); read()
one, = tasks(); assert one["title"] == "stars.example.org: DKIM is no longer in order" and one["item"] == mail and "taken for spam" not in one["ask"] and "Without DKIM" in one["ask"], one
assert page()["accounts"]["said"][0]["domains"]["domains"][1]["lost"].keys() == {"DKIM"}
# A reading that fails keeps the numbers with their date and says nothing new about a domain.
for failure in ((500,{}),DENIED,(200,b"<html>")):
    now.update(plan=failure,domains=failure); read()
    said = page()["accounts"]["said"][0]; assert said["plan"]["plans"][0]["used"] == 7 and said["plan"]["problem"] and said["plan"]["on"] and [t["key"] for t in tasks()] == [one["key"]] and len(said["domains"]["domains"]) == 2, (failure,said)
now.update(plan=(200,plan)); zohomail.OPEN.clear(); now["token"] = dict(error="invalid_code"); read(); said = page()["accounts"]["said"][0]; assert "Generate a new code" in said["plan"]["problem"] and said["plan"]["plans"][0]["paid"] == 10; now["token"] = {}
# A person says that it is intended. If another record goes too, it is asked again. When everything is back, nothing is left.
gone(dkimstatus=False); read(); one, = tasks(); leave = lambda status=200,by="guide",**v:call("POST","/tasks/mail",dict(key=one["key"],version=one["version"])|v,status,by)
leave(403,"visitor"); leave(409,version="old"); leave(); assert not tasks(); leave(409)
gone(dkimstatus=False,spfstatus=False); read(); two, = tasks(); assert "SPF and DKIM are no longer in order" in two["title"] and two["version"] != one["version"]
gone(); read(); assert not tasks()

# Once a day by itself, sooner after a failure. A paused account keeps its last answer.
n = len(asked); subscribed.refresh(connect,tenant); assert len(asked) == n
real = subscribed.FRESH; subscribed.FRESH = timedelta(0); subscribed.tick(connect); assert len(asked) > n; subscribed.FRESH = real
store("connection",cluster="club",action="pause"); n = len(asked); read(); assert len(asked) == n and page()["accounts"]["said"][0]["plan"]["plans"][0]["paid"] == 10
store("connection",cluster="club",action="resume"); assert "Licences and end date: works." in zohomail.test_connection({})
# Another organization under the same short name has numbers of its own, and belongs to no contract yet.
real = zohomail.connections
with patch.object(zohomail,"connections",lambda:{"club":dict(real()["club"],endpoint="https://mail.zoho.eu/organization/4711004712")}): assert page()["accounts"]["said"] == [] and len(page()["accounts"]["free"]) == 1
pays(on=False); assert page()["accounts"]["said"] == [] and not asks(), "a no is asked again"; pays()
# Nothing of a person and no secret is kept anywhere. After removing it, nothing is shown and the access is gone.
with connect() as db: everything = json.dumps([db.execute(f"SELECT to_jsonb(x) AS b FROM {t} x WHERE tenant=%s",(tenant,)).fetchall() for t in ("provider_reading","provider_contract","ci_fact","task_answer","integration_event")],default=str)
for never in (person,"quince@example.org",secret,code,lasting,"4711004711","STARS"): assert never not in everything and not any(never in line for line in lines), never
store("connection",cluster="club",action="disconnect"); assert zohomail.connections() == {} and page().get("accounts") is None and not tasks()
assert "price" in " ".join(zohomail.manifest["about"]["never"]).lower() and all(w in open("apps/zohomail/guide.json").read() for w in ("Self Client","ZohoMail.organization.subscriptions.READ,ZohoMail.organization.domains.READ"))
server.shutdown(); print("PASS subscribed")
