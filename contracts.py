"""What a contract says beside dates and price: its type, what was bought by article number, and how support is reached.

Each field is written once, here: its label (title), its explanation (description) and its rule. The form of the page, the lines
of a suggestion and the tool of an assistant are made from it, so a new field is one new line."""
import re
from typing import Literal, get_args, get_origin

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from core.responsible import members

KINDS = {"support":"Support","licence":"Licence or subscription","other":"Other"}
# Words for choices that do not explain themselves.
WORDS = {"best effort":"Best effort: they help, without a promise","sla":"SLA: agreed times","phone":"Phone","email":"Email","portal":"Portal","chat":"Chat","forum":"Forum","other":"Other"}
# What stands before a value that is not clear alone.
BEFORE = {"answer":"answer within ","repair":"repair within "}
# A field that has a meaning only with this value of another one.
ONLY = {"times":("promise","sla")}
# Only for those who may contact the provider, and for administrators.
CLOSED = ("channels","ask_for")
NUMBERS = ("customer","number")
TIME = re.compile(r"[1-9][0-9]{0,2} (minute|hour|working hour|day|working day)s?")
PHONE = re.compile(r"\+?[0-9][0-9 ()./-]{2,38}( ?(ext\.?|x) ?[0-9]{1,8})?")
EMAIL = re.compile(r"[^@\s<>\"]+@[^@\s<>\"]+\.[^@\s<>\".]+")
PAGE = re.compile(r"https://[^\s<>\"]+")


def refuse(text):
    raise HTTPException(422,text)


def words(title, about="", most=200, **more):
    return Field(title=title,description=about,max_length=most,pattern=r"^[^\x00-\x1f]*$",**({"default":""}|more))


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)


class Line(Strict):
    name: str = Field(title="What",description="What was bought, such as Mail account",min_length=1,max_length=120,pattern=r"^[^\x00-\x1f]*$")
    quantity: int = Field(default=1,title="How many",ge=1,le=100000)
    sku: str = words("SKU","The article number of the provider",80)


class Channel(Strict):
    how: Literal["phone","email","portal","chat","forum","other"] = Field(title="How")
    address: str = words("Number or address","A phone number, an email address, or a page with https",500,default=...,min_length=1)
    when: str = words("When to use it","For which faults, and when it is open, such as: only for a total outage, day and night")


class Times(Strict):
    priority: str = words("For which faults","The priority or severity as the contract calls it. Empty: for all",120)
    answer: str = words("Time to answer","A number and a unit: 30 minutes, 4 hours, 8 working hours, 1 working day",40)
    repair: str = words("Time to repair","As above. Empty if the contract promises none",40)


class Support(Strict):
    channels: list[Channel] = Field(default_factory=list,title="How to contact",description="The first one to try comes first",max_length=10)
    may_contact: list[str] = Field(default_factory=list,title="Who may contact",description="People or groups, by their name under People",max_length=30)
    ask_for: str = words("What they will ask for","Such as the serial number and a log file. Never a password or PIN, only where it is kept",500)
    promise: Literal["best effort","sla"] = Field(default="best effort",title="What is promised")
    hours: str = words("Support hours","Such as Monday to Friday, 8 to 17, with the time zone if it is not yours")
    times: list[Times] = Field(default_factory=list,title="Agreed times",description="Only for an SLA",max_length=10)


def described(model):
    """The fields of a model for a form, in the order in which they are written."""
    result = []
    for key,f in model.model_fields.items():
        inner = (get_args(f.annotation) or (None,))[0] if get_origin(f.annotation) is list else None
        more = (dict(fields=described(inner)) if isinstance(inner,type) and issubclass(inner,BaseModel) else dict(parties=True) if inner else
                dict(choices={v:WORDS.get(v,v) for v in get_args(f.annotation)}) if get_origin(f.annotation) is Literal else dict(number=True) if f.annotation is int else {})
        most = next((m.max_length for m in f.metadata if hasattr(m,"max_length")),None)
        result.append(dict(key=key,label=f.title or key,hint=f.description or "",needed=f.is_required(),most=most,value=None if f.is_required() else f.get_default(call_default_factory=True),
                           only=ONLY.get(key)) | more)
    return result


def said(field, value, names):
    """One value in words."""
    if value in (None,"",[]):
        return "nothing"
    if "fields" in field:
        return "; ".join(" · ".join(BEFORE.get(f["key"],"")+said(f,row.get(f["key"]),names) for f in field["fields"] if row.get(f["key"]) not in (None,"",[])) for row in value)
    if "parties" in field:
        return ", ".join(names.get(p,"somebody who is gone") for p in value)
    return field["choices"].get(value,value).split(":")[0] if "choices" in field else str(value)


def rows(support, names, leave=(), model=Support):
    """What is filled in, as lines for a person."""
    return [(f["label"],said(f,support[f["key"]],names)) for f in described(model) if f["key"] not in leave and support.get(f["key"]) not in (None,"",[])]


def changed(new, old, names, model=Support):
    """Only the lines that differ, with what is there until now."""
    if not new:
        return [("Support","none any more")]
    return [(f["label"],said(f,new.get(f["key"]),names)+(f" (until now {said(f,old.get(f['key']),names)})" if old else ""))
            for f in described(model) if new.get(f["key"]) != (old or {}).get(f["key"])]


def grown(body):
    """A contract as it was saved, with what did not exist then. The one support contact of before is the first way to contact."""
    body = dict(counts="",kind="other",number="",support=None) | body
    contact = body.pop("contact","")
    if contact and not body["support"]:
        body["support"] = Support(channels=[Channel(how="other",address=contact)]).model_dump(mode="json")
    body["lines"] = [dict(sku="") | line for line in body["lines"]]
    return body


def people(entries, listed, before=()):
    """IDs for people and groups. The page sends IDs, and an assistant knows names only. Who was there before may stay."""
    result = []
    for one in listed:
        found = [one] if one in before or entries.get(one,{}).get("active") else [k for k,e in entries.items() if e["active"] and e["name"].casefold() == one.strip().casefold()]
        if len(found) != 1:
            refuse(f"“{one[:80]}” is "+("the name of several entries under People. Choose on the page who is meant." if found else "not under People. Add them there first, or leave the name out."))
        result += found
    return list(dict.fromkeys(result))


def settled(entries, contract, before):
    """The support part under all rules. contract and before are plain records."""
    support = contract["support"]
    if not support:
        if contract["kind"] == "support":
            refuse("A support contract needs a way to contact: a phone number, an email address or a page.")
        return None
    if not support["channels"]:
        refuse("Support needs a way to contact: a phone number, an email address or a page.")
    for c in support["channels"]:
        rule, sentence = {"phone":(PHONE,"a phone number, such as +1 555 0100"),"email":(EMAIL,"an email address"),"other":(None,"")}.get(c["how"],(PAGE,"the address of a page, with https"))
        if rule and not rule.fullmatch(c["address"]):
            refuse(f"“{c['address'][:80]}” is not {sentence}.")
    if support["promise"] == "sla" and not support["times"]:
        refuse("An SLA has agreed times. Add at least one, or choose best effort.")
    if support["promise"] != "sla" and support["times"]:
        refuse("Agreed times belong to an SLA. Choose SLA, or remove them.")
    for t in support["times"]:
        if not (t["answer"] or t["repair"]):
            refuse("Say the time to answer or the time to repair.")
        for value in (t["answer"],t["repair"]):
            if value and not TIME.fullmatch(value):
                refuse(f"“{value}” is not a time. Write a number and a unit, such as 30 minutes, 4 hours or 1 working day.")
    return support | dict(may_contact=people(entries,support["may_contact"],((before or {}).get("support") or {}).get("may_contact",())))


def shown(contract, entries, me, boss):
    """What this person sees of the support, or None. me: the ID of their entry under People."""
    support = contract["support"]
    if not support:
        return None
    may = boss or bool(me) and any(me in members(entries,p) for p in support["may_contact"])
    names = {p:entries[p]["name"] for p in support["may_contact"] if p in entries}
    result = dict(may=may,rows=rows(support,names,("channels",) if may else CLOSED))
    return result | (dict(channels=support["channels"],**{k:contract[k] for k in NUMBERS}) if may else {})
