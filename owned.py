"""Things we own and contracts we pay for, and which services depend on them.

An asset is the device, an item is what it does: when a device is replaced, the item keeps its history. Neither
assets nor contracts take part in the impact calculation, they only use its answer. Amounts are whole cents."""
import calendar
from datetime import date, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.articles import directory
from core import clock
import contracts
from core import dots
import catalogue
from core.attributes import LIST, MAKERS, agreed
from core.impact import impact
from core.rights import manager
from core.responsible import Finder, members, recorded
from core.inventory import Change, change, parents, resolve, retired, snapshot

KINDS = ("Computer","Storage","Part","Network device","Phone or tablet","Screen or sound","Sensor or controller","Household device","Other")
STATES = ("ordered","in stock","in use","in repair","retired","disposed")
GONE = ("retired","disposed")
PERIODS = {1:"month",3:"3 months",6:"6 months",12:"year",24:"2 years",36:"3 years"}
# Only administrators see these. Everyone else learns that the record exists, not what it costs or its numbers.
PRIVATE = {"asset":("serial","supplier","amount","currency","receipt","note"),
           "contract":("customer","number","support","amount","currency","period","usage_based","lines","counts","payment","document","note")}
# What an owner sees too.
PRICE = {"asset":("amount","currency"),"contract":("amount","currency","period","usage_based","lines")}
SOON = 30
UNCONFIRMED = timedelta(days=365)
Text = Field(default="",max_length=200,pattern=r"^[^\x00-\x1f]*$")
Link = Field(default="",max_length=500,pattern=r"^(https://[^\s<>\"]+)?$")
Money = Field(default=None,ge=0,le=10**12)
Currency = Field(default="",pattern=r"^([A-Z]{3})?$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Asset(Strict):
    name: str = Field(min_length=1,max_length=120,pattern=r"^[^\x00-\x1f]*$")
    kind: Literal[KINDS]
    state: Literal[STATES] = "in stock"
    quantity: int = Field(default=1,ge=1,le=100000)
    maker: str = Text
    model: str = Text
    serial: str = Text
    bought_on: date | None = None
    supplier: str = Text
    amount: int | None = Money
    currency: str = Currency
    warranty_until: date | None = None
    warranty_from: Literal["","receipt","maker","estimate"] = ""
    replace_on: date | None = None
    updates: Literal["","full","security","ended"] = ""
    updates_until: date | None = None
    updates_from: str = Link
    place: str = Field(default="",max_length=128)
    party: UUID | None = None
    part_of: UUID | None = None
    receipt: str = Link
    note: str = Field(default="",max_length=1000,pattern=r"^[^\x00]*$")


class Pays(Strict):
    kind: Literal["item","asset"]
    ref: str = Field(min_length=1,max_length=128)


class Contract(Strict):
    name: str = Field(min_length=1,max_length=120,pattern=r"^[^\x00-\x1f]*$")
    provider: str = Field(min_length=1,max_length=120,pattern=r"^[^\x00-\x1f]*$")
    kind: Literal[tuple(contracts.KINDS)] = "other"
    website: str = Link
    customer: str = Text
    number: str = Text
    holder: str = Text
    party: UUID | None = None
    state: Literal["active","ended"] = "active"
    start: date | None = None
    end: date | None = None
    renewal: Literal["automatic","by hand","none","prepaid"] = "automatic"
    renews_on: date | None = None
    renew_months: Literal[tuple(PERIODS)] | None = None
    notice_days: int = Field(default=0,ge=0,le=730)
    amount: int | None = Money
    currency: str = Currency
    period: Literal[tuple(PERIODS)] | None = None
    usage_based: bool = False
    payment: str = Field(default="",max_length=60,pattern=r"^[^\x00-\x1f]*$")
    payment_ends: date | None = None
    lines: list[contracts.Line] = Field(default_factory=list,max_length=40)
    support: contracts.Support | None = None
    # "ai": the model calls of this application are paid by it.
    counts: Literal["","ai"] = ""
    pays_for: list[Pays] = Field(default_factory=list,max_length=60)
    document: str = Link
    note: str = Field(default="",max_length=1000,pattern=r"^[^\x00]*$")


class SaveAsset(Asset):
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)
    two_devices: bool = False


class SaveContract(Contract):
    record: UUID | None = None
    revision: int = Field(default=0,ge=0)


class Use(Strict):
    use: int = Field(ge=0)
    item: str | None = Field(default=None,max_length=128)
    since: date


class NewItem(Strict):
    use: int = Field(ge=0)
    name: str = Field(min_length=1,max_length=255)
    category: str = Field(min_length=1,max_length=128)
    purpose: str = Field(min_length=1,max_length=1000)
    place: str = Field(default="",max_length=128)
    since: date


class Replace(Strict):
    revision: int = Field(gt=0)
    use: int = Field(gt=0)
    by: UUID
    by_revision: int = Field(gt=0)
    since: date


class Keep(Strict):
    revision: int = Field(gt=0)


def refuse(status, text):
    raise HTTPException(status,text)


# What records did not have when they were saved.
LATER = dict(asset=lambda body:dict(updates="",updates_until=None,updates_from="",updates_checked=None) | body,contract=contracts.grown)


def records(db, tenant):
    """The newest state of each. An asset also has `called`, the agreed name of its model, which is never saved with it."""
    rows = {str(r["record"]):dict(LATER[r["kind"]](r["body"]),record=str(r["record"]),type=r["kind"],revision=r["revision"],actor=r["actor"],confirmed=r["recorded_at"])
            for r in db.execute("""SELECT DISTINCT ON (record) record,kind,revision,body,actor,recorded_at FROM owned_revision
                WHERE tenant=%s ORDER BY record,revision DESC""",(tenant,))}
    choices = catalogue.chosen(db,tenant) if rows else {}
    for r in rows.values():
        if r["type"] == "asset":
            r["called"] = catalogue.called(choices,r["maker"],r["model"])
    return rows


def kept(row):
    """What an asset keeps when only a part of it changes, also the day somebody looked at its updates."""
    return {k:row[k] for k in (*Asset.model_fields,"updates_checked")}


def updated(db, tenant, actor, record, row, news):
    """A confirmed answer about its updates. The caller holds the lock."""
    db.execute("INSERT INTO owned_revision(tenant,record,kind,revision,body,actor) VALUES (%s,%s,'asset',%s,%s,%s)",
               (tenant,record,row["revision"]+1,Jsonb(kept(row)|news),actor))


def uses(db, tenant):
    """Per asset every change of its use, the latest last."""
    result = {}
    for r in db.execute("SELECT id,asset,item,since,actor,recorded_at FROM asset_use WHERE tenant=%s ORDER BY id",(tenant,)):
        result.setdefault(str(r["asset"]),[]).append(r)
    return result


def day(text):
    return date.fromisoformat(text) if text else None


def today_of(db):
    return db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]


def later(start, months):
    """The same day some months later, or the last day of a shorter month."""
    n = start.year*12+start.month-1+months
    year, month = divmod(n,12)
    return date(year,month+1,min(start.day,calendar.monthrange(year,month+1)[1]))


def monthly(c):
    """It renews by itself every month. It can be cancelled any month, so no day of it needs a decision."""
    return c["renewal"] == "automatic" and c.get("renew_months") == 1


def renews(c, today):
    """The next renewal. A monthly one moves by itself, counted from its own day so that the 31st stays the 31st."""
    on = first = day(c["renews_on"])
    if on and on < today and monthly(c):
        n = (today.year-first.year)*12+today.month-first.month
        on = next(d for d in (later(first,n),later(first,n+1)) if d >= today)
    return on


def goes_on(c):
    """What a person presses when it stays for another period, or nothing where there is no renewal to move."""
    if c["type"] != "contract" or c["state"] != "active" or not c["renews_on"] or not c.get("renew_months") or monthly(c):
        return ""
    return {"automatic":"Keep it for another ","by hand":"It is renewed for another ","prepaid":"It is paid for another "}.get(c["renewal"],"It goes on for another ")+PERIODS[c["renew_months"]]


def cancel_by(c):
    """The last day to cancel. Only an automatic renewal needs a cancellation, and a monthly one has no last day."""
    if c["renewal"] != "automatic" or not c["renews_on"] or monthly(c):
        return None
    return day(c["renews_on"])-timedelta(days=c["notice_days"])


def lines_of(lines):
    return ", ".join(f"{l['quantity']} × {l['name']}"+(f" ({l['sku']})" if l.get("sku") else "") for l in lines)


def cost(c):
    """Per year and per month, each rounded on its own. A single payment has neither."""
    if c["amount"] is None or not c["period"]:
        return None
    return dict(year=round(c["amount"]*12/c["period"]),month=round(c["amount"]/c["period"]),currency=c["currency"])


def services(state, ref, cache):
    """Services that rely on an item, and the item itself if it is one."""
    if ref not in state["item"]:
        return []
    if ref not in cache:
        rows = [(ref,state["item"][ref])] if not retired(state,ref) else []
        rows += [(a["item"],state["item"][a["item"]]) for a in impact(state,ref)["affected"]]
        cache[ref] = [dict(id=k,name=i["name"]) for k,i in rows if "Service" in parents(state["class"],i["category"])]
    return cache[ref]


def relies(state, everything, used, c, cache):
    """Services behind a contract, and whether it still pays for anything."""
    found, alive = {}, False
    for p in c["pays_for"]:
        if p["kind"] == "asset":
            asset = everything.get(p["ref"])
            alive |= bool(asset) and asset["state"] not in GONE
            ref = used[p["ref"]][-1]["item"] if used.get(p["ref"]) else None
        else:
            ref = p["ref"]
            alive |= ref in state["item"] and not retired(state,ref)
        for s in services(state,ref,cache) if ref else []:
            found[s["id"]] = s
    return sorted(found.values(),key=lambda s:s["name"].casefold()), bool(c["pays_for"]) and not alive


def dates(r, today):
    """Every date that ends something, with what to do about it."""
    if r["type"] == "asset":
        if r["state"] in GONE:
            return []
        rows = [("warranty_until","Warranty ends"),("replace_on","Planned replacement"),
                ("updates_until","Security updates end" if r["updates"] == "security" else "Updates end")]
        return [dict(what=text,on=day(r[k])) for k,text in rows if r[k]]
    if r["state"] == "ended":
        return []
    rows = [("Last day to cancel",cancel_by(r)),("Contract ends",day(r["end"])),("Payment method ends",day(r["payment_ends"])),
            ({"automatic":"Renews by itself","by hand":"Must be renewed","prepaid":"Paid until"}.get(r["renewal"]),renews(r,today))]
    return [dict(what=text,on=on) for text,on in rows if text and on]


# A renewal that goes on answers these dates. The others need something that only the record can hold.
MOVES = ("Last day to cancel","Must be renewed","Paid until")


def todo(r, what):
    """The way out of a date, in one or two sentences."""
    who = r.get("provider") or "the provider"
    if what in MOVES and goes_on(r):
        return {"Last day to cancel":f"Keep it, or cancel it with {who} by then. If you cancelled it, open it, press Edit, choose “Ends, or has no date” and enter its last day.",
                "Must be renewed":f"Renew it with {who}, then say so here.","Paid until":f"Pay {who} again, then say so here."}[what]
    return {"Paid until":f"Pay {who} again, then open it and enter the new day.",
            "Contract ends":"Open it and press Edit. Enter a later day if it goes on, or set it to ended.",
            "Payment method ends":"Open it and press Edit. Enter how it is paid from then on."}.get(what,"Open it, press Edit, and enter what is right now.")


def answer(r, today):
    """The button on the page of a contract. Only while a date is near, so that a second press does not move it once more."""
    return goes_on(r) if any(d["what"] in MOVES and d["on"] <= today+timedelta(days=SOON) for d in dates(r,today)) else ""


def due(db, tenant, today):
    """Decisions about contracts and devices that are due within a month."""
    from used import Usage
    state, everything, used, cache = snapshot(db,tenant), records(db,tenant), uses(db,tenant), {}
    usage = Usage(db,tenant,state,directory(db,tenant),today)
    for key,r in everything.items():
        near = [d for d in dates(r,today) if d["on"] <= today+timedelta(days=SOON) and d["what"] != "Renews by itself"]
        if r["type"] == "asset":
            ref = used[key][-1]["item"] if used.get(key) else None
            known = services(state,ref,cache) if ref else []
            if not near and r["state"] not in GONE and r["updates"] in ("full","security") and r["updates_checked"] and today-day(r["updates_checked"]) >= UNCONFIRMED:
                near = [dict(what="Updates not checked for a year. Does it still get them",on=day(r["updates_checked"])+UNCONFIRMED)]
        else:
            known = relies(state,everything,used,r,cache)[0]
            if r["state"] == "active":
                near += usage.urgent(key,r)
            if not near and r["state"] == "active" and today-clock.day_of(r["confirmed"]) >= UNCONFIRMED:
                near = [dict(what="Not confirmed for a year. Are dates and price still right",on=clock.day_of(r["confirmed"])+UNCONFIRMED)]
        if near:
            first = min(near,key=lambda d:d["on"])
            yield dict(record=key,type=r["type"],revision=r["revision"],name=r["name"],party=r["party"],services=known,todo=todo(r,first["what"]),goes_on=goes_on(r) if first["what"] in MOVES else "",**first)


def waiting(db, tenant, state):
    """One task for each contract or device that needs a decision. It names who is responsible, also if nobody is in it any more."""
    entries, today = directory(db,tenant), db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    for o in due(db,tenant,today):
        why = entries[o["party"]]["name"]+" is responsible for it" if members(entries,o["party"]) else "Nobody is recorded as responsible"
        yield dict(key="owned:"+o["record"],version=o["revision"],title=o["name"],ask=o["what"]+" · "+o["on"].isoformat()+". "+o["todo"],
                   since=o["on"] if o["on"] <= today else today,party=o["party"],why=why,weight=len(o["services"]),overdue=o["on"] < today,
                   page="Assets" if o["type"] == "asset" else "Contracts",full=True,more=dict(record=o["record"],goes_on=o["goes_on"],revision=o["revision"]))


def prices(db, tenant, state, everything, used, entries, me, boss):
    """Whether this person sees the price of a record. It is the one right that owning something gives, and it is decided only here."""
    if boss or not me:
        return lambda r:boss
    finder = Finder(state,entries,{},recorded(db,tenant,"owner"))
    mine = lambda parties:any(me in members(entries,p) for p in parties)
    def of(kind, ref):
        if kind == "asset":
            r = everything.get(ref)
            return bool(r) and (mine([r["party"]] if r["party"] else []) or bool(used.get(ref)) and bool(used[ref][-1]["item"]) and of("item",used[ref][-1]["item"]))
        return ref in state["item"] and mine(finder.owners_of(ref))
    return lambda r:of("asset",r["record"]) if r["type"] == "asset" else mine([r["party"]] if r["party"] else []) or any(of(p["kind"],p["ref"]) for p in r["pays_for"])


def for_item(db, tenant, state, key, boss, me=None):
    """Devices behind an item, now and earlier, and the contracts that pay for it or for its device."""
    everything, used, devices, ended = records(db,tenant), uses(db,tenant), [], []
    for asset,steps in used.items():
        for n,s in enumerate(steps):
            if s["item"] == key:
                until = steps[n+1]["since"] if n+1 < len(steps) else None
                a = everything[asset]
                (ended if until else devices).append(dict(record=asset,name=a["name"],kind=a["kind"],since=s["since"],until=until,updates=a["updates"]))
    mine, entries, today = [dict(kind="item",ref=key),*(dict(kind="asset",ref=d["record"]) for d in devices)], directory(db,tenant), today_of(db)
    may = prices(db,tenant,state,everything,used,entries,me,boss)
    covers = [dict(record=k,name=c["name"],provider=c["provider"],party=c["party"],cost=cost(c) if may(c) else None,usage_based=c["usage_based"] if may(c) else None,helps=bool(c["support"]),
                   shared=len(c["pays_for"]) > 1,support=contracts.shown(c,entries,me,boss),over=c["end"] if c["end"] and day(c["end"]) < today else None)
              for k,c in everything.items() if c["type"] == "contract" and c["state"] == "active" and any(p in mine for p in c["pays_for"])]
    return dict(devices=devices,earlier=sorted(ended,key=lambda d:d["until"],reverse=True),contracts=covers)


def behind(everything, used):
    """What each item is made of, for its box on the map: maker and model of the device, or its name, and what kind of device it is. Everybody sees these."""
    result = {}
    for key,steps in used.items():
        a = everything.get(key,{})
        if steps[-1]["item"] and a.get("type") == "asset" and a["state"] not in GONE:
            name = " ".join(x for x in (agreed("maker",a["maker"]) or a["maker"],a["called"]) if x) if a["called"] else a["name"]
            result.setdefault(steps[-1]["item"],[]).append(dict(record=key,name=name,kind=a["kind"]))
    return {k:sorted(v,key=lambda d:(d["name"].casefold(),d["record"])) for k,v in result.items()}


def paid(everything, used, today, boss):
    """The contracts that pay for each CI, for its box on the map: name, provider, next date and whether somebody has to act. Never a price or a number."""
    result = {}
    for key,c in everything.items():
        if c["type"] != "contract" or c["state"] != "active":
            continue
        # A renewal that comes by itself needs nobody, and a day to cancel that has passed stops nothing.
        rows = [d for d in dates(c,today) if (boss or d["what"] != "Payment method ends") and (d["on"] >= today or d["what"] not in ("Renews by itself","Last day to cancel"))]
        urgent = [d for d in rows if d["what"] != "Renews by itself" and d["on"] <= today+timedelta(days=SOON)]
        first = min(urgent or rows,key=lambda d:d["on"],default=None)
        due = "" if not urgent else "passed" if first["on"] < today else "soon"
        told = dict(record=key,name=c["name"],provider=c["provider"],due=due,**(dict(first,days=(first["on"]-today).days) if first else dict(what="",on=None,days=None)))
        for ref in {p["ref"] if p["kind"] == "item" else used[p["ref"]][-1]["item"] if used.get(p["ref"]) else None for p in c["pays_for"]}-{None}:
            result.setdefault(ref,[]).append(told)
    return {k:sorted(v,key=lambda c:(not c["due"],c["on"] or date.max,c["name"].casefold(),c["record"])) for k,v in result.items()}


def boxes(db, user, state, facts):
    """Which device stands behind each CI, and which contracts pay for it."""
    everything, used = records(db,user.tenant), uses(db,user.tenant)
    devices, contracts = behind(everything,used), paid(everything,used,today_of(db),manager(user))
    return dict(devices=lambda key:devices.get(key,[]),contracts=lambda key:contracts.get(key,[]))


def parties(db, tenant):
    """Who is responsible for something that has a price, once for each of them."""
    return [r["party"] for r in records(db,tenant).values() if r["party"]]


def helps(db, tenant, state, key):
    """The contracts whose provider helps when it fails."""
    return [dict(name=c["provider"] or c["name"],why="helps through the contract "+c["name"]) for c in for_item(db,tenant,state,key,False)["contracts"] if c["helps"] and not c["over"]]


def called(db, tenant):
    """Under which names people know their devices: what they call them, the model, and the model with its maker. Each with the name of the record."""
    return [((r["name"],r["model"],r["maker"]+" "+r["model"] if r["model"] else ""),r["name"]) for r in records(db,tenant).values() if r["type"] == "asset" and r["state"] not in GONE]


# Things one can touch. A machine that runs on another one, a network or a program is not one of them.
TOUCH = {"Network device":"Network device","Storage system":"Storage","Host":"Computer","Connected device":"Sensor or controller"}


# The class to start with when a device gets its CI. A person can choose another one.
CLASS_OF = {"Computer":"Host","Storage":"Storage system","Part":"Hardware component","Network device":"Network device","Phone or tablet":"Connected device",
            "Screen or sound":"Connected device","Sensor or controller":"Connected device","Household device":"Connected device"}


# How the details of an asset are written, for the page that explains it. Without a text the model has the rule.
WRITTEN = {"maker":("Maker",""),"model":("Model","Kept as it was typed. Beside it stands the agreed name, if there is one."),"serial":("Serial number","Kept as it is printed on the device. The same number twice is refused, unless you say that they are two devices."),
           "supplier":("Bought from",""),"bought_on":("Bought on","A date."),"amount":("Price","Exact to the cent, always with its currency, such as EUR."),"warranty_until":("Warranty until","A date, and where it comes from: receipt, maker or an estimate."),
           "updates":("Updates","All updates, security updates only, or no more. An assistant can look it up, and it names the page of the maker."),"updates_until":("Updates until","A date."),"replace_on":("Planned replacement","A date.")}
HARDWARE = ("maker","model","processor","card_maker","serial")


def clues(state, facts, item):
    """What the inventory and the tools know about the device behind a CI. Hints for a person, nothing is filled in by itself."""
    rows = [(k,f["value"],f["feed"]) for k in HARDWARE for f in state["item"][item].get("resolved",{}).get(k,{}).get("facts",[])]
    rows += [(f["attribute"],agreed(f["attribute"],f["value"]),f["source"]) for f in facts.get(item,[]) if f["attribute"] in HARDWARE]
    found = {}
    for name,value,source in rows:
        if value:
            found.setdefault((name,value),dict(attribute=name,label=LIST[name]["label"],value=value,source=source))
    return sorted(found.values(),key=lambda c:HARDWARE.index(c["attribute"]))


def without_device(state, everything, used, facts=None):
    """Items that must have a device behind them, and no asset says which one. With what the sources already know about it."""
    has = {steps[-1]["item"] for key,steps in used.items() if steps and everything.get(key,{}).get("type") == "asset"}
    result = []
    for key,item in state["item"].items():
        kind = next((TOUCH[c] for c in parents(state["class"],item["category"]) if c in TOUCH),None)
        if not kind or key in has or item.get("life",{}).get("state","active") in ("planned","retired","archived"):
            continue
        rows = [item["fields"]]+[(state["source"][ref].get("raw") or state["source"][ref]["fields"]) for ref,l in state["link"].items() if l.get("target") == key and ref in state["source"]]
        said = lambda field:next((" ".join(str(r[field]).split())[:200] for r in rows if r.get(field)),"")
        told = {c["attribute"]:c["value"] for c in reversed(clues(state,facts or {},key))}
        result.append(dict(item=key,name=item["name"][:120],kind=kind,maker=(agreed("maker",said("maker")) or told.get("maker",""))[:200],model=(said("model") or told.get("model",""))[:200],place=item["place"] or ""))
    return sorted(result,key=lambda r:(r["kind"],r["name"].casefold(),r["item"]))


class Chosen(Strict):
    items: list[str] = Field(min_length=1,max_length=500)


def lock(db, tenant):
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('owned'))",(tenant,))


def current(db, user, key, kind, revision):
    row = records(db,user.tenant).get(str(key))
    if not row or row["type"] != kind:
        refuse(404,"Unknown record")
    if row["revision"] != revision:
        refuse(409,"Someone changed this meanwhile. Reload before saving.")
    return row


def write(db, user, key, kind, revision, body):
    db.execute("INSERT INTO owned_revision(tenant,record,kind,revision,body,actor) VALUES (%s,%s,%s,%s,%s,%s)",
               (user.tenant,key,kind,revision,Jsonb(body),user.subject))
    return dict(record=key,revision=revision)


def check(db, user, state, everything, new, before):
    """Rules for both kinds. A person or place that was there before may stay, also when it is closed today."""
    entries = directory(db,user.tenant)
    if new.party and str(new.party) != (before or {}).get("party") and not entries.get(str(new.party),{}).get("active"):
        refuse(422,"Choose an active person or group.")
    if (new.amount is None) != (not new.currency):
        refuse(422,"An amount needs a currency, such as EUR.")


def new_use(db, user, asset, item, since, steps):
    today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
    if since > today or steps and since < steps[-1]["since"]:
        refuse(422,"Choose a day that is not in the future and not before its last change.")
    db.execute("INSERT INTO asset_use(tenant,asset,item,since,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,asset,item,since,user.subject))


def save(db, user, a):
    """One asset under all rules, in a step of its own or as a part of a bigger one."""
    lock(db,user.tenant)
    state, everything = snapshot(db,user.tenant), records(db,user.tenant)
    a.maker = agreed("maker",a.maker) or a.maker
    before = current(db,user,a.record,"asset",a.revision) if a.record else None
    if not a.record and a.revision:
        refuse(409,"Reload before saving.")
    check(db,user,state,everything,a,before)
    if a.place and a.place not in state["place"]:
        refuse(422,"Choose a place from the list.")
    if a.warranty_until and not a.warranty_from:
        refuse(422,"Say where the warranty date comes from: receipt, maker or estimate.")
    if a.updates_until and not (a.updates and a.updates_from):
        refuse(422,"Say which updates it gets, and add the page this date comes from.")
    at, seen = str(a.part_of) if a.part_of else None, {str(a.record)}
    while at:
        if at in seen or everything.get(at,{}).get("type") != "asset":
            refuse(422,"Choose another device that this one is a part of.")
        seen.add(at)
        at = everything[at]["part_of"]
    if a.serial and not a.two_devices and (not before or before["serial"].casefold() != a.serial.casefold()):
        same = next((r for k,r in everything.items() if r["type"] == "asset" and k != str(a.record) and r["serial"].casefold() == a.serial.casefold()),None)
        if same:
            refuse(409,f"“{same['name']}” has this serial number already. Is it the same device?")
    steps = uses(db,user.tenant).get(str(a.record),[])
    if a.state in GONE and steps and steps[-1]["item"]:
        refuse(422,"End its use first, or replace it.")
    body = a.model_dump(mode="json",exclude={"record","revision","two_devices"})
    same = before and all(before[k] == body[k] for k in ("updates","updates_until","updates_from"))
    # The day somebody looked. Other changes to the record do not count as looking.
    body["updates_checked"] = (before["updates_checked"] if same else str(db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"])) if a.updates else None
    return write(db,user,a.record or uuid4(),"asset",a.revision+1,body)


def save_contract(db, user, c):
    """One contract under all rules, in a step of its own or as a part of a bigger one."""
    lock(db,user.tenant)
    state, everything = snapshot(db,user.tenant), records(db,user.tenant)
    before = current(db,user,c.record,"contract",c.revision) if c.record else None
    if not c.record and c.revision:
        refuse(409,"Reload before saving.")
    check(db,user,state,everything,c,before)
    if c.start and c.end and c.end < c.start:
        refuse(422,"The end must follow the start.")
    if c.renewal in ("automatic","by hand") and not (c.renews_on and c.renew_months):
        refuse(422,"Enter when it renews next and for how long.")
    kept = (before or {}).get("pays_for",[])
    for p in c.pays_for:
        there = p.ref in state["item"] if p.kind == "item" else everything.get(p.ref,{}).get("type") == "asset"
        if not there and p.model_dump() not in kept:
            refuse(422,"Choose what it pays for from the list.")
    body = c.model_dump(mode="json",exclude={"record","revision"})
    return write(db,user,c.record or uuid4(),"contract",c.revision+1,body | dict(support=contracts.settled(directory(db,user.tenant),body,before)))


# What belongs together is taken together, so that no amount stands without its currency.
TOGETHER = (("maker","model"),("serial",),("bought_on",),("supplier",),("amount","currency"),("warranty_until","warranty_from"),("replace_on",),
            ("updates","updates_until","updates_from","updates_checked"),("place",),("party",),("part_of",),("receipt",))


def written_twice(db, tenant, goes, stays):
    """The devices behind two CIs that are one thing: both records, and whether they can be one too. Empty if not both have one."""
    everything, used = records(db,tenant), uses(db,tenant)
    mine = [[everything[k] for k,steps in used.items() if steps[-1]["item"] == item and everything.get(k,{}).get("kind","Part") != "Part"] for item in (goes,stays)]
    if not all(mine):
        return {}
    a, b = mine[0][0], mine[1][0]
    model = lambda r:(r["called"] or r["model"]).casefold()
    other = a["serial"] and b["serial"] and a["serial"].casefold() != b["serial"].casefold() or model(a) and model(b) and model(a) != model(b)
    return dict(goes=a,stays=b,one=len(mine[0]) == len(mine[1]) == 1 and not other)


def merge(db, user, goes, stays):
    """Two records of one device. The one that stays gets what only the other one knows. The other one is closed and says why."""
    lock(db,user.tenant)
    pair = written_twice(db,user.tenant,goes,stays)
    if not pair:
        return
    old, new = pair["goes"], pair["stays"]
    if not pair["one"]:
        refuse(409,"These are two devices. End the use of one of them first.")
    news = {k:old[k] for group in TOGETHER if not any(new[k] for k in group) for k in group if old[k] and old[k] != new["record"]}
    if old["note"] and not new["note"]:
        news["note"] = old["note"]
    new_use(db,user,old["record"],None,today_of(db),uses(db,user.tenant)[old["record"]])
    write(db,user,old["record"],"asset",old["revision"]+1,kept(old)|dict(state="retired",part_of=None,note=(old["note"]+f"\nWritten down twice. It is the same device as “{new['name']}”.").strip()[-1000:]))
    if news:
        write(db,user,new["record"],"asset",new["revision"]+1,kept(new)|news)
    for key,r in records(db,user.tenant).items():
        if r["type"] == "asset" and r["part_of"] == old["record"] and key != new["record"]:
            write(db,user,key,"asset",r["revision"]+1,kept(r)|dict(part_of=new["record"]))
        elif r["type"] == "asset" and key == new["record"] and r["part_of"] == old["record"]:
            write(db,user,key,"asset",r["revision"]+1,kept(r)|dict(part_of=None))
    paying(db,user,("asset",old["record"]),new["record"])


def paying(db, user, was, new):
    """Contracts that paid for the one pay for the other from now on."""
    for r in db.execute("""SELECT * FROM (SELECT DISTINCT ON (record) * FROM owned_revision WHERE tenant=%s AND kind='contract' ORDER BY record,revision DESC) c
            WHERE body->'pays_for' @> jsonb_build_array(jsonb_build_object('kind',%s::text,'ref',%s::text))""",(user.tenant,*was)).fetchall():
        paid = [dict(p,ref=new) if (p["kind"],p["ref"]) == was else p for p in r["body"]["pays_for"]]
        write(db,user,r["record"],"contract",r["revision"]+1,r["body"]|dict(pays_for=[p for n,p in enumerate(paid) if p not in paid[:n]]))


def move(db, user, state, old, new):
    """The CI is recorded under another one now: its device and the contracts that pay for it go there."""
    lock(db,user.tenant)
    own, used, today = for_item(db,user.tenant,state,old,False), uses(db,user.tenant), today_of(db)
    for d in own["devices"]:
        new_use(db,user,d["record"],new,today,used[str(d["record"])])
    paying(db,user,("item",old),new)


def in_place(everything, used, item):
    """The device that stands behind this CI now. Parts, such as a memory module, do not count."""
    return next((everything[k] for k,steps in used.items() if steps and steps[-1]["item"] == item and everything.get(k,{}).get("kind","Part") != "Part"),None)


def register_owned(app, identity, connect):
    from core.people import person_of
    from subscribed import Shown
    from used import Usage

    def me_of(db, user):
        entry = person_of(db,user)
        return entry and str(entry["id"])

    def administrator(user=Depends(identity)):
        if not manager(user):
            refuse(403,"Administrator required")
        return user

    def body_of(row, model):
        return {k:row[k] for k in model.model_fields}

    @app.get("/owned.js")
    def script(user=Depends(identity)):
        return FileResponse("owned.js",media_type="text/javascript")

    @app.get("/fields.js")
    def fields_script(user=Depends(identity)):
        return FileResponse("fields.js",media_type="text/javascript")

    @app.get("/owned")
    def show(user=Depends(identity)):
        boss = manager(user)
        with connect() as db:
            state, everything, used, cache = snapshot(db,user.tenant), records(db,user.tenant), uses(db,user.tenant), {}
            entries, facts = directory(db,user.tenant), dots.stored(db,user.tenant)
            resolve(state)
            today, me = today_of(db), me_of(db,user)
            usage = Usage(db,user.tenant,state,entries,today)
            models = catalogue.questions(db,user.tenant,[r for r in everything.values() if r["type"] == "asset" and r["state"] not in GONE]) if boss else []
            more = {r["maker"] for r in catalogue.listed(db,user.tenant).values()} if boss else set()
            compared = {k:usage.of(k,r) for k,r in everything.items() if r["type"] == "contract"} if boss else {}
            told = Shown(db,user.tenant,today,everything) if boss else None
            accounts = {k:told.of(k,r) for k,r in everything.items() if r["type"] == "contract"} if boss and told.known else {}
            may = prices(db,user.tenant,state,everything,used,entries,me,boss)
        rows = {"asset":[],"contract":[]}
        for key,r in everything.items():
            paid = may(r)
            shown = {k:v for k,v in r.items() if boss or k not in PRIVATE[r["type"]] and k != "actor" or paid and k in PRICE[r["type"]]}
            shown["responsible"] = entries[r["party"]]["name"] if r["party"] in entries else None
            if r["type"] == "asset":
                steps = used.get(key,[])
                now = steps[-1]["item"] if steps else None
                shown["maker"] = agreed("maker",r["maker"]) or r["maker"]
                # The page of the maker, for a person. The number is copied there by hand and never part of the address.
                shown["look_up"] = MAKERS["makers"].get(shown["maker"],{}).get("look_up") if boss and r["serial"] else None
                shown["clues"] = [c for c in clues(state,facts,now) if not shown.get(c["attribute"]) and (boss or c["attribute"] != "serial")] if now in state["item"] and not (r["maker"] and r["model"]) else []
                shown.update(use=steps[-1]["id"] if steps else 0,item=now,services=services(state,now,cache) if now else [],where=[at] if (at := (state["item"][now]["place"] if now in state["item"] else "") or r["place"]) in state["place"] else [],
                             uses=[dict(item=s["item"],name=state["item"][s["item"]]["name"] if s["item"] else None,since=s["since"]) for s in steps],
                             place_name=state["place"].get(r["place"],{}).get("name"),dates=dates(r,today))
            else:
                known, idle = relies(state,everything,used,r,cache)
                shown.update(services=known,idle=idle,cancel_by=cancel_by(r),goes_on=answer(r,today) if boss else "",dates=[d for d in dates(r,today) if boss or d["what"] != "Payment method ends"],
                             pays=[dict(p,name=(everything.get(p["ref"]) or {}).get("name") if p["kind"] == "asset" else state["item"].get(p["ref"],{}).get("name")) for p in r["pays_for"]])
                shown.pop("payment_ends",None) if not boss else None
                help_ = contracts.shown(r,entries,me,boss)
                shown.update(helps=help_,**({k:r[k] for k in contracts.NUMBERS} if help_ and help_["may"] else {}))
                if boss:
                    shown.update(usage=compared[key],accounts=accounts.get(key))
                if paid:
                    shown.update(cost=cost(r))
            rows[r["type"]].append(shown)
        for kind in rows:
            rows[kind].sort(key=lambda r:(r["name"].casefold(),r["record"]))
        return dict(manager=boss,today=today,assets=rows["asset"],contracts=rows["contract"],contract_kinds=contracts.KINDS,line_fields=contracts.described(contracts.Line),support_fields=contracts.described(contracts.Support),
                    kinds=KINDS,class_of=CLASS_OF,states=STATES,periods=PERIODS,
                    models=models,
                    makers=sorted({*MAKERS["makers"],*more,*(a["maker"] for a in rows["asset"] if a["maker"])},key=str.casefold),
                    people={k:e["name"] for k,e in entries.items() if e["active"]})

    @app.get("/owned/item/{ref}")
    def of_item(ref:str,user=Depends(identity)):
        with connect() as db:
            state = snapshot(db,user.tenant)
            if ref not in state["item"]:
                refuse(404,"Unknown CI")
            return for_item(db,user.tenant,state,ref,manager(user),me_of(db,user))

    @app.post("/owned/assets")
    def save_asset(a:SaveAsset,user=Depends(administrator)):
        with connect() as db:
            return save(db,user,a)

    @app.post("/owned/assets/{record}/checked")
    def checked(record:UUID,k:Keep,user=Depends(administrator)):
        with connect() as db:
            lock(db,user.tenant)
            row = current(db,user,record,"asset",k.revision)
            if not row["updates"]:
                refuse(422,"First say which updates this device gets.")
            today = str(db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"])
            return write(db,user,record,"asset",row["revision"]+1,kept(row)|dict(updates_checked=today))

    @app.get("/owned/suggested")
    def suggested(user=Depends(administrator)):
        with connect() as db:
            return dict(assets=without_device(snapshot(db,user.tenant),records(db,user.tenant),uses(db,user.tenant),dots.stored(db,user.tenant)))

    @app.post("/owned/suggested")
    def accept(c:Chosen,user=Depends(administrator)):
        """One asset for each chosen item, in use from today. Price, serial number and warranty can follow or stay empty."""
        with connect() as db:
            lock(db,user.tenant)
            open_ = {r["item"]:r for r in without_device(snapshot(db,user.tenant),records(db,user.tenant),uses(db,user.tenant),dots.stored(db,user.tenant))}
            if len(set(c.items)) != len(c.items) or not set(c.items) <= set(open_):
                refuse(409,"This list changed. Look at it again.")
            today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            for key in c.items:
                body = Asset(**{k:v for k,v in open_[key].items() if k != "item"},state="in use").model_dump(mode="json") | dict(updates_checked=None)
                new_use(db,user,write(db,user,uuid4(),"asset",1,body)["record"],key,today,[])
            return dict(added=len(c.items))

    @app.post("/owned/assets/{record}/use")
    def use(record:UUID,u:Use,user=Depends(administrator)):
        with connect() as db:
            lock(db,user.tenant)
            row, state = records(db,user.tenant).get(str(record)), snapshot(db,user.tenant)
            steps = uses(db,user.tenant).get(str(record),[])
            if not row or row["type"] != "asset":
                refuse(404,"Unknown record")
            if (steps[-1]["id"] if steps else 0) != u.use:
                refuse(409,"Someone changed this meanwhile. Reload before saving.")
            now = steps[-1]["item"] if steps else None
            if u.item == now:
                refuse(422,"Nothing would change.")
            if u.item and (u.item not in state["item"] or retired(state,u.item)):
                refuse(422,"Choose a CI that is not retired.")
            if u.item and row["state"] in GONE:
                refuse(422,"This device is retired.")
            new_use(db,user,record,u.item,u.since,steps)
            return write(db,user,record,"asset",row["revision"]+1,kept(row)|dict(state="in use" if u.item else "in stock"))

    @app.post("/owned/assets/{record}/item")
    def item_for(record:UUID,n:NewItem,user=Depends(administrator)):
        """Creates the CI that this device stands behind and connects both, or does nothing at all."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            lock(db,user.tenant)
            row, state = records(db,user.tenant).get(str(record)), snapshot(db,user.tenant)
            steps = uses(db,user.tenant).get(str(record),[])
            if not row or row["type"] != "asset":
                refuse(404,"Unknown record")
            if (steps[-1]["id"] if steps else 0) != n.use:
                refuse(409,"Someone changed this meanwhile. Reload before saving.")
            if steps and steps[-1]["item"]:
                refuse(422,"This device stands behind a CI already.")
            if row["state"] in GONE:
                refuse(422,"This device is retired.")
            name = " ".join(n.name.split())
            if any(i["name"].casefold() == name.casefold() and not retired(state,k) for k,i in state["item"].items()):
                refuse(409,f"There is a CI “{name}” already. Choose it under “Use it for a CI”, or take another name.")
            made = change(db,user,state,Change(revision=state["revision"],kind="item",name=name,category=n.category,place=n.place,reason=n.purpose.strip()),None)["ref"]
            new_use(db,user,record,made,n.since,steps)
            return dict(write(db,user,record,"asset",row["revision"]+1,kept(row)|dict(state="in use")),item=made)

    @app.post("/owned/assets/{record}/replace")
    def replace(record:UUID,r:Replace,user=Depends(administrator)):
        """The old device is retired, the new one takes over. The item is not touched."""
        with connect() as db:
            lock(db,user.tenant)
            old, new = current(db,user,record,"asset",r.revision), current(db,user,r.by,"asset",r.by_revision)
            used = uses(db,user.tenant)
            steps, others = used.get(str(record),[]), used.get(str(r.by),[])
            if not steps or steps[-1]["id"] != r.use or not steps[-1]["item"]:
                refuse(409,"This device is not in use any more. Reload.")
            if new["state"] in GONE or others and others[-1]["item"] or r.by == record:
                refuse(422,"Choose a device that is not in use.")
            if retired(snapshot(db,user.tenant),steps[-1]["item"]):
                refuse(422,"The CI is retired. End the use instead.")
            new_use(db,user,record,None,r.since,steps)
            new_use(db,user,r.by,steps[-1]["item"],r.since,others)
            write(db,user,record,"asset",old["revision"]+1,kept(old)|dict(state="retired"))
            return write(db,user,r.by,"asset",new["revision"]+1,kept(new)|dict(state="in use"))

    @app.post("/owned/contracts")
    def contract_saved(c:SaveContract,user=Depends(administrator)):
        with connect() as db:
            return save_contract(db,user,c)

    @app.post("/owned/contracts/{record}/keep")
    def keep(record:UUID,k:Keep,user=Depends(administrator)):
        """It stays for another period: the next renewal moves. Nothing is renewed or paid from here."""
        with connect() as db:
            lock(db,user.tenant)
            row = current(db,user,record,"contract",k.revision)
            if row["state"] == "ended" or not row["renews_on"] or not row["renew_months"]:
                refuse(422,"This contract has no renewal to move.")
            return write(db,user,record,"contract",row["revision"]+1,
                         body_of(row,Contract)|dict(renews_on=later(day(row["renews_on"]),row["renew_months"]).isoformat()))
