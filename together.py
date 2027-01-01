"""Several records that belong together, suggested in a talk and decided once: an asset, its CI, a contract that pays for it,
what the CI is related to, and an article about it. Each part is saved by the function that its page uses, all in one step: everything is saved, or nothing."""
import re
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import applications
from core import attributes
import contracts
import owned
from core import proposals
from core.inventory import RELATION_LABELS, Change, change, relation_key, retired, snapshot

KIND = "together"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class NewCI(Strict):
    name: str = Field(min_length=1,max_length=255,description="What your person calls it, such as attic-nas. Ask if you do not know. Not the product: maker, model, serial number and purchase belong to the asset")
    class_id: str = Field(description="From list_choices")
    purpose: str = Field(min_length=1,max_length=1000,description="What it is there for, in one sentence")
    place_id: str = Field(default="",description="From list_choices")
    facts: dict[str,str|int|bool] = Field(default_factory=dict,max_length=80)


class Device(Strict):
    name: str = Field(min_length=1,max_length=120,description="The product, or what is written on the device")
    kind: Literal[owned.KINDS]
    maker: str = Field(default="",max_length=200)
    model: str = Field(default="",max_length=200)
    serial: str = Field(default="",max_length=200)
    quantity: int = Field(default=1,ge=1,le=100000)
    state: Literal["ordered","in stock","in use"] = Field(default="in stock",description="With a CI it is always in use")
    in_use_since: date | None = Field(default=None,description="Only if your person said it. Otherwise today")
    bought_on: date | None = Field(default=None,description="The day of the order or the receipt")
    seller: str = Field(default="",max_length=200)
    price: str = Field(default="",max_length=30,description="Only the number, as it is written: 1396.01 or 1.396,01")
    currency: str = Field(default="",description="Such as EUR")
    warranty_until: date | None = None
    warranty_from: Literal["","receipt","maker","estimate"] = Field(default="",description="Where the warranty date comes from")


class Deal(Strict):
    name: str = Field(min_length=1,max_length=120,description="What your person calls it, such as Web hosting")
    provider: str = Field(min_length=1,max_length=120,description="Who sends the invoice")
    kind: Literal[tuple(contracts.KINDS)] = Field(default="other",description="support: they help when something fails. licence: a right to use software or a service, bought by article number. other: anything else, such as hosting or insurance")
    number: str = Field(default="",max_length=200,description="Number of the contract or agreement")
    customer: str = Field(default="",max_length=200,description="Customer number")
    renewal: Literal["automatic","by hand","none","prepaid"] = Field(description="automatic: it goes on until somebody cancels. by hand: somebody must renew it. none: it ends or is open. prepaid: paid until a day. Ask if you do not know")
    renews_on: date | None = Field(default=None,description="The next day it renews, or the day it is paid until")
    renew_months: Literal[tuple(owned.PERIODS)] | None = Field(default=None,description="For how many months it renews")
    notice_days: int = Field(default=0,ge=0,le=730,description="How many days before that day it must be cancelled")
    start: date | None = None
    end: date | None = None
    price: str = Field(default="",max_length=30,description="Only the number, as it is written: 1396.01 or 1.396,01")
    currency: str = Field(default="",description="Such as EUR")
    price_covers_months: Literal[tuple(owned.PERIODS)] | None = Field(default=None,description="How many months one price pays for: 1 for a monthly price, 12 for a yearly one")
    usage_based: bool = Field(default=False,description="True if the price changes with the use")
    website: str = Field(default="",max_length=500,description="Page of the provider, with https")
    document: str = Field(default="",max_length=500,description="Link to the document, with https, only if your person gave one")
    includes: list[contracts.Line] = Field(default_factory=list,max_length=40,description="What the price covers, with how many: name Mail account, quantity 9")
    support: contracts.Support | None = Field(default=None,description="How support is reached and what is promised. Always for the kind support, and for another kind if help is included")
    also_pays_for: list[str] = Field(default_factory=list,max_length=20,description="IDs of other CIs that it pays for, from search. The CI of this suggestion is included already")


class Link(Strict):
    relationship: str = Field(max_length=80,description="A name from list_choices, such as runs on")
    ci: str = Field(max_length=128,description="ID of the other CI, from search")
    starts_there: bool = Field(default=False,description="True if the other CI comes first, as in: other CI runs on this one")


class Text(Strict):
    title: str = Field(min_length=1,max_length=200)
    markdown: str = Field(min_length=1,max_length=50000)


def refuse(status, text):
    owned.refuse(status,text)


def cents(price):
    """"1396.01", "1.396,01", "1,396.01" or "1 396" to whole cents. A price has at most two decimals, so three digits after
    a point or comma are thousands. owned.js has the same rule."""
    if not price:
        return None
    m = re.fullmatch(r"([0-9]{1,9}|[1-9][0-9]{0,2}(?:([.,'’\s])[0-9]{3})(?:\2[0-9]{3}){0,2})(?:([.,])([0-9]{1,2}))?",price)
    if not m or m[2] and m[2] == m[3]:
        refuse(422,"Give only the number of the price, such as 1396.01 or 1.396,01. The currency has its own field.")
    return int(re.sub(r"[^0-9]","",m[1]))*100+int((m[4] or "").ljust(2,"0"))


def package(item, new, asset, links, article, reason, contract=None):
    """The suggestion as it is kept, with the fields that every suggestion has."""
    if item and new:
        refuse(422,"Name a CI that exists, or describe a new one, not both.")
    if new and (wrong := attributes.strange(new.facts)):
        refuse(422,wrong)
    if not (new or asset or links or article or contract):
        refuse(422,"Nothing to suggest.")
    if (links or article) and not (item or new):
        refuse(422,"Relationships and articles belong to a CI. Name one, or describe a new one.")
    kept = None
    if asset:
        kept = asset.model_dump(mode="json",exclude={"seller","price"}) | dict(supplier=asset.seller,amount=cents(asset.price))
        if (item or new) and asset.quantity != 1:
            refuse(422,"One device stands behind a CI. Suggest the others without a CI.")
    # Named only if there is one, so that a suggestion from before is still recognised as the same.
    more = {}
    if contract:
        ids = list(dict.fromkeys(k for k in contract.also_pays_for if k != item))
        more["contract"] = contract.model_dump(mode="json",exclude={"price","price_covers_months","includes","also_pays_for"}) | dict(lines=[l.model_dump() for l in contract.includes],amount=cents(contract.price),period=contract.price_covers_months,others=ids)
    # What runs on something stands where that stands, so its own location stays empty.
    carried = any(relation_key(l.relationship) == "runs-on" and not l.starts_there for l in links)
    return more | dict(kind=KIND,ref="",action="",reason=reason,item=item,asset=kept,
                new=dict(kind="item",name=new.name,category=new.class_id,place="" if carried else new.place_id,reason=new.purpose,fields=new.facts) if new else None,
                links=[dict(name=l.relationship,ci=l.ci,starts_there=l.starts_there) for l in links],article=article.model_dump() if article else None)


# What a device that is recorded already can still lack. The label, and what belongs to the value.
LACKS = dict(maker=("Maker",()),model=("Model",()),serial=("Serial number",()),bought_on=("Bought",()),supplier=("Seller",()),amount=("Price",("currency",)),warranty_until=("Warranty until",("warranty_from",)))


def recorded(db, tenant, c):
    """The suggestion, and what is known about its device by now. It can have been recorded since, so that only a part of it is news."""
    if not c["asset"] or not c["item"]:
        return c
    row = owned.in_place(owned.records(db,tenant),owned.uses(db,tenant),c["item"])
    if not row:
        return c
    a, alike = c["asset"], lambda k:a[k] and str(row[k] or "").strip().casefold() == str(a[k]).strip().casefold()
    has = lambda x:x not in (None,"")
    lacks = [k for k in LACKS if has(a[k]) and not has(row[k])]
    # Two texts for the same maker or model are no contradiction. Two numbers or days are.
    other = [k for k in ("serial","bought_on","amount","warranty_until") if has(a[k]) and has(row[k]) and any(str(row[f]).casefold() != str(a[f]).casefold() for f in (k,*LACKS[k][1]))]
    return dict(c,device=dict(row=row,same="serial" not in other and any(alike(k) for k in ("name","model","serial")),lacks=lacks,other=other))


def overtaken(db, tenant, c):
    """Everything in it is recorded already, so nobody has to decide anything."""
    d = recorded(db,tenant,c).get("device")
    return bool(d and d["same"] and not d["lacks"] and not d["other"] and not (c["links"] or c["article"] or c.get("contract")))


def priced(c):
    return bool(c.get("asset") or c.get("contract"))


def involved(c):
    return list(dict.fromkeys([*([c["item"]] if c["item"] else []),*(l["ci"] for l in c["links"]),*c.get("contract",{}).get("others",[])]))


def name_of(state, c):
    return c["new"]["name"] if c["new"] else state["item"][c["item"]]["name"] if c["item"] else (c["asset"] or c["contract"])["name"]


def title(state, c):
    n, d = len(c["links"]), c.get("device")
    asset = " and ".join(LACKS[k][0].lower() for k in d["lacks"]) if d and d["same"] and 0 < len(d["lacks"]) < 3 else "details of the asset" if d and d["same"] else "asset"
    parts = [w for w,on in (("CI",c["new"]),(asset,c["asset"]),("contract",c.get("contract")),("1 relationship" if n == 1 else f"{n} relationships",n),("article",c["article"])) if on]
    listed = " and ".join([", ".join(parts[:-1]),parts[-1]] if len(parts) > 1 else parts)
    if not c["item"] and not c["new"]:
        return " · ".join(f"New {w}: {x['name']}" for w,x in (("asset",c["asset"]),("contract",c.get("contract"))) if x)
    return (f"Add to {name_of(state,c)}: " if c["item"] else f"New: {name_of(state,c)}, with ")+listed if c["item"] or len(parts) > 1 else "New CI: "+name_of(state,c)


def rows(state, c, responsible=True):
    """Everything that would be saved, as lines for a person. Prices and serial numbers are among them, so only administrators get these."""
    from core.attributes import readable
    day = lambda text:f"{date.fromisoformat(text):%-d %B %Y}" if text else ""
    label, new, a, me = lambda kind,key:state[kind].get(key,{}).get("name","is gone"), c["new"], c["asset"], name_of(state,c)
    result = [("New CI",f"{new['name']} · {label('class',new['category'])}"),("Purpose",new["reason"]),("Place",new["place"] and label("place",new["place"]))] if new else [("CI",me)] if c["item"] else []
    result += [(attributes.LIST.get(k,{}).get("label",k),readable(v,attributes.LIST.get(k,{}))) for k,v in new["fields"].items()] if new else []
    if a and (d := c.get("device")) and d["same"]:
        price = dict(amount=a["amount"],currency=a["currency"])
        value = lambda k:[f"{a['amount']/100:.2f} {a['currency']}",price] if k == "amount" else [day(a[k])] if k in ("bought_on","warranty_until") else [a[k]]
        result += [("Asset",d["row"]["name"]+" · recorded already"),*((LACKS[k][0],*value(k)) for k in d["lacks"])]
    elif a:
        result += [("New asset",f"{a['name']} · {a['kind']}"+(f" · {a['quantity']} of them" if a["quantity"] > 1 else "")),("Maker",a["maker"]),("Model",a["model"]),("Serial number",a["serial"]),
                   ("Bought"," · ".join(x for x in (day(a["bought_on"]),a["supplier"]) if x)),
                   # The last part is for a page or card, which writes the number as its person does.
                   *([("Price",f"{a['amount']/100:.2f} {a['currency']}",dict(amount=a["amount"],currency=a["currency"]))] if a["amount"] is not None else []),
                   ("Warranty until",a["warranty_until"] and day(a["warranty_until"])+(f" · {a['warranty_from']}" if a["warranty_from"] else "")),
                   ("Asset is","in use for this CI since "+(day(a["in_use_since"]) or "today") if c["item"] or new else a["state"])]
    if k := c.get("contract"):
        months = lambda n:owned.PERIODS.get(n,"")
        result += [("New contract",f"{k['name']} · {k['provider']}"),("Type",contracts.KINDS[k.get("kind","other")]),("Contract number",k.get("number")),("Customer number",k.get("customer")),
                   *([("Contract price",f"{k['amount']/100:.2f} {k['currency']}",dict(amount=k["amount"],currency=k["currency"]))] if k["amount"] is not None else []),
                   ("Paid for each",months(k["period"])),("Includes",owned.lines_of(k.get("lines",[]))),("The price","changes with the use" if k["usage_based"] else ""),
                   ("Runs"," · ".join(x for x in ("since "+day(k["start"]) if k["start"] else "","until "+day(k["end"]) if k["end"] else "") if x)),
                   ("Renewal",{"automatic":"by itself","by hand":"somebody must renew it","none":"none","prepaid":"paid in advance"}[k["renewal"]]+(" · "+day(k["renews_on"]) if k["renews_on"] else "")
                    +(" · for "+(months(k["renew_months"]) if k["renew_months"] in (3,6,24,36) else "1 "+months(k["renew_months"])) if k["renew_months"] else "")),
                   ("Cancel before",f"{k['notice_days']} days ahead" if k["notice_days"] else ""),("Website",k["website"]),("Document",k.get("document")),
                   *(contracts.rows(k["support"],c.get("people",{})) if k.get("support") else []),
                   ("Contract pays for",", ".join([*([me] if c["item"] or new or a else []),*(label("item",x) for x in k["others"])]) or "nothing yet")]
    for l in c["links"]:
        ends = [me,label("item",l["ci"])]
        result.append(("Relationship",f" {RELATION_LABELS.get(relation_key(l['name']),l['name'])} ".join(ends[::-1] if l["starts_there"] else ends)))
    if c["article"]:
        result.append(("Article",c["article"]["title"]+("" if responsible else " · kept as a draft, because nobody is responsible for it yet")))
    return [list(r) for r in result if r[1]]


def warnings(db, tenant, state, c):
    """What could be there already. A person has to look, so this is never decided on a small card."""
    same, found = lambda a,b:a.strip().casefold() == b.strip().casefold(), []
    if c["new"] and any(not retired(state,k) and same(i["name"],c["new"]["name"]) for k,i in state["item"].items()):
        found.append("A CI with this name exists already. Is it the same?")
    d = recorded(db,tenant,c).get("device")
    if d and not d["same"]:
        found.append(f"“{d['row']['name']}” is the device behind this CI already, so this cannot be accepted. Answer No. If the device was replaced, say so on the page of that asset.")
    elif d:
        stays = " and ".join(LACKS[k][0].lower() for k in d["other"])
        if d["lacks"]:
            found.append("The asset is recorded already. Accept adds only what it lacks.")
        if stays:
            found.append(f"The asset has another {stays}, and that stays as it is. Change it on the page of the asset if this one is right.")
    elif a := c["asset"]:
        twin = next((r for r in owned.records(db,tenant).values() if r["type"] == "asset" and r["state"] not in owned.GONE
                     and (same(r["name"],a["name"]) or a["model"] and same(r["model"],a["model"]))),None)
        if twin:
            found.append(f"An asset like this exists already: {twin['name']}. Is it the same?")
    if k := c.get("contract"):
        twin = next((r for r in owned.records(db,tenant).values() if r["type"] == "contract" and r["state"] == "active" and (same(r["name"],k["name"]) or same(r["provider"],k["provider"]))),None)
        if twin:
            found.append(f"There is a contract with {twin['provider']} already: {twin['name']}. Is it the same?")
    return found


def long(c):
    return False


def leads(db, tenant, c):
    """The page of the device and of the contract that a suggestion is about. amend.py asks it too."""
    everything, found = owned.records(db,tenant), []
    for kind,page in (("asset","Assets"),("contract","Contracts")):
        name = (c.get(kind) or {}).get("name")
        same = [k for k,r in everything.items() if r["type"] == kind and (str(k) == str(c.get("record")) or name and r["name"] == name)]
        if same:
            # Two with one name: the list shows both.
            found.append(dict(page=page,id=str(same[0]) if len(same) == 1 else None,name=everything[same[0]]["name"] if len(same) == 1 else page))
    return found


def apply(db, user, c, author, account, note):
    """Saves every part, or raises and nothing is saved. author: the assistant. account: the person whose assistant it is."""
    from core import articles
    from core.proposals import steward_of
    state, first, device = snapshot(db,user.tenant), None, None
    item = c["item"]
    if item and retired(state,item):
        refuse(422,"This CI is retired.")
    if c["new"]:
        item = first = change(db,user,state,Change(revision=state["revision"],**c["new"]),None)["ref"]
    for l in c["links"]:
        state = snapshot(db,user.tenant)
        subject, target = (l["ci"],item) if l["starts_there"] else (item,l["ci"])
        if any(e["active"] and (e["subject"],e["target"],e["name"]) == (subject,target,relation_key(l["name"])) for e in state["relation"].values()):
            refuse(422,"One of these relationships exists already.")
        made = change(db,user,state,Change(revision=state["revision"],kind="relation",name=l["name"],subject=subject,target=target,reason=c["reason"]),None)["ref"]
        first = first or made
    if c["asset"]:
        a = dict(c["asset"]); since = a.pop("in_use_since"); state = snapshot(db,user.tenant)
        if item:
            owned.lock(db,user.tenant)
            d = recorded(db,user.tenant,c).get("device")
            if d and not d["same"]:
                refuse(409,f"“{d['row']['name']}” is the device behind this CI already. Replacing it is done on the page, under Assets.")
            if d and not d["lacks"]:
                refuse(409,f"“{d['row']['name']}” is recorded already, and nothing of this is missing there."+(" To replace a value, change the asset itself." if d["other"] else ""))
            if d:
                # What is recorded stays. Only what it lacks is added.
                a = {k:d["row"][k] for k in owned.Asset.model_fields} | {f:a[f] for k in d["lacks"] for f in (k,*LACKS[k][1])} | dict(record=d["row"]["record"],revision=d["row"]["revision"])
            else:
                a |= dict(state="in use",place=state["item"][item]["place"] or "")
        elif a["state"] == "in use":
            refuse(422,"Say for which CI it is in use, or choose another state.")
        record = device = owned.save(db,user,owned.SaveAsset(**a))["record"]
        if item and not a.get("record"):
            today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            owned.new_use(db,user,record,item,date.fromisoformat(since) if since else today,[])
    if k := dict(c.get("contract") or {}):
        others = k.pop("others"); state = snapshot(db,user.tenant)
        if any(retired(state,x) for x in others):
            refuse(422,"The contract would pay for a CI that is retired.")
        # The CI is what lasts. Without one it pays for the device itself.
        first_of = [dict(kind="item",ref=item)] if item else [dict(kind="asset",ref=str(device))] if device else []
        owned.save_contract(db,user,owned.SaveContract(**k,pays_for=[*first_of,*(dict(kind="item",ref=x) for x in others)]))
    if c["article"]:
        # The same connection, so the text is saved in this step too. First what the assistant wrote, then what the person accepted.
        here, text = lambda:nullcontext(db), dict(c["article"],links=[dict(kind="item",ref=item)])
        draft = articles.record(SimpleNamespace(tenant=user.tenant,subject=author),articles.Article(revision=0,status="draft",note="Agent suggestion · "+c["reason"][:300],**text),here)
        steward = steward_of(db,user.tenant,account)
        if steward:
            articles.record(user,articles.Article(article=draft["article"],revision=1,status="published",steward=steward,note=note[:300],**text),here)
    return item, first


def propose(connect, tenant, person, caller, item, revision, new, asset, links, article, reason, evidence, contract=None, rule=""):
    """What a person told their assistant about one thing, as one suggestion."""
    def suggested(db, state, why):
        c = package(item,new,asset,links,article,why,contract)
        # A program was often found on its machine already. Then the person says yes to both at once, and no task is left.
        if c["new"] and not any(relation_key(l["name"]) == "runs-on" and not l["starts_there"] for l in c["links"]):
            if found := applications.machine_of(db,tenant,state,c["new"]):
                c["links"].append(dict(name="runs on",ci=found[0],starts_there=False))
                c["new"]["fields"] = c["new"]["fields"] | dict(software=found[1])
        if any(k not in state["item"] for k in involved(c)):
            refuse(422,"Use the IDs from search.")
        if item and revision != state["item"][item]["revision"]:
            refuse(409,f"The CI is at revision {state['item'][item]['revision']} now. Read it again before you propose.")
        if support := (c.get("contract") or {}).get("support"):
            from core.articles import directory
            entries = directory(db,tenant)
            support["may_contact"] = contracts.people(entries,support["may_contact"])
            c["people"] = {p:entries[p]["name"] for p in support["may_contact"]}
        return c
    return proposals.propose_pack(connect,tenant,person,caller,reason,evidence,suggested,rule)
