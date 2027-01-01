"""The automatic backup: once a day to the target that an administrator tested, at the time that they chose.

The time is one on the wall and keeps its zone, so 02:00 stays 02:00 in summer. If the target does not answer, Rooksaga tries again
every half hour for six hours. If the server of the target is a CI that is switched off at times, the page says so before anybody
chooses such a time. A file is read back and compared before it counts as made. Then older ones go, and only those that this
installation made itself: the newest of each of 7 days, 4 weeks and 6 months stay."""
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import logging
import os
import re
import threading
from typing import Literal
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import clock, hours, rescue
import targets
from core import vault
from core.rights import manager

log = logging.getLogger("uvicorn.error")
AGAIN, GIVE_UP, FIRST = timedelta(minutes=30), timedelta(hours=6), "02:00"
AFTER_START, LEFT = timedelta(minutes=30), timedelta(minutes=30)
STAY = ((lambda d:d,7),(lambda d:d.isocalendar()[:2],4),(lambda d:(d.year,d.month),6))
MADE = re.compile(r"rooksaga-.+-(\d{4}-\d{2}-\d{2})-(\d{4})(-not-encrypted(-with-passwords)?)?\.tar\.(age|gz)")
KEY_AGE = timedelta(days=365)
_running = threading.Lock()


def secret():
    return vault.folder()/"backup-target.json"


def slot(at, zone, day):
    """The moment of a time on the wall. A time that a change of the clocks leaves out comes an hour later, one that comes twice counts once."""
    return datetime.combine(day,time.fromisoformat(at),ZoneInfo(zone)).astimezone(timezone.utc)


def around(p, now):
    """The last moment that has passed and the next one."""
    here = now.astimezone(ZoneInfo(p["zone"])).date()
    all_ = [slot(p["time"],p["zone"],here+timedelta(days=n)) for n in range(-1,3)]
    return max(s for s in all_ if s <= now), min(s for s in all_ if s > now)


def plan(db, tenant):
    """What counts now, or None. The password is never part of it."""
    row = db.execute("SELECT id,body,actor,recorded_at AS at FROM rescue_event WHERE tenant=%s AND action='target' ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    return row and dict(row["body"],id=row["id"],actor=row["actor"],at=row["at"])


def last(db, tenant):
    """The last file on the target and the last try that failed."""
    return [db.execute("SELECT body,recorded_at AS at FROM rescue_event WHERE tenant=%s AND action=%s AND body->>'way'='target' ORDER BY id DESC LIMIT 1",(tenant,action)).fetchone() for action in ("made","failed")]


def due(db, tenant, p, now):
    if not p or not p["on"]:
        return False
    before = around(p,now)[0]
    made, failed = last(db,tenant)
    return bool(before > p["at"] and now-before < GIVE_UP and not (made and made["at"] >= before) and not (failed and now-failed["at"] < AGAIN))


def stay(names):
    """Which of these files are kept."""
    dated = sorted(((date.fromisoformat(m[1]),m[2],n) for n in names if (m := MADE.fullmatch(n))),reverse=True)
    kept = {n for n in names if not MADE.fullmatch(n)}
    for of, count in STAY:
        seen = []
        for day,_,name in dated:
            if of(day) not in seen and len(seen) < count:
                seen.append(of(day))
                kept.add(name)
    return kept


def tidy(target, mine, today):
    """Only what this installation made goes, and what broke off more than a day ago."""
    there = target.names()
    old = (set(mine) & set(there))-stay(set(mine) & set(there))
    halves = {n for n in there if n.endswith(targets.PART) and (m := MADE.fullmatch(n.removesuffix(targets.PART))) and date.fromisoformat(m[1]) < today-timedelta(days=1)}
    for name in sorted(old | halves):
        target.remove(name)
    return len(old), len(set(mine) & set(there))-len(old)


def opened(p):
    """The target with its password. It may be used only with the server and the account for which it was given."""
    if p["kind"] != "smb":
        return p
    try:
        kept = json.loads(vault.read(secret()))
    except (OSError,ValueError):
        kept = {}
    if (kept.get("server"),kept.get("account")) != (p["server"],p["account"]):
        raise targets.Trouble("The password of the share is missing here. Enter it again under Settings, Backup.")
    return dict(p,password=kept["password"])


def save(connect, tenant, actor):
    """One backup to the target. Returns what is noted about it. Raises Trouble with a sentence for people, and notes that too."""
    if not _running.acquire(blocking=False):
        raise targets.Trouble("A backup is being made right now.")
    try:
        with connect() as db:
            p, now = plan(db,tenant), rescue.told(db,tenant)
            mine = [r["name"] for r in db.execute("SELECT body->>'name' AS name FROM rescue_event WHERE tenant=%s AND action='made' AND body->>'way'='target'",(tenant,)).fetchall()]
        try:
            if not p:
                raise targets.Trouble("No target is set.")
            if not rescue.ready(now):
                raise targets.Trouble("The recovery key is not made or not checked yet.")
            name, recipient, facts = *rescue.name_now(now), {}
            with targets.Target(opened(p)) as target:
                target.put(name,rescue.sealed(recipient,clock.plain,facts.update,now["way"] != "open"))
                seen = sha256()
                for piece in target.read(name):
                    seen.update(piece)
                if seen.hexdigest() != facts["digest"]:
                    target.remove(name)
                    raise targets.Trouble("The file came back changed, so it does not count.")
                body = dict(facts,name=name,version=rescue.build()["version"],way="target",passwords=now["way"] != "open")
                try:
                    body["removed"], body["kept"] = tidy(target,[*mine,name],clock.today())
                except targets.Trouble as e:
                    # The backup itself is good.
                    body["untidy"] = str(e)
        except targets.Trouble as e:
            says = str(e)
        except Exception as e:
            log.error("Automatic backup failed: %s",type(e).__name__)
            says = "Rooksaga could not finish the file. The log of the server names the kind of error."
        else:
            with connect() as db:
                db.execute("INSERT INTO rescue_event(tenant,action,recipient,body,actor) VALUES (%s,'made',%s,%s,%s)",(tenant,recipient,Jsonb(body),actor))
            return body
        with connect() as db:
            db.execute("INSERT INTO rescue_event(tenant,action,body,actor) VALUES (%s,'failed',%s,%s)",(tenant,Jsonb(dict(way="target",says=says)),actor))
        raise targets.Trouble(says)
    finally:
        _running.release()


def tick(connect, now=None, start=lambda work: threading.Thread(target=work,daemon=True,name="backup").start()):
    """Looks whether it is time. The work runs beside the other timed work, because a slow target must not stop that."""
    tenant = os.getenv("APP_STORE_TENANT")
    if not tenant or _running.locked():
        return False
    with connect() as db:
        if not due(db,tenant,plan(db,tenant),now or datetime.now(timezone.utc)):
            return False

    def work():
        try:
            save(connect,tenant,"schedule")
        except targets.Trouble:
            pass
        except Exception as e:
            log.error("Automatic backup not noted: %s",type(e).__name__)
    start(work)
    return True


def rests(state, server, at, zone, now):
    """What the inventory knows about the server of the target: when it runs, whether this time fits every day, and one that does.
    None if no CI fits, if nothing says when it runs, or if several say different things."""
    from told import known_addresses
    wanted = server.casefold()
    found = {r for r in known_addresses(state)[0].get(wanted,()) if r in state["item"]} | {r for r,i in state["item"].items() if i["name"].casefold() in (wanted,wanted.split(".")[0])}
    known = {r:w for r in sorted(found) if (w := hours.weeks(state,r))}
    if not known or len({tuple(sorted({t for _,t in w})) for w in known.values()}) != 1:
        return None
    ref, weeks = next(iter(known.items()))
    spans, here = hours.spans(state,ref,now,now+timedelta(days=10)), now.astimezone(ZoneInfo(zone)).date()

    def fits(time_, before, after):
        return all(any(a <= s-before and s+after <= b for a,b in spans) for s in (slot(time_,zone,here+timedelta(days=n)) for n in range(2,9)))
    every = [f"{(int(at[:2])*60+int(at[3:])//30*30+n*30)//60%24:02}:{(int(at[3:])//30*30+n*30)%60:02}" for n in range(1,49)]
    other = next((t for t in every if fits(t,AFTER_START,LEFT)),None)
    return dict(item=ref,name=state["item"][ref]["name"],times=" and ".join(sorted({t for _,t in weeks})),fits=fits(at,timedelta(0),LEFT/2),other=other)


def clash(r, at):
    if not r or r["fits"]:
        return ""
    return f"{r['name']} runs {r['times']}. At {at} it is off, at least on some days."+(f" {r['other']} fits every day." if r["other"] else " No time fits every day, so some days stay without a backup.")


def open_tasks(db, tenant, state, now=None):
    """What an administrator has to look at: key of the task, its version, title, what to do, and since when."""
    now, result = now or datetime.now(timezone.utc), []
    p, told = plan(db,tenant), rescue.told(db,tenant)
    if p and p["on"]:
        made, failed = last(db,tenant)
        before = around(p,now)[0]
        if now-before < GIVE_UP:
            before = slot(p["time"],p["zone"],before.astimezone(ZoneInfo(p["zone"])).date()-timedelta(days=1))
        if before > p["at"] and not (made and made["at"] >= before):
            result.append(("backup:missing",before.date(),"The automatic backup is missing",
                           ("The last one is from "+made["at"].astimezone(ZoneInfo(p["zone"])).date().isoformat() if made else "None was made yet")+". "+
                           ("The last try said: "+failed["body"]["says"] if failed and failed["at"] > p["at"] else "Rooksaga was not running at that time."),before))
        text = clash(r := rests(state,p["server"],p["time"],p["zone"],now),p["time"])
        if text and r["other"]:
            result.append(("backup:rests",r["times"]+p["time"],"The backup falls into a time when its target is off",text,now))
    if p and p["on"] and told["way"] == "encrypted" and told["checked"] and now-told["checked"]["at"] > KEY_AGE:
        result.append(("backup:key",told["checked"]["at"].date(),"Do you still have the recovery key?","Nobody has shown for a year that the recovery key is still there. Enter it once.",told["checked"]["at"]+KEY_AGE))
    return result


def waiting(db, tenant, state):
    for key,version,title,ask,since in open_tasks(db,tenant,state):
        yield dict(key=key,version=version,title=title,ask=ask,since=clock.day_of(since),why="Only an administrator sees the backups",overdue=True,
                   page="Backup",administrators=True,full=True)


class Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    kind: Literal["smb","nfs"]
    server: str = Field(min_length=1,max_length=253)
    share: str = Field(min_length=1,max_length=400)
    folder: str = Field(default="",max_length=400)
    account: str = Field(default="",max_length=200)
    password: str = Field(default="",max_length=400)
    time: str = Field(default=FIRST,pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    keep: bool = False


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True)
    on: bool


def register_nightly(app, identity, connect):
    from fastapi import Depends, HTTPException
    from core.inventory import resolve, snapshot

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    def inventory(db, tenant):
        state = snapshot(db,tenant)
        resolve(state)
        return state

    def note(db, user, p, on):
        body = {k:p[k] for k in ("kind","server","share","folder","account","time","zone")}
        db.execute("INSERT INTO rescue_event(tenant,action,body,actor) VALUES (%s,'target',%s,%s)",(user.tenant,Jsonb(dict(body,on=on)),user.subject))

    @app.get("/settings/backup/target")
    def show(user=Depends(administrator)):
        now = datetime.now(timezone.utc)
        with connect() as db:
            p = plan(db,user.tenant)
            made, failed = last(db,user.tenant)
            r = rests(inventory(db,user.tenant),p["server"],p["time"],p["zone"],now) if p else None
        # A failure is shown until a backup came after it.
        return dict(target=p,made=made,failed=failed if failed and not (made and made["at"] > failed["at"]) else None,next=around(p,now)[1] if p and p["on"] else None,
                    rests=r,clash=clash(r,p["time"]) if p else "",running=_running.locked(),first=FIRST)

    @app.post("/settings/backup/target")
    def choose(w:Wanted,user=Depends(administrator)):
        """Tests it. With `keep` it is saved and turned on, but only after the test passed."""
        p = dict(w.model_dump(exclude={"password","keep"}),server=w.server.strip(),account=w.account.strip() if w.kind == "smb" else "",zone=getattr(clock.zone(),"key","UTC"))
        try:
            if w.kind == "smb" and not p["account"]:
                raise targets.Trouble("Enter an account. Rooksaga does not write into a share that is open to everybody.")
            with targets.Target(dict(p,password=w.password) if w.password else opened(p)) as target:
                free = target.test()
        except targets.Trouble as e:
            raise HTTPException(422,str(e)) from None
        with connect() as db:
            r = rests(inventory(db,user.tenant),p["server"],p["time"],p["zone"],datetime.now(timezone.utc))
            text = clash(r,p["time"])
            if w.keep:
                if text and r["other"]:
                    raise HTTPException(409,text)
                if not rescue.ready(rescue.told(db,user.tenant)):
                    raise HTTPException(409,"First make a recovery key and enter it once.")
                if w.kind == "smb" and w.password:
                    vault.write(secret(),json.dumps(dict(server=p["server"],account=p["account"],password=w.password)))
                elif w.kind != "smb":
                    vault.remove(secret())
                note(db,user,p,True)
        return dict(free=free,clash=text,other=r["other"] if text else None,said="The automatic backup is on." if w.keep else "Rooksaga wrote a file there, read it back and removed it.")

    @app.post("/settings/backup/target/switch")
    def switch(s:Switch,user=Depends(administrator)):
        with connect() as db:
            p = plan(db,user.tenant)
            if not p:
                raise HTTPException(409,"No target is set.")
            note(db,user,p,s.on)
        return dict(said="The automatic backup is on." if s.on else "The automatic backup is off. The files on the target stay.")

    @app.post("/settings/backup/target/now")
    def at_once(user=Depends(administrator)):
        try:
            return save(connect,user.tenant,user.subject)
        except targets.Trouble as e:
            raise HTTPException(422,str(e)) from None
