"""Several records that belong together, suggested in a talk and decided once: an asset, its CI, what the CI is related to,
and an article about it. Each part is saved by the function that its page uses, all in one step: everything is saved, or nothing."""
import re
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import attributes
import owned
from inventory import RELATION_LABELS, Change, change, relation_key, retired, snapshot

KIND = "together"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class NewCI(Strict):
    name: str = Field(min_length=1,max_length=255,description="What your person calls it, such as nas03. Ask if you do not know. Not the product: maker, model, serial number and purchase belong to the asset")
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


def package(item, new, asset, links, article, reason):
    """The suggestion as it is kept, with the fields that every suggestion has."""
    if item and new:
        refuse(422,"Name a CI that exists, or describe a new one, not both.")
    if not (new or asset or links or article):
        refuse(422,"Nothing to suggest.")
    if (links or article) and not (item or new):
        refuse(422,"Relationships and articles belong to a CI. Name one, or describe a new one.")
    kept = None
    if asset:
        kept = asset.model_dump(mode="json",exclude={"seller","price"}) | dict(supplier=asset.seller,amount=cents(asset.price))
        if (item or new) and asset.quantity != 1:
            refuse(422,"One device stands behind a CI. Suggest the others without a CI.")
    return dict(kind=KIND,ref="",action="",reason=reason,item=item,asset=kept,
                new=dict(kind="item",name=new.name,category=new.class_id,place=new.place_id,reason=new.purpose,fields=new.facts) if new else None,
                links=[dict(name=l.relationship,ci=l.ci,starts_there=l.starts_there) for l in links],article=article.model_dump() if article else None)


def involved(c):
    return list(dict.fromkeys([*([c["item"]] if c["item"] else []),*(l["ci"] for l in c["links"])]))


def name_of(state, c):
    return c["new"]["name"] if c["new"] else state["item"][c["item"]]["name"] if c["item"] else c["asset"]["name"]


def title(state, c):
    n = len(c["links"])
    parts = [w for w,on in (("CI",c["new"]),("asset",c["asset"]),("1 relationship" if n == 1 else f"{n} relationships",n),("article",c["article"])) if on]
    listed = " and ".join([", ".join(parts[:-1]),parts[-1]] if len(parts) > 1 else parts)
    if not c["item"] and not c["new"]:
        return "New asset: "+c["asset"]["name"]
    return (f"Add to {name_of(state,c)}: " if c["item"] else f"New: {name_of(state,c)}, with ")+listed if c["item"] or len(parts) > 1 else "New CI: "+name_of(state,c)


def rows(state, c, responsible=True):
    """Everything that would be saved, as lines for a person. Prices and serial numbers are among them, so only administrators get these."""
    from proposals import readable
    day = lambda text:f"{date.fromisoformat(text):%-d %B %Y}" if text else ""
    label, new, a, me = lambda kind,key:state[kind].get(key,{}).get("name","is gone"), c["new"], c["asset"], name_of(state,c)
    result = [("New CI",f"{new['name']} · {label('class',new['category'])}"),("Purpose",new["reason"]),("Place",new["place"] and label("place",new["place"]))] if new else [("CI",me)] if c["item"] else []
    result += [(attributes.LIST.get(k,{}).get("label",k),readable(v,attributes.LIST.get(k,{}))) for k,v in new["fields"].items()] if new else []
    if a:
        result += [("New asset",f"{a['name']} · {a['kind']}"+(f" · {a['quantity']} of them" if a["quantity"] > 1 else "")),("Maker",a["maker"]),("Model",a["model"]),("Serial number",a["serial"]),
                   ("Bought"," · ".join(x for x in (day(a["bought_on"]),a["supplier"]) if x)),
                   # The last part is for a page or card, which writes the number as its person does.
                   *([("Price",f"{a['amount']/100:.2f} {a['currency']}",dict(amount=a["amount"],currency=a["currency"]))] if a["amount"] is not None else []),
                   ("Warranty until",a["warranty_until"] and day(a["warranty_until"])+(f" · {a['warranty_from']}" if a["warranty_from"] else "")),
                   ("Asset is","in use for this CI since "+(day(a["in_use_since"]) or "today") if c["item"] or new else a["state"])]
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
    if a := c["asset"]:
        twin = next((r for r in owned.records(db,tenant).values() if r["type"] == "asset" and r["state"] not in owned.GONE
                     and (same(r["name"],a["name"]) or a["model"] and same(r["model"],a["model"]))),None)
        if twin:
            found.append(f"An asset like this exists already: {twin['name']}. Is it the same?")
    return found


def long(c):
    return False


def apply(db, user, c, author, account, note):
    """Saves every part, or raises and nothing is saved. author: the assistant. account: the person whose assistant it is."""
    import articles
    from proposals import steward_of
    state, first = snapshot(db,user.tenant), None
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
            there = owned.in_place(owned.records(db,user.tenant),owned.uses(db,user.tenant),item)
            if there:
                refuse(409,f"“{there['name']}” is the device behind this CI already. Replacing it is done on the page, under Assets.")
            a |= dict(state="in use",place=state["item"][item]["place"] or "")
        elif a["state"] == "in use":
            refuse(422,"Say for which CI it is in use, or choose another state.")
        record = owned.save(db,user,owned.SaveAsset(**a))["record"]
        if item:
            today = db.execute("SELECT CURRENT_DATE AS day").fetchone()["day"]
            owned.new_use(db,user,record,item,date.fromisoformat(since) if since else today,[])
    if c["article"]:
        # The same connection, so the text is saved in this step too. First what the assistant wrote, then what the person accepted.
        here, text = lambda:nullcontext(db), dict(c["article"],links=[dict(kind="item",ref=item)])
        draft = articles.record(SimpleNamespace(tenant=user.tenant,subject=author),articles.Article(revision=0,status="draft",note="Agent suggestion · "+c["reason"][:300],**text),here)
        steward = steward_of(db,user.tenant,account)
        if steward:
            articles.record(user,articles.Article(article=draft["article"],revision=1,status="published",steward=steward,note=note[:300],**text),here)
    return item, first
