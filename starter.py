"""Proposes typical services from what is already known. No model is asked, and nothing is created without a person.

Few questions: everything comes in one list, ticked where a known product speaks for it. A decision holds until there
is something new, and then the page says what is new."""
import json
from pathlib import Path
import re

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.appstate import current
from core.rights import manager
from model.validate import CATALOG

_model = json.loads((Path(__file__).with_name("model") / "services.json").read_text(encoding="utf-8"))
SET, CAPABILITIES, SPELLED = _model["services"], _model["capabilities"], _model["spelled"]
CLASSES = {key:CATALOG["classes"][row["class"]]["label"] for key,row in SET.items()}
MANY = 3
# Where a name of software can show up.
TELLING = ("hostname","guest_name","automation_roles","automation_groups","domains","node_name")


# A role such as photos_link or metrics_agent sets up something for the product, not the product.
HELPERS = frozenset("agent link client exporter proxy backup sidecar gpu config plugin addon hook sync export import".split())


def helper(text):
    words = {w for w in re.split(r"[^a-z0-9]+",str(text).casefold()) if w}
    return len(words) > 1 and bool(words & HELPERS)


def tokens(text):
    """Words of a name. A number at the end, as in photos01, is no part of the word."""
    words = re.split(r"[^a-z0-9]+",str(text).casefold())
    return {w for w in words if w} | {re.sub(r"[0-9]+$","",w) for w in words if re.sub(r"[0-9]+$","",w)} | {"".join(words)}


def telling(row):
    """The words by which a service of this kind is known. "And" or "service" stands in many names and says nothing."""
    return (tokens(row["name"]) | set(row["words"]) | set(row["signs"]))-{"and","or","of","the","service","services","application","applications"}


def evidence(db, tenant, state):
    """Everything that carries a telling name: items, their records, parts of applications, and what waits in Evidence."""
    from components import latest as parts, named as with_state
    from core.findings import waiting
    from core.inventory import parents, retired
    from core.providers import APPS, connections
    from core import dots
    rows, facts = [], dots.stored(db,tenant)
    for key,item in state["item"].items():
        if retired(state,key) or "Service" in parents(state["class"],item["category"]):
            continue
        texts = [row["fields"][f] for ref,link in state["link"].items() if link["target"] == key
                 for row in [state["source"][ref]] for f in TELLING if row["fields"].get(f)]
        texts += [item["fields"][f] for f in TELLING if item["fields"].get(f)]
        # What the tools report and nobody accepted yet, such as the software that automation puts on a machine.
        texts += [f["value"] for f in facts.get(key,[]) if f["attribute"] in TELLING and not (f["attribute"] == "automation_roles" and helper(f["value"]))]
        named = tokens(item["name"])
        rows.append(dict(id=key,name=item["name"],what=item["category"],kinds=set(parents(state["class"],item["category"])),named=named,words=named.union(*(tokens(t) for t in texts))))
    for row in parts(db,tenant):
        if row["item"] in state["item"] and not retired(state,row["item"]):
            rows.append(dict(id=row["item"],name=state["item"][row["item"]]["name"],what="part of it",named=set(),words=set().union(set(),*(tokens(n) for n in with_state(row["entries"],"")))))
    for provider in APPS:
        if current(db,tenant,provider)["enabled"]:
            for connection in connections(provider):
                for f in waiting(db,tenant,state,provider,connection):
                    texts = [f["name"]]+[f["fields"][k] for k in TELLING if f["fields"].get(k)]
                    rows.append(dict(id="",name=f["name"],what=f["feed"]+", waiting in Evidence",named=tokens(f["name"]),words=set().union(*(tokens(t) for t in texts))))
    # What is set up on many machines is a helper that runs everywhere, such as a monitoring agent. It is not the service.
    count = {}
    for row in rows:
        for word in row["words"]-row["named"]:
            count[word] = count.get(word,0)+1
    everywhere = {word for word,n in count.items() if n > MANY}
    return [dict(row,words=row["named"] | row["words"]-everywhere) for row in rows]


def decisions(db, tenant):
    return {r["service"]:r for r in db.execute("""SELECT DISTINCT ON (service) * FROM starter_decision
        WHERE tenant=%s ORDER BY service,id DESC""",(tenant,)).fetchall()}


def there(services, decided, key):
    """The service that is here already for an entry of the list: decided earlier, or with a name that says the same."""
    old = decided.get(key)
    if old and old["item"] in services:
        return old["item"]
    row = SET[key]
    own = telling(row)
    same = [k for k,i in services.items() if own & tokens(i["name"])]
    return same[0] if len(same) == 1 else None


def nearby(services, decided, key):
    """Other services that a person may mean instead: what the entry covers, and what covers it."""
    keys = [*SET[key].get("covers",[]),*(k for k,r in SET.items() if key in r.get("covers",[]))]
    return list(dict.fromkeys(i for k in keys if k != key and (i := there(services,decided,k))))


def settle(db, user, state, key, item, outcome):
    """Remembers which service here an entry of the list is. The page of proposed services does not ask again."""
    signs = next((p["signs"] for p in propose(db,user.tenant,state) if p["service"] == key),[])
    db.execute("INSERT INTO starter_decision(tenant,service,outcome,item,signs,actor) VALUES (%s,%s,%s,%s,%s,%s)",
               (user.tenant,key,outcome,item,Jsonb(signs),user.subject))


def propose(db, tenant, state):
    from core.inventory import parents, retired
    known, said = evidence(db,tenant,state), decisions(db,tenant)
    services = {k:i for k,i in state["item"].items() if "Service" in parents(state["class"],i["category"]) and not i.get("service")}
    result = []
    for key,row in SET.items():
        because, signs = [], set()
        for strong,words in ((True,set(row["signs"])),(False,set(row["words"]))):
            # A product that was found needs no guess beside it.
            if not strong and because:
                break
            for e in known:
                # A cable or a switch is named after the room or the thing it serves. That says nothing about a service, except the network itself.
                if not strong and "Network" in e.get("kinds",()) and row.get("made_of") != "Network":
                    continue
                hit = sorted(words & e["words"])
                if hit and not any(b["id"] == e["id"] and b["name"] == e["name"] for b in because):
                    because.append(dict(id=e["id"],name=e["name"],what=e["what"],sign=hit[0],strong=strong))
                    signs.add(hit[0]+" · "+e["name"])
        last = said.get(key)
        # A service that was removed on purpose is decided as well.
        if not because or last and (last["outcome"] != "declined" or signs <= set(last["signs"])):
            continue
        own = telling(row)
        same = [dict(id=k,name=i["name"]) for k,i in services.items() if own & tokens(i["name"])]
        because.sort(key=lambda b:(not b["strong"],b["name"].casefold()))
        result.append(dict(service=key,name=row["name"],kind=CLASSES[key],purpose=row["purpose"],questions=row["questions"],articles=row["articles"],
                           because=because[:6],more=max(0,len(because)-6),sure=any(b["strong"] for b in because),same=same,
                           new=sorted(signs-set(last["signs"])) if last else [],signs=sorted(signs)))
    return sorted(result,key=lambda p:(not p["sure"],p["name"]))


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    service: str
    outcome: str
    name: str = Field(default="", max_length=255)
    item: str = ""


class Choices(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=0)
    choices: list[Choice] = Field(min_length=1, max_length=len(SET))


def register_starter(app, identity, connect):
    from core.inventory import Change, change, snapshot

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/starter.js")
    def script(user=Depends(identity)):
        return FileResponse("starter.js",media_type="text/javascript")

    @app.get("/starter")
    def show(user=Depends(administrator)):
        with connect() as db:
            state = snapshot(db,user.tenant)
            return dict(revision=state["revision"],proposals=propose(db,user.tenant,state))

    @app.post("/starter")
    def decide(c:Choices,user=Depends(administrator)):
        """All decisions of one list together, or none."""
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), 4004)",(user.tenant,))
            state = snapshot(db,user.tenant)
            if state["revision"] != c.revision:
                raise HTTPException(409,"Inventory changed. Reload before deciding.")
            open_now = {p["service"]:p for p in propose(db,user.tenant,state)}
            if len({x.service for x in c.choices}) != len(c.choices) or not all(x.service in open_now for x in c.choices):
                raise HTTPException(409,"This list changed. Reload before deciding.")
            for x in c.choices:
                p, target = open_now[x.service], ""

                def save(**values):
                    return change(db,user,state,Change(revision=state["revision"],**values),None)["ref"]
                if x.outcome == "added":
                    target = save(kind="item",name=x.name.strip() or p["name"],category=p["kind"],reason=p["purpose"])
                    state["item"][target] = dict(name=x.name,category=p["kind"],fields={})
                elif x.outcome == "exists":
                    if x.item not in {s["id"] for s in p["same"]}:
                        raise HTTPException(422,"Choose one of the services shown.")
                    target = x.item
                elif x.outcome != "declined":
                    raise HTTPException(422,"Add it, say which one it is, or decline.")
                if target:
                    linked = {r["target"] for r in state["relation"].values() if r["active"] and r["subject"] == target}
                    # Only machines that a known product speaks for. A general word is no proof of a dependency.
                    for needed in {b["id"] for b in p["because"] if b["strong"] and b["id"]}-linked-{target}:
                        save(kind="relation",subject=target,target=needed,name="depends on",
                             reason="Runs "+next(b["sign"] for b in p["because"] if b["id"] == needed)+", as its name or setup says")
                db.execute("""INSERT INTO starter_decision(tenant,service,outcome,item,signs,actor) VALUES (%s,%s,%s,%s,%s,%s)""",
                           (user.tenant,x.service,x.outcome,target,Jsonb(p["signs"]),user.subject))
        return dict(added=sum(x.outcome == "added" for x in c.choices),connected=sum(x.outcome == "exists" for x in c.choices),
                    declined=sum(x.outcome == "declined" for x in c.choices))
