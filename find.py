"""One search for everything a person may see: CIs, articles, people, and the articles that come with Rooksaga. Pages and terms are found in the browser."""
from types import SimpleNamespace

from fastapi import Depends, HTTPException

from agent_read import lineage, published
from core.rights import manager
from core.dots import open_to, readable, stored
from core.inventory import lifecycle, resolve, snapshot
from lessons import shown

EACH = 6


def score(words, text, name, rest):
    """Smaller is better. None if it does not fit."""
    name = name.casefold()
    if name == text:
        return 0
    if name.startswith(text):
        return 1
    if all(any(part.startswith(w) for part in name.split()) for w in words):
        return 2
    if all(w in name for w in words):
        return 3
    return 4 if all(w in name or w in rest.casefold() for w in words) else None


def find(db, tenant, text, boss=False):
    from core.articles import directory
    text = " ".join(text.casefold().split())
    words, found = text.split(), dict(items=[],articles=[],people=[],lessons=[])

    def offer(group, name, rest, row):
        rank = score(words,text,name,rest)
        if rank is not None:
            found[group].append((rank,name.casefold(),row))
    state = snapshot(db,tenant)
    resolve(state)
    facts = open_to(stored(db,tenant),boss)
    for key,item in state["item"].items():
        kind, rests = lineage(state,item["category"]), lifecycle(item)
        offer("items",item["name"]," ".join([item["reason"],*item.get("earlier",()),*kind,*(str(v["value"]) for v in item["resolved"].values() if v.get("value") is not None),*(readable(str(f["value"])) for f in facts.get(key,[]))]),
              dict(id=key,name=item["name"],about=kind[0]+("" if rests == "active" else " · "+rests)))
    for row in published(db,tenant):
        offer("articles",row["title"],row["markdown"],dict(id=str(row["article"]),name=row["title"],about="Article"+(" · needs a check" if row["expired"] or row["overdue"] else "")))
    for lesson in shown(db,SimpleNamespace(tenant=tenant)):
        offer("lessons",lesson["title"]," ".join([lesson["intro"],*(text for part in lesson["sections"] for text in part)]),dict(id=lesson["id"],name=lesson["title"],about=lesson["topic"]))
    for key,entry in directory(db,tenant).items():
        if entry["active"]:
            offer("people",entry["name"],"",dict(id=key,name=entry["name"],about="Group" if entry["kind"] == "group" else "User"))
    return {g:dict(total=len(rows),rows=[r[2] for r in sorted(rows,key=lambda r:r[:2])[:EACH]]) for g,rows in found.items()}


def register_find(app, identity, connect):
    @app.get("/find")
    def everything(text: str = "", user=Depends(identity)):
        if not text.strip() or len(text) > 100:
            raise HTTPException(422,"Type up to 100 characters.")
        with connect() as db:
            return find(db,user.tenant,text,manager(user))
