"""The automatic backup of an invented observatory: when it runs, what it keeps, what it says, and that no password comes back."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import os
import subprocess
import tempfile
from uuid import uuid4

folder, place = tempfile.TemporaryDirectory(), tempfile.TemporaryDirectory()
tenant, login = uuid4().hex, uuid4().hex
os.environ.update({k+"_PRIVATE_DIR":folder.name for k in ("NODE64","ANSIBLE","PROXMOX","UNIFI","LOKI")},ROOKSAGA_KEY_DIR=place.name,BUILD_VERSION="0.0.7",
    AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(
    {n:dict(tenant=t,token=login,role=r) for n,t,r in (("guide",tenant,"administrator"),("helper",tenant,"reviewer"),("visitor",tenant,"reader"),("stranger",uuid4().hex,"administrator"))}))
from fastapi.testclient import TestClient

import nightly
from core import rescue
import targets
from core import vault
from api import app, connect

client, UTC = TestClient(app), timezone.utc
logged = []; ear = logging.Handler(); ear.emit = lambda r:logged.append(r.getMessage()); logging.getLogger().addHandler(ear); logging.getLogger().setLevel(logging.INFO)
at = lambda text:datetime.fromisoformat(text).replace(tzinfo=UTC)


def call(method, url, body=None, code=200, by="guide", zone="Asia/Kolkata"):
    r = client.request(method,url,json=body,auth=(by,login),headers={"X-Rooksaga":"1","X-Rooksaga-Zone":zone})
    assert r.status_code == code, (url,r.status_code,r.text[:300])
    return r.json()


# The time on the wall counts, before, on and after the days on which the clocks change.
london = dict(time="02:00",zone="Europe/London")
assert nightly.around(london,at("2027-03-27T12:00"))[0] == at("2027-03-27T02:00") and nightly.around(london,at("2027-03-29T12:00"))[0] == at("2027-03-29T01:00")
for zone,clock_ in (("Europe/London","01:30"),("America/New_York","02:30")):
    for first in (at("2027-03-10T00:00"),at("2027-03-24T00:00"),at("2027-10-27T00:00"),at("2027-11-03T00:00")):
        moments = {nightly.around(dict(time=clock_,zone=zone),first+timedelta(minutes=15*n))[0] for n in range(1,4*24*9)}
        assert len(moments) in (9,10), (zone,first,len(moments))
        assert all(timedelta(hours=22) < b-a < timedelta(hours=26) for a,b in zip(sorted(moments),sorted(moments)[1:]))


# A share that lies in the memory. The real ones have a check of their own (check_targets.sh).
class Shed:
    files, wrong, password = {}, None, "made-up-pass"

    def __init__(self, t):
        self.t = t

    def __enter__(self):
        if self.wrong == "off" or self.t.get("password") != self.password:
            raise OSError("no answer" if self.wrong else "logon")

    def __exit__(self, *_):
        pass

    def said(self, e):
        return "The shed is locked." if str(e) == "logon" else "The shed does not answer."

    def open(self, name, new):
        shed = self

        class File:
            def __enter__(self):
                self.done = b"" if new else shed.files[name]
                if new:
                    shed.files[name] = b""
                return self

            def __exit__(self, *_):
                if new:
                    shed.files[name] = self.done if shed.wrong != "liar" else self.done[::-1]

            def write(self, piece):
                if shed.wrong == "full":
                    raise OSError("no room")
                self.done += piece

            def read(self, n):
                piece, self.done = self.done[:n], self.done[n:]
                return piece
        return File()

    def rename(self, a, b):
        self.files[b] = self.files.pop(a)

    def unlink(self, name):
        del self.files[name]

    def names(self):
        return {n:len(b) for n,b in self.files.items()}

    def space(self):
        return 5*10**9


real, targets.KINDS["smb"] = targets.KINDS["smb"], Shed
wanted = dict(kind="smb",server="shed.example.org",share="attic",folder="rook",account="dome",password="made-up-pass",time="02:00")
for who in ("helper","visitor","stranger"):
    for method, url, body in (("GET","",None),("POST","",wanted),("POST","/switch",dict(on=False)),("POST","/now",{})):
        call(method,"/settings/backup/target"+url,body,403,who)
assert call("GET","/settings/backup/target")["target"] is None
call("POST","/settings/backup/target/now",{},422); call("POST","/settings/backup/target/switch",dict(on=True),409)
for wrong in (dict(kind="cloud"),dict(time="25:00"),dict(time="2:00"),dict(server="")):
    call("POST","/settings/backup/target",wanted | wrong,422)
assert "Enter an account" in call("POST","/settings/backup/target",wanted | dict(account=" "),422)["detail"]

# A test that fails saves nothing. One that passes leaves nothing behind.
assert call("POST","/settings/backup/target",wanted | dict(password="guess",keep=True),422)["detail"] == "The shed is locked."
Shed.wrong = "liar"
assert "came back changed" in call("POST","/settings/backup/target",wanted | dict(keep=True),422)["detail"]
Shed.wrong = None
assert call("GET","/settings/backup/target")["target"] is None and not nightly.secret().exists()
assert call("POST","/settings/backup/target",wanted)["free"] == 5*10**9 and not Shed.files
assert "recovery key" in call("POST","/settings/backup/target",wanted | dict(keep=True),409)["detail"]
key = call("POST","/settings/backup/key",{})["key"]; call("POST","/settings/backup/check",dict(key=key))
call("POST","/settings/backup/target",wanted | dict(keep=True))
now = call("GET","/settings/backup/target")
assert now["target"]["on"] and now["target"]["zone"] == "Asia/Kolkata" and now["next"] and now["rests"] is None and not now["clash"]
assert "made-up-pass" not in json.dumps(now) and b"made-up-pass" not in nightly.secret().read_bytes()
# Without a password the present one counts, but never for another server or account.
call("POST","/settings/backup/target",wanted | dict(password="",keep=True))
for other in (dict(server="barn.example.org"),dict(account="guest")):
    assert "Enter it again" in call("POST","/settings/backup/target",wanted | other | dict(password=""),422)["detail"]

# One file, read back, and it opens with the key.
made = call("POST","/settings/backup/target/now",{})
assert list(Shed.files) == [made["name"]] and made["digest"] == sha256(Shed.files[made["name"]]).hexdigest() and made["kept"] == 1
with tempfile.TemporaryDirectory() as d:
    open(d+"/k","w").write(key+"\n"); open(d+"/f","wb").write(Shed.files[made["name"]])
    plain = subprocess.run(["age","-d","-i",d+"/k",d+"/f"],capture_output=True)
assert plain.returncode == 0 and tenant.encode() in plain.stdout
# A second one with the same name is refused. The name carries the minute, so it is held here: the next minute may begin in between.
named = rescue.name_now; rescue.name_now = lambda *a,**k:(made["name"],named(*a,**k)[1])
assert "is there already" in call("POST","/settings/backup/target/now",{},422)["detail"] and len(Shed.files) == 1
rescue.name_now = named
Shed.files.clear(); Shed.wrong = "liar"
assert "came back changed" in call("POST","/settings/backup/target/now",{},422)["detail"] and not Shed.files
# The target stops in the middle: its own reason is said and noted, and nothing half stays.
Shed.wrong = "full"
assert call("POST","/settings/backup/target/now",{},422)["detail"] == "The shed does not answer." and not Shed.files
assert call("GET","/settings/backup/target")["failed"]["body"]["says"] == "The shed does not answer."
Shed.wrong = None
whole, rescue.pack = rescue.pack, lambda *_:1/0
assert "could not finish" in call("POST","/settings/backup/target/now",{},422)["detail"] and not Shed.files
rescue.pack = whole
assert call("GET","/settings/backup/target")["failed"]


# When it runs. The rows get the time at which this day has them, because the database writes its own.
def moved(action, when):
    with connect() as db:
        db.execute("UPDATE rescue_event SET recorded_at=%s WHERE tenant=%s AND id=(SELECT max(id) FROM rescue_event WHERE tenant=%s AND action=%s)",(when,tenant,tenant,action))


def due(when):
    with connect() as db:
        return nightly.due(db,tenant,nightly.plan(db,tenant),when)


def waiting(when, state=None):
    from core.inventory import resolve, snapshot
    with connect() as db:
        state = snapshot(db,tenant); resolve(state)
        return {t[0]:t[3] for t in nightly.open_tasks(db,tenant,state,when)}


with connect() as db:
    may = db.execute("SELECT has_table_privilege('rescue_event','UPDATE') AS u").fetchone()["u"]
if not may:
    # The application can only add. So the days of the past come from a function of this check, and the rule itself is the same.
    rows = []

    def moved(action, when):
        next(r for r in reversed(rows) if r["action"] == action)["at"] = when

    def fetch():
        with connect() as db:
            for r in db.execute("SELECT id,action,body,actor,recorded_at AS at FROM rescue_event WHERE tenant=%s AND (action='target' OR body->>'way'='target') ORDER BY id",(tenant,)).fetchall():
                if r["id"] not in {x["id"] for x in rows}:
                    rows.append(dict(r))

    newest = lambda action:next((r for r in reversed(rows) if r["action"] == action),None)
    nightly.last = lambda db,t:(fetch(),[newest("made"),newest("failed")])[1]
    nightly.plan = lambda db,t:(fetch(),(r := newest("target")) and dict(r["body"],id=r["id"],actor=r["actor"],at=r["at"]))[1]
    due(at("2027-01-01T00:00"))
call("POST","/settings/backup/target",wanted | dict(password="",keep=True),zone="Europe/London")
due(at("2027-01-01T00:00")); moved("target",at("2027-05-01T12:00")); moved("made",at("2027-05-01T12:30")); moved("failed",at("2027-05-01T12:20"))
assert not due(at("2027-05-01T13:00")) and not due(at("2027-05-02T00:59")) and due(at("2027-05-02T01:00")) and not due(at("2027-05-02T07:00"))
work = []
tick = lambda when:nightly.tick(connect,when,lambda go:go())
Shed.wrong = "off"
for n,when in enumerate(("01:00","01:31","02:02")):
    if n == 2:
        Shed.wrong = None
    assert tick(at("2027-05-02T"+when)); due(at("2027-05-02T00:00")); moved("made" if n == 2 else "failed",at("2027-05-02T"+when))
    assert not due(at("2027-05-02T"+when)+timedelta(minutes=20)), "it asks too often"
    assert not waiting(at("2027-05-02T"+when)), "a task before it gave up"
assert len(Shed.files) == 1 and not due(at("2027-05-02T03:00")) and not waiting(at("2027-05-02T20:00")) and due(at("2027-05-03T01:00"))
# Six hours without an answer: a person has to look, with the last reason. The next good one ends it.
Shed.wrong = "off"; assert tick(at("2027-05-03T06:30")); due(at("2027-05-03T00:00")); moved("failed",at("2027-05-03T06:30"))
assert not waiting(at("2027-05-03T06:50"))
says = waiting(at("2027-05-03T07:01"))["backup:missing"]
assert "2027-05-02" in says and "The shed does not answer." in says
Shed.wrong = None; Shed.files.clear(); nightly.save(connect,tenant,"schedule"); due(at("2027-05-03T00:00")); moved("made",at("2027-05-03T09:00")); assert "backup:missing" not in waiting(at("2027-05-03T10:00"))
call("POST","/settings/backup/target/switch",dict(on=False)); assert not due(at("2027-05-04T01:00")) and not waiting(at("2027-05-09T01:00"))
call("POST","/settings/backup/target/switch",dict(on=True))
# A year without the key.
assert "backup:key" in waiting(datetime.now(UTC)+timedelta(days=366))

# What stays: 7 days, 4 weeks, 6 months, and nothing that somebody else put there.
day = datetime(2027,5,20,tzinfo=UTC); names = [f"rooksaga-0.0.7-{day-timedelta(days=n):%Y-%m-%d}-0100.tar.age" for n in range(300)]
kept = nightly.stay(names); dates = sorted((n[15:25] for n in kept),reverse=True)
assert dates[:7] == [f"{day-timedelta(days=n):%Y-%m-%d}" for n in range(7)] and dates[-1] == "2026-12-31" and 13 <= len(kept) <= 16, dates
assert {"2027-04-30","2027-03-31","2027-02-28","2027-01-31"} <= set(dates)
twice = ["rooksaga-0.0.7-2027-05-20-0100.tar.age","rooksaga-0.0.7-2027-05-20-0900-not-encrypted.tar.gz"]; assert nightly.stay(twice) == {twice[1]} and nightly.stay(["holiday.jpg"]) == {"holiday.jpg"}
Shed.files.clear(); Shed.files |= {n:b"x" for n in names}; Shed.files["rooksaga-0.0.9-2020-01-01-0100.tar.age"] = b"of another installation"
Shed.files["rooksaga-0.0.7-2027-05-01-0100.tar.age.part"] = Shed.files["rooksaga-0.0.7-2027-05-20-0200.tar.age.part"] = b"half"; Shed.files["letter.txt"] = b"somebody"
with targets.Target(dict(kind="smb",password="made-up-pass")) as t:
    gone, left = nightly.tidy(t,names,day.date())
assert left == len(kept) and gone == 300-left and set(Shed.files) == kept | {"rooksaga-0.0.9-2020-01-01-0100.tar.age","rooksaga-0.0.7-2027-05-20-0200.tar.age.part","letter.txt"}
with targets.Target(dict(kind="smb",password="made-up-pass")) as t:
    for bad in ("letter.txt","../rooksaga-x","rooksaga-a/b"):
        try:
            t.remove(bad)
            raise SystemExit("touched "+bad)
        except targets.Trouble:
            pass


# The storage rests at times. The page knows it from the CI, and only from there.
def ci(name, **fields):
    return call("POST","/inventory/item",dict(name=name,fields=fields))


def state_with(*items):
    return dict(item={str(n):dict(name=name,fields=fields) for n,(name,fields) in enumerate(items)},relation={},place={},windows=())


noon = at("2027-05-03T12:00")
rests = lambda time_,*items,server="shed.example.org":nightly.rests(state_with(*items),server,time_,"Europe/London",noon)
evening = ("Shed",dict(address="shed.example.org",operating_times="Daily 17:00-23:00 (Europe/London)"))
r = rests("02:00",evening); assert not r["fits"] and r["other"] == "17:30" and r["name"] == "Shed" and "17:30 fits" in nightly.clash(r,"02:00")
assert rests("17:30",evening)["fits"] and rests("22:30",evening)["fits"] and not rests("22:50",evening)["fits"] and not nightly.clash(rests("17:30",evening),"17:30")
mixed = ("Shed",dict(address="shed.example.org",operating_times="Mon-Fri 17:00-23:00, Sat-Sun 04:00-23:00 (Europe/London)"))
r = rests("10:00",mixed); assert not r["fits"] and r["other"] == "17:30"
r = rests("10:00",("Shed",dict(address="shed.example.org",operating_times="Sat-Sun 04:00-23:00 (Europe/London)"))); assert not r["fits"] and r["other"] is None and "No time fits" in nightly.clash(r,"10:00")
assert rests("02:00",evening,server="shed")["other"] == "17:30", "the name of the CI is enough"
assert rests("02:00",("Shed",dict(address="shed.example.org"))) is None and rests("02:00",evening,server="barn.example.org") is None
assert rests("02:00",evening,("Lamp",dict(address="shed.example.org",operating_times="Daily 04:00-05:00 (Europe/London)"))) is None, "two different answers are none"

kept_rests = nightly.rests
nightly.rests = lambda state,server,time_,zone,now:kept_rests(state_with(evening),server,time_,zone,now)
assert "17:30 fits every day" in call("POST","/settings/backup/target",wanted | dict(keep=True),409,zone="Europe/London")["detail"]
r = call("POST","/settings/backup/target",wanted,zone="Europe/London"); assert r["other"] == "17:30" and r["clash"]
call("POST","/settings/backup/target",wanted | dict(time="17:30",keep=True),zone="Europe/London"); assert "backup:rests" not in waiting(datetime.now(UTC))
evening[1]["operating_times"] = "Daily 19:00-23:00 (Europe/London)"; assert "19:30 fits every day" in waiting(datetime.now(UTC))["backup:rests"]
nightly.rests = kept_rests
targets.KINDS["smb"] = real
# What an administrator has to look at is a task. Nobody else learns that the backup is missing.
nightly.open_tasks = lambda db,t,state:[("backup:missing",datetime.now(UTC).date(),"The automatic backup is missing","None was made yet.",datetime.now(UTC)-timedelta(days=1))] if t == tenant else []
seen = {by:[t for t in call("GET","/tasks",by=by)["tasks"] if t["kind"] == "backup"] for by in ("guide","helper","visitor","stranger")}
assert not seen["helper"]+seen["visitor"]+seen["stranger"], seen
task, = seen["guide"]; assert (task["key"],task["page"],task["overdue"],task["mine"],task["why"]) == ("backup:missing","Backup",True,True,"Only an administrator sees the backups"), task
assert logged and not [m for m in logged if "made-up-pass" in m or "AGE-SECRET" in m], "a secret stands in the log"
print("The automatic backup is right")
