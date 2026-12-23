"""What we pay for, compared with what we use. Numbers for people who decide, nothing is bought or cancelled here.

"Not used" needs evidence. Where nobody read a number, the answer is "unknown". A forecast is always an estimate."""
import calendar
import os
from datetime import date, datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

import owned
from integrations import manager

# Less than a week says nothing about a month.
ENOUGH = 7
IDLE = 90
SOON = 30


def refuse(status, text):
    raise HTTPException(status,text)


def line_key(text):
    return " ".join(text.split()).casefold()


def seats(db, tenant):
    """Contract to line to the places given away."""
    found = {}
    for r in db.execute("""SELECT DISTINCT ON (contract,line,kind,ref) contract,line,kind,ref,active,recorded_at FROM seat
            WHERE tenant=%s ORDER BY contract,line,kind,ref,id DESC""",(tenant,)):
        found.setdefault(str(r["contract"]),{}).setdefault(r["line"],[]).append(r)
    return found


def readings(db, tenant):
    """Contract to kind and line to its readings, the oldest first. Of one day the last one counts."""
    found = {}
    for r in db.execute("""SELECT DISTINCT ON (contract,kind,line,read_on) contract,kind,line,value,read_on FROM contract_reading
            WHERE tenant=%s ORDER BY contract,kind,line,read_on,id DESC""",(tenant,)):
        found.setdefault(str(r["contract"]),{}).setdefault((r["kind"],r["line"]),[]).append((r["read_on"],r["value"]))
    return found


def lasts(rows):
    """When a balance ends, by the average use so far. A payment in between is no use."""
    spent = days = 0
    for (a,before),(b,after) in zip(rows,rows[1:]):
        if after <= before:
            spent += before-after
            days += (b-a).days
    if days < ENOUGH or not spent:
        return None
    left = rows[-1][1]*days//spent
    return rows[-1][0]+timedelta(days=left) if left <= 3660 else None


class Usage:
    def __init__(self, db, tenant, state, entries, today):
        self.db, self.tenant, self.state, self.entries, self.today = db, tenant, state, entries, today
        self.seats, self.read, self.own = seats(db,tenant), readings(db,tenant), None

    def name(self, r):
        if r["kind"] == "party":
            e = self.entries.get(r["ref"])
            return (e["name"],e["active"]) if e else ("Somebody who is not there any more",False)
        i = self.state["item"].get(r["ref"])
        return (i["name"],i.get("life",{}).get("state") != "retired") if i else ("Something that is not there any more",False)

    def line(self, key, l):
        rows, read = self.seats.get(key,{}).get(line_key(l["name"]),[]), self.read.get(key,{}).get(("used",line_key(l["name"])))
        given = [r for r in rows if r["active"]]
        changed = max((r["recorded_at"].date() for r in rows),default=None)
        # A number read at the provider is newer than what was given away here, or the other way round.
        by_number = bool(read) and (changed is None or read[-1][0] > changed or not given and read[-1][0] == changed)
        used = read[-1][1] if by_number else len(given) if rows else None
        at = read[-1][0] if by_number else changed
        who = [dict(kind=r["kind"],ref=r["ref"],name=self.name(r)[0],there=self.name(r)[1]) for r in given]
        return dict(name=l["name"],paid=l["quantity"],used=used,free=None if used is None else max(l["quantity"]-used,0),over=max((used or 0)-l["quantity"],0),at=at,
                    who=sorted(who,key=lambda w:w["name"].casefold()),idle=used is not None and used < l["quantity"] and (self.today-at).days >= IDLE)

    def spending(self):
        """This month, exactly as on the Usage page."""
        if self.own is None:
            from usage import report, window
            start, end, since, until = window(None,None,datetime.now(timezone.utc))
            told = report(self.db,self.tenant,since,until,integration="openrouter")
            rows = [dict(amount=m["amount"],currency=m["currency"],state=m["charge_state"]) for m in told["money"]]
            days, whole = (end-start).days+1, calendar.monthrange(end.year,end.month)[1]
            guess = [dict(amount=str(round(float(r["amount"])/days*whole,2)),currency=r["currency"]) for r in rows] if days >= ENOUGH and len(rows) == 1 else []
            self.own = dict(since=start,calls=told["totals"]["calls"],unknown=told["totals"]["unknown_calls"],money=rows,month=guess)
        return self.own

    def of(self, key, c):
        lines = [self.line(key,l) for l in c["lines"]]
        balance = self.read.get(key,{}).get(("balance",""))
        end = lasts(balance) if balance else None
        known = {line_key(l["name"]) for l in c["lines"]}
        lost = sum(r["active"] for line,rows in self.seats.get(key,{}).items() if line not in known for r in rows)
        return dict(lines=lines,lost=lost,balance=balance and dict(amount=balance[-1][1],on=balance[-1][0],until=end,daily=key in daily(self.db,self.tenant)),ai=self.spending() if c["counts"] == "ai" else None)

    def urgent(self, key, c):
        """What cannot wait: too many in use, a place of somebody who left, a balance that ends soon."""
        u = self.of(key,c)
        for l in u["lines"]:
            if l["over"]:
                yield dict(what=f"{l['name']}: {l['used']} in use, {l['paid']} paid",on=self.today)
            for w in l["who"]:
                if not w["there"]:
                    yield dict(what=f"{l['name']}: {w['name']} has a place, but is not active any more",on=self.today)
        end = u["balance"] and u["balance"]["until"]
        if end and end <= self.today+timedelta(days=SOON):
            yield dict(what="The balance may run out, by the use so far",on=end)


BY_APP = "app:openrouter"
tried = {}      # Contract to the day of the last try. A source that refuses is not asked again every few minutes.


def app_ready(db, tenant):
    from apps import openrouter
    from integrations import current
    return current(db,tenant,"openrouter")["enabled"] and openrouter.ready()


def keep_balance(db, tenant, record, cents, today):
    db.execute("INSERT INTO contract_reading(tenant,contract,kind,line,value,read_on,actor) VALUES (%s,%s,'balance','',%s,%s,%s)",(tenant,record,cents,today,BY_APP))


def daily(db, tenant):
    """Contracts of which the app read the last balance. A number that a person enters by hand ends that."""
    return {str(r["contract"]):r["read_on"] for r in db.execute("""SELECT * FROM (SELECT DISTINCT ON (contract) contract,actor,read_on FROM contract_reading
        WHERE tenant=%s AND kind='balance' ORDER BY contract,id DESC) x WHERE actor=%s""",(tenant,BY_APP))}


def tick(connect):
    """Reads the balance once a day where an administrator asked for it. The estimate and the warning follow by themselves."""
    tenant = os.getenv("APP_STORE_TENANT")
    if not tenant:
        return 0
    with connect() as db:
        today = owned.today_of(db)
        rows = owned.records(db,tenant)
        wanted = [k for k,on in daily(db,tenant).items() if on < today and tried.get(k) != today and rows.get(k,{}).get("counts") == "ai" and rows[k]["currency"] == "USD"]
        if not wanted or not app_ready(db,tenant):
            return 0
    tried.update({k:today for k in wanted})
    from apps import openrouter
    # No transaction is open while the provider is asked.
    cents = openrouter.balance()
    if cents is None:
        return 0
    with connect() as db:
        for key in wanted:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('owned'))",(tenant,))
            if key in daily(db,tenant):
                keep_balance(db,tenant,key,cents,today)
    return len(wanted)


class Seat(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    line: str = Field(min_length=1,max_length=120)
    kind: Literal["party","item"]
    ref: str = Field(min_length=1,max_length=64)
    active: bool = True


class Reading(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    kind: Literal["used","balance"]
    line: str = Field(default="",max_length=120)
    value: int = Field(ge=0,le=10**12)
    on: date


def register_used(app, identity, connect):
    from articles import directory
    from inventory import retired, snapshot

    def contract(db, user, record):
        if not manager(user):
            refuse(403,"Administrator required")
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('owned'))",(user.tenant,))
        row = owned.records(db,user.tenant).get(str(record))
        if not row or row["type"] != "contract":
            refuse(404,"Unknown record")
        return row

    def line_of(row, text):
        if line_key(text) not in {line_key(l["name"]) for l in row["lines"]}:
            refuse(422,"This contract has no such line. Add it to what the contract covers first.")
        return line_key(text)

    @app.post("/owned/contracts/{record}/seat")
    def give(record:UUID,s:Seat,user=Depends(identity)):
        """Somebody or something gets one of the paid places, or gives it back."""
        with connect() as db:
            row = contract(db,user,record)
            now = next((r["active"] for r in seats(db,user.tenant).get(str(record),{}).get(line_key(s.line),[]) if (r["kind"],r["ref"]) == (s.kind,s.ref)),False)
            if now == s.active:
                refuse(409,"This is recorded already.")
            line = line_of(row,s.line) if s.active else line_key(s.line)
            if s.active:
                if s.kind == "party" and not directory(db,user.tenant).get(s.ref,{}).get("active"):
                    refuse(422,"Choose an active person or group.")
                state = snapshot(db,user.tenant) if s.kind == "item" else None
                if state and (s.ref not in state["item"] or retired(state,s.ref)):
                    refuse(422,"Choose an item that is not retired.")
            db.execute("INSERT INTO seat(tenant,contract,line,kind,ref,active,actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",(user.tenant,record,line,s.kind,s.ref,s.active,user.subject))
        return dict(saved=True)

    @app.post("/owned/contracts/{record}/reading")
    def read(record:UUID,r:Reading,user=Depends(identity)):
        """A number that a person read at the provider."""
        with connect() as db:
            row = contract(db,user,record)
            line = line_of(row,r.line) if r.kind == "used" else ""
            if r.kind == "balance" and not row["currency"]:
                refuse(422,"Say the currency of the contract first.")
            if not date(2000,1,1) <= r.on <= owned.today_of(db):
                refuse(422,"Choose the day you read it. It cannot be in the future.")
            db.execute("INSERT INTO contract_reading(tenant,contract,kind,line,value,read_on,actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",(user.tenant,record,r.kind,line,r.value,r.on,user.subject))
        return dict(saved=True)

    @app.post("/owned/contracts/{record}/balance")
    def ask(record:UUID,user=Depends(identity)):
        """The app reads the balance now, and from then on once a day."""
        import httpx
        from apps import openrouter

        def fits(db):
            row = contract(db,user,record)
            if row["counts"] != "ai" or row["currency"] != "USD":
                refuse(422,"This works for the contract of the AI provider, in USD.")
            if not app_ready(db,user.tenant):
                refuse(409,"Enable OpenRouter in the App Store first.")
        with connect() as db:
            fits(db)
        try:
            cents = openrouter.balance()
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401,403):
                refuse(409,"This key may not read the balance. That needs a management key, or a key made by the owner of the account.")
            refuse(502,"The provider did not answer as expected. Try again later.")
        except Exception:
            refuse(502,"The provider did not answer as expected. Try again later.")
        if cents is None:
            refuse(502,"The provider did not say what is left.")
        with connect() as db:
            fits(db)
            keep_balance(db,user.tenant,record,cents,owned.today_of(db))
        return dict(amount=cents)
