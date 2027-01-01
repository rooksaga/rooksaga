"""The day of the person who asks: an evening in New York, a night in Copenhagen, and an installation with a zone of its own."""
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=tenant,token=login,role=r) for n,r in (("guide","administrator"),("visitor","reader"))}))
os.environ.pop("TZ",None)
from core import clock
import mypage
from api import app, connect

client = TestClient(app)


def call(method, url, body=None, code=200, by="guide", zone=None):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1"} | ({"X-Rooksaga-Zone":zone} if zone else {}))
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


at = datetime.fromisoformat
# Twenty past eight in New York is the next day in UTC, half past midnight in Copenhagen the day before.
for name,moment,day in (("America/New_York","2026-12-24T01:20+00:00",date(2026,12,23)),("Europe/Copenhagen","2026-12-23T23:30+00:00",date(2026,12,24)),("","2026-12-23T23:30+00:00",date(2026,12,23)),("Moon/Base","2026-12-23T23:30+00:00",date(2026,12,23))):
    token = clock.use(name); assert clock.day_of(at(moment)) == day, name; clock._zone.reset(token)
# The difference counts that is right on that day, with half hours and to both sides.
for name,moment,text in (("Europe/Copenhagen","2026-07-01T12:00+00:00","-02:00"),("Europe/Copenhagen","2026-12-01T12:00+00:00","-01:00"),("America/New_York","2026-12-01T12:00+00:00","+05:00"),("Asia/Kolkata","2026-12-01T12:00+00:00","-05:30"),("America/St_Johns","2026-12-01T12:00+00:00","+03:30"),("UTC","2026-12-01T12:00+00:00","+00:00")):
    token = clock.use(name); assert clock.offset(at(moment)) == "<own>"+text, name; clock._zone.reset(token)
# The database takes the same day in every zone there is, and every moment still arrives in UTC.
far = ["Pacific/Kiritimati","Pacific/Pago_Pago","Asia/Kolkata","America/New_York","Europe/Copenhagen","UTC"]
for name in far:
    token = clock.use(name)
    with connect() as db:
        row = db.execute("SELECT CURRENT_DATE AS day,now() AS at,'2026-12-23 23:30:00.5+00'::timestamptz AS fixed").fetchone()
    assert row["day"] == row["at"].astimezone(ZoneInfo(name)).date() == clock.day_of(row["at"]), name
    assert row["at"].utcoffset() == timedelta(0) and row["fixed"].isoformat() == "2026-12-23T23:30:00.500000+00:00", name
    clock._zone.reset(token)
# These two are never on the same day, so one of them always shows whether the zone arrives.
days = {}
for name in far[:2]:
    token = clock.use(name); days[name] = clock.today(); clock._zone.reset(token)
east, west = days[far[0]], days[far[1]]; assert east > west

call("GET","/auth/me"); mark = next(a for a in call("GET","/people/accounts") if a["account"] == "guide")
if mark["state"] != "linked":
    call("POST","/people/accounts",dict(account="guide",revision=mark["id"],action="new",name="Guide"))
guide = str(next(a for a in call("GET","/people/accounts") if a["account"] == "guide")["person"])
# An article that is due on a day is due where that day is over. "Next review" cannot be a day that is over there either.
def article(on, zone, code=200):
    return call("POST","/knowledge/articles",dict(revision=0,status="published",title="Lamp "+uuid4().hex[:6],markdown="Switch it on.",links=[],steward=guide,review_on=str(on)),code,zone=zone)
article(west,far[0],422); due = article(west,far[1])["article"]
reviews = lambda zone:[t for t in call("GET","/tasks",zone=zone)["tasks"] if t.get("article") == due]
assert not reviews(far[1]) and reviews(far[0])[0]["overdue"]
# "Ask me again tomorrow" is the day after the own day, wherever that is. The own day itself is refused.
task = reviews(far[0])[0]
later = lambda on,zone,code=200:call("POST","/tasks",dict(key=task["key"],version=task["version"],action="later",until=str(on)),code,zone=zone)
later(east,far[0],422); later(east+timedelta(days=1),far[0]); assert reviews(far[0])[0]["later"] == str(east+timedelta(days=1))
# The assistant of a person has the day of the zone that this person chose.
with connect() as db:
    assert mypage.zone_of(connect,tenant,"nobody") is None
call("POST","/me/preferences",dict(zone="Asia/Kolkata")); assert mypage.zone_of(connect,tenant,"guide") == "Asia/Kolkata"
# Nobody works out a day in another way, and nobody opens a connection of their own.
for f in sorted([*Path(".").glob("*.py"),*Path(".").glob("core/*.py"),*Path(".").glob("features/**/*.py")]):
    if f.name.startswith(("check_","test_","._")) or f.name in ("clock.py","migrate.py"):
        continue
    text = f.read_text(); wrong = re.findall(r"date\.today\(\)|datetime\.now\(\)|utcnow\(|datetime\.now\([^)]*\)\.date\(\)|psycopg\.connect\(",text); assert not wrong, (f.name,wrong)
for f in [*Path(".").glob("[a-z]*.js"),*Path(".").glob("features/*/page.js"),*Path(".").glob("apps/*/page.js"),Path("dashboard.html")]:
    assert not re.search(r"Date\.now\(\)[^;]{0,60}toISOString\(\)\.slice\(0,10\)",f.read_text()), f.name+" sends a day in UTC. Use measure.dayIn()."
print("PASS each person has their own day, in the database too")
