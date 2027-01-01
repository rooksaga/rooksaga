"""What a provider says about an account that somebody pays for: licences, the end date and the mail domains.

An app reads it (capability "subscription.read"). The contract that pays for the account is found by its name if only one is possible.
Otherwise a person is asked once, and what a person said always counts. The contract is never changed from here. Where the two differ,
its page says so. A mail record that was in order and no longer is becomes one task."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import logging
import os
import re
from types import SimpleNamespace
from typing import Literal
from uuid import UUID

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from psycopg.types.json import Jsonb

from core import clock
from core.appstate import current, having
from core.dots import readable
from core.rights import manager, role

log = logging.getLogger("rooksaga.subscribed")
FRESH, AGAIN = timedelta(hours=23), timedelta(hours=3)
PARTS = ("plan","domains")
SILENT = "It did not answer. It is tried again."
# What a mail domain needs in the public DNS, the attribute it stands under, and what happens without it.
RECORDS = {"mx":("MX","mail_arriving","Without MX no mail arrives."),
           "spf":("SPF","mail_senders","Without SPF other servers can take your mail for spam."),
           "dkim":("DKIM","mail_signed","Without DKIM other servers can take your mail for spam.")}


def sources():
    """Apps that can say what is subscribed. Each says so in its manifest."""
    return having("subscription.read")


def mark(settings):
    return hashlib.sha256(settings["endpoint"].encode()).hexdigest()[:32]


def accounts(db, tenant):
    """Every connected account, also a paused one: what it said last still stands, with its date."""
    return [dict(source=k,app=a,connection=n,settings=c,account=mark(c),title=a.manifest["name"]+" · "+n)
            for k,a in sources().items() if current(db,tenant,k)["enabled"] for n,c in a.connections().items()]


def rows(db, tenant, a, part, good=True):
    """Its readings of one kind, the oldest first."""
    return db.execute("SELECT * FROM provider_reading WHERE tenant=%s AND source=%s AND connection=%s AND account=%s AND part=%s"+(" AND problem=''" if good else "")+" ORDER BY id",
                      (tenant,a["source"],a["connection"],a["account"],part)).fetchall()


def last(db, tenant, a, part, good=False):
    return db.execute("SELECT * FROM provider_reading WHERE tenant=%s AND source=%s AND connection=%s AND account=%s AND part=%s"+(" AND problem=''" if good else "")+" ORDER BY id DESC LIMIT 1",
                      (tenant,a["source"],a["connection"],a["account"],part)).fetchone()


def refresh(connect, tenant, force=False):
    """Once a day. A failure is noted, and the answer before it stays."""
    now, asked, changed = datetime.now(timezone.utc), 0, False
    with connect() as db:
        due = []
        for a in accounts(db,tenant):
            before = [last(db,tenant,a,p) for p in PARTS]
            if not a["settings"].get("paused") and (force or not all(before) or any(now-r["checked_at"] >= (AGAIN if r["problem"] else FRESH) for r in before)):
                due.append(a)
    for a in due:
        # No transaction is open while a provider is asked.
        try:
            said = a["app"].subscription(a["settings"])
        except Exception as exc:
            from apps.saved import Told
            # Only the kind of failure, or a sentence that the app wrote for a person. Anything else can repeat an address.
            log.warning("Subscription not read: %s",type(exc).__name__)
            said = {p:dict(body=None,problem=str(exc) if isinstance(exc,Told) else SILENT) for p in PARTS}
        asked += 1
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('subscribed'))",(tenant,))
            for part in PARTS:
                body, problem = said[part]["body"] or {}, said[part]["problem"]
                before, good = last(db,tenant,a,part), last(db,tenant,a,part,True)
                if before and before["problem"] == problem and before["body"] == body:
                    db.execute("UPDATE provider_reading SET checked_at=now() WHERE id=%s",(before["id"],))
                    continue
                db.execute("INSERT INTO provider_reading(tenant,source,connection,account,part,body,problem) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                           (tenant,a["source"],a["connection"],a["account"],part,Jsonb(body),problem))
                changed |= part == "domains" and not problem and (not good or good["body"] != body)
    if changed:
        from core import dots
        dots.later(connect,tenant)
    return asked


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else 0


def called(a, contract):
    """2 if the contract carries the whole name of the product, 1 if only the name of its maker stands somewhere in it, else 0."""
    plain = lambda text:" ".join(re.findall(r"\w+",text.casefold()))
    product = plain(a["app"].manifest["name"])
    if f" {product} " in f" {plain(contract['name'])} ":
        return 2
    return int(product.split()[0] in plain(contract["name"]+" "+contract["provider"]))


def number(a):
    return a["source"], a["connection"], a["account"]


def active(contracts):
    return {k:c for k,c in contracts.items() if c["type"] == "contract" and c["state"] == "active"}


def paid_by(db, tenant, known, contracts):
    """Which contract pays for which account, and whether a person said so. An account that is not in it is a question.

    Nobody is asked what can only be one way: one contract carries the whole name of the product, and one account of it is connected.
    That is never saved, so it follows the contracts. What a person said comes first, also that it is none."""
    said = {(r["source"],r["connection"],r["account"]):r["contract"] and str(r["contract"]) for r in db.execute("""SELECT DISTINCT ON (source,connection,account) *
        FROM provider_contract WHERE tenant=%s ORDER BY source,connection,account,id DESC""",(tenant,)).fetchall()}
    found = {}
    for a in known:
        if number(a) in said:
            found[number(a)] = (said[number(a)],True)
            continue
        same = [k for k,c in active(contracts).items() if called(a,c) == 2]
        if len(same) == 1 and sum(b["source"] == a["source"] for b in known) == 1:
            found[number(a)] = (same[0],False)
    return found


def payer(links, a):
    return links.get(number(a),(None,False))[0]


def broken(readings):
    """Domain to each record that was in order once and is not any more, with the moment of the reading that said so first."""
    state = {}
    for r in readings:
        now = {d["name"]:d for d in r["body"]["domains"]}
        state = {name:state.get(name,{}) for name in now}
        for name,d in now.items():
            for k in RECORDS:
                if d[k] is True:
                    state[name][k] = ""
                elif d[k] is False and state[name].get(k) == "":
                    state[name][k] = r["recorded_at"]
    return {name:lost for name,known in state.items() if (lost := {k:at for k,at in known.items() if at})}


def says(db, tenant):
    """What each connected account says about a mail domain: each record as True, False or, if it is not clear, None. lost: what it once called in order."""
    found = {}
    for a in accounts(db,tenant):
        if good := last(db,tenant,a,"domains",True):
            lost = broken(rows(db,tenant,a,"domains"))
            for d in good["body"]["domains"]:
                found.setdefault(d["name"],dict({k:d[k] for k in RECORDS},by=a["app"].manifest["name"],since=clock.day_of(good["recorded_at"]),lost=sorted(lost.get(d["name"],()))))
    return found


def differs(contract, ends, today):
    """What the contract says about its end, if it is something else. A day more or less is only the zone of the provider."""
    import owned
    own = sorted(d for d in (owned.renews(contract,today),owned.day(contract["end"])) if d)
    if not ends or any(abs((d-date.fromisoformat(ends)).days) <= 1 for d in own):
        return None
    return dict(own=own[0] if own else None)


class Shown:
    """For the page of each contract. Administrators only, as everything about what is paid."""
    def __init__(self, db, tenant, today, contracts):
        self.db, self.tenant, self.today, self.known = db, tenant, today, accounts(db,tenant)
        self.links = paid_by(db,tenant,self.known,contracts)

    def reading(self, a, part):
        now, good = last(self.db,self.tenant,a,part), last(self.db,self.tenant,a,part,True)
        # A failure is newer than the numbers. They stay, with the day on which they were right.
        return dict(good["body"] if good else {},on=clock.day_of(good["checked_at"]) if good else None,problem=now["problem"] if now else SILENT)

    def of(self, record, contract):
        """What the provider says, and the accounts that nobody assigned to a contract yet."""
        said, free = [], []
        for a in self.known:
            at = payer(self.links,a)
            name = dict(source=a["source"],connection=a["connection"],title=a["title"],provider=a["app"].manifest["name"])
            if at == record:
                plan = self.reading(a,"plan")
                lost = broken(rows(self.db,self.tenant,a,"domains"))
                domains = self.reading(a,"domains")
                domains["domains"] = [dict(d,shown=readable(d["name"]),lost={RECORDS[k][0]:clock.day_of(at) for k,at in lost.get(d["name"],{}).items()}) for d in domains.get("domains",[])]
                said.append(name|dict(found=not self.links[number(a)][1],plan=plan,differs=differs(contract,plan.get("ends"),self.today),domains=domains))
            elif not at and contract["state"] == "active":
                # The name of the maker is enough to offer it openly on the right contract.
                free.append(name|dict(fits=called(a,contract) > 0))
        return dict(said=said,free=free)


def feed(db, tenant):
    """The mail domains, for each CI that the contract pays for, in the form of every other source. None if there is nothing to tell."""
    import owned
    known = accounts(db,tenant)
    if not known:
        return None
    contracts, found = owned.records(db,tenant), []
    links = paid_by(db,tenant,known,contracts)
    for a in known:
        contract, good = contracts.get(payer(links,a)), last(db,tenant,a,"domains",True)
        if not contract or contract["state"] != "active" or not good:
            continue
        listed = [d for d in good["body"]["domains"] if d["verified"]]
        fields = {"mail_domains":", ".join(d["name"] for d in listed)}|{name:", ".join(d["name"] for d in listed if d[k]) for k,(_,name,_) in RECORDS.items()}
        found += [dict(ref=f"mail:{a['account']}:{p['ref']}",item=p["ref"],how="its contract pays for this",source="mail",external=a["account"]+":"+p["ref"],name="",fields={k:v for k,v in fields.items() if v})
                  for p in contract["pays_for"] if p["kind"] == "item"]
    title = next(iter({a["app"].manifest["name"] for a in known}))
    return dict(provider="subscribed",connection="",title=title,app=SimpleNamespace(manifest={"dots":{"mail":"is"}},discover=lambda _:(found,{})))


def waiting(db, tenant, state):
    """Which contract pays for an account, if that is not clear by itself, and one task for each domain that lost a record.
    That one is gone when the record is back, or when a person says that it is intended."""
    from core import cards
    import owned
    known = accounts(db,tenant)
    if not known:
        return
    contracts, right = owned.records(db,tenant), cards.refused(db,tenant)
    links = paid_by(db,tenant,known,contracts)
    for a in known:
        contract, ask, good = payer(links,a), (f"mail:{a['source']}:{a['connection']}",a["account"]), [r for p in PARTS if (r := last(db,tenant,a,p,True))]
        if number(a) not in links and ask not in right and good:
            near = sorted(active(contracts).values(),key=lambda c:(-called(a,c),c["name"].casefold()))
            yield dict(key=ask[0],version=ask[1],since=None,party=None,administrators=True,full=True,stays=True,why="Only an administrator sees what is paid",
                       title=f"Which contract pays for {a['title']}?",more=dict(source=a["source"],connection=a["connection"],account=a["title"],contracts=[dict(
                           record=c["record"],name=c["name"],fits=called(a,c) > 0 and sum(called(a,o) > 0 for o in near) == 1) for c in near]),
                       ask="What it says about licences, the end date and the mail domains then stands on the page of that contract. Nothing in the contract changes.")
        used = [p["ref"] for p in contracts[contract]["pays_for"] if p["kind"] == "item" and p["ref"] in state["item"]] if contract in contracts else []
        for name,lost in sorted(broken(rows(db,tenant,a,"domains")).items()):
            what = [RECORDS[k][0] for k in RECORDS if k in lost]
            since, version = min(lost.values()), " ".join(f"{k}{int(at.timestamp())}" for k,at in sorted(lost.items()))
            key = f"mail:{a['source']}:{a['connection']}:{name}"
            if (key,version) in right:
                continue
            words = what[0] if len(what) == 1 else ", ".join(what[:-1])+" and "+what[-1]
            yield dict(key=key,version=version,since=clock.day_of(since),item=used[0] if used else "",party=contracts[contract]["party"] if contract in contracts else None,
                       because="is responsible for its contract",why="Nobody is recorded as responsible",more=dict(record=contract if contract in contracts else "",source=a["source"]),title=f"{readable(name)}: {words} {'is' if len(what) == 1 else 'are'} no longer in order",
                       ask=f"{a['title']} says so. It was in order at an earlier reading. "+" ".join(RECORDS[k][2] for k in RECORDS if k in lost)+
                           " Put it back where the domain is managed. If it is still there, let the provider check again. This task goes away with the next daily reading.")


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(min_length=1,max_length=64)
    connection: str = Field(min_length=1,max_length=63)
    on: bool


class Right(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1,max_length=400)
    version: str = Field(min_length=1,max_length=100)
    answer: Literal["right"] = "right"


def register_subscribed(app, identity, connect):
    from core import cards
    import owned
    from core import tasks

    @app.post("/owned/contracts/{record}/account")
    def pays(record:UUID,b:Account,user=Depends(identity)):
        """This contract pays for that account, or no longer. Nothing in the contract changes."""
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('subscribed'))",(user.tenant,))
            contract = owned.records(db,user.tenant).get(str(record))
            if not contract or contract["type"] != "contract":
                raise HTTPException(404,"Unknown record")
            a = next((a for a in accounts(db,user.tenant) if (a["source"],a["connection"]) == (b.source,b.connection)),None)
            if not a:
                raise HTTPException(409,"This account is not connected any more. Look at the App Store.")
            now = payer(paid_by(db,user.tenant,accounts(db,user.tenant),owned.records(db,user.tenant)),a)
            if b.on == (now == str(record)):
                raise HTTPException(409,"This is recorded already.")
            if now and now != str(record):
                raise HTTPException(409,"Another contract pays for this account already. Take it back there first.")
            if b.on and contract["state"] != "active":
                raise HTTPException(422,"This contract has ended. Choose the one that pays now.")
            db.execute("INSERT INTO provider_contract(tenant,source,connection,account,contract,actor) VALUES (%s,%s,%s,%s,%s,%s)",
                       (user.tenant,a["source"],a["connection"],a["account"],record if b.on else None,user.subject))
        from core import dots
        dots.later(connect,user.tenant)
        return dict(saved=True)

    @app.post("/tasks/mail")
    def right(r:Right,user=Depends(identity)):
        """The person who has the task says that the record is meant to be gone. If something else breaks, it is asked again."""
        if role(user) == "reader":
            raise HTTPException(403,"Your role can only read.")
        with connect() as db:
            cards.lock(db,user.tenant)
            t = next((t for t in tasks.waiting(db,user)[0] if t["key"] == r.key and t["mine"] and t["kind"] == "mail"),None)
            if not t or t["version"] != r.version:
                raise HTTPException(409,"This task changed or is already done. The list shows the current state.")
            cards.keep(db,user,r.key,r.version,"no",f"No contract pays for {t['account']}." if "contracts" in t else f"“{t['title']}” is intended.",cards.newest(db,user.tenant))
        return dict(saved=True)
