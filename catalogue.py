"""One name for each model, however a tool or a person writes it. There are no rules for single makers or devices to maintain.

Spaces, signs and capital letters do not count. For the rest a public list has names that look alike, and a person says once
which one it is. That is kept as data. The text that somebody entered is never changed, only shown beside the agreed name."""
from datetime import timedelta
import logging
import os
import re

import httpx
from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.attributes import maker as agreed_maker
from core.appstate import current, having
from core.rights import manager

log = logging.getLogger("rooksaga.catalogue")
# The app that brings the public list.
APP, SOURCE = next(iter(having("models.read").items()))
FRESH, AGAIN, OFFERED = timedelta(days=30), timedelta(hours=6), 6
_held = {}


def fold(text):
    """The same for "AC-Pro" and "ac pro". A plus is part of a name: the U6+ is another device than the U6."""
    return re.sub(r"[\W_]+","",str(text).replace("+","plus")).casefold()


def words(text):
    return [w for w in re.findall(r"[^\W_]+",str(text).casefold().replace("+","plus "))]


def made(text):
    """One maker, however it is written."""
    return fold(agreed_maker(text) or text)


def chosen(db, tenant):
    """What people said about a model: by maker and text the name in the list, or "" for none of them."""
    return {(r["maker"],r["said"]):r["name"] for r in db.execute(
        "SELECT DISTINCT ON (maker,said) maker,said,name FROM model_choice WHERE tenant=%s ORDER BY maker,said,id DESC",(tenant,)).fetchall() if r["name"] is not None}


def called(choices, maker, model):
    return choices.get((made(maker),fold(model))) or model


def listed(db, tenant):
    """The list by maker, or nothing if the app is off. Kept in memory until there is a newer one."""
    if not current(db,tenant,APP)["enabled"]:
        return {}
    new = db.execute("SELECT id FROM device_list WHERE tenant=%s AND body IS NOT NULL ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
    if not new:
        return {}
    if _held.get(tenant,(0,))[0] != new["id"]:
        found = {}
        for maker,model in db.execute("SELECT body FROM device_list WHERE id=%s",(new["id"],)).fetchone()["body"]:
            row = found.setdefault(made(maker),dict(maker=agreed_maker(maker) or maker,models=[]))
            row["models"].append((model,fold(model),frozenset(words(model))))
        _held[tenant] = (new["id"],found)
    return _held[tenant][1]


def alike(index, maker, model):
    """None if the list has this model. Otherwise the names that could be meant, the closest first, or nothing."""
    row = index.get(made(maker))
    if not row:
        return []
    own = set(words(row["maker"]))|set(words(maker))
    said = frozenset(w for w in words(model) if w not in own)
    exact, found = {fold(model),"".join(w for w in words(model) if w not in own)}, []
    for name,short,parts in row["models"]:
        if short in exact:
            return None
        both = said & parts
        # Two words in common, or one with a number in it. "Pro" alone says nothing.
        if both and len(both) >= .6*min(len(said),len(parts)) and (len(both) > 1 or any(c.isdigit() for w in both for c in w)):
            found.append((-len(both)/len(said | parts),name))
    return [name for _,name in sorted(found)[:OFFERED-1]]


def search(rows, maker, model):
    """What fits to the letters typed so far. A word may be unfinished, and the maker may stand in the field of the model."""
    who, typed, whole = made(maker), words(model), fold(model)
    if len(whole) < 2:
        return []
    found = []
    for source,row in rows:
        if who and not (made(row["maker"]).startswith(who) or fold(row["maker"]).startswith(fold(maker))):
            continue
        own = words(row["maker"])
        for name,short,parts in row["models"]:
            if whole in short or all(any(p.startswith(w) for p in (*parts,*own)) for w in typed):
                found.append((short != whole,source != "yours",not short.startswith(whole),len(short),row["maker"].casefold(),name,dict(maker=row["maker"],model=name,source=source)))
    result = {}
    for *_,hit in sorted(found,key=lambda f:f[:-1]):
        result.setdefault((made(hit["maker"]),fold(hit["model"])),hit)
        if len(result) == OFFERED:
            break
    return list(result.values())


def usual(texts):
    """The spelling most of them use. The order of the records must not decide it."""
    return min(set(texts),key=lambda t:(-texts.count(t),t))


def questions(db, tenant, assets):
    """Models that look like one of the list but are written in another way. One question for all devices of a model."""
    index = listed(db,tenant)
    if not index:
        return []
    choices, groups = chosen(db,tenant), {}
    for r in assets:
        key = (made(r["maker"]),fold(r["model"]))
        if all(key) and key not in choices:
            groups.setdefault(key,[]).append(r)
    rows = []
    for g in groups.values():
        maker, model = usual([r["maker"] for r in g]), usual([r["model"] for r in g])
        rows.append(dict(maker=maker,model=model,devices=sorted(r["name"] for r in g),options=alike(index,maker,model)))
    return sorted((r for r in rows if r["options"]),key=lambda r:(r["maker"].casefold(),r["model"].casefold()))


def refresh(connect, tenant):
    """Once a month. A failure is noted, and the list before it stays in use."""
    with connect() as db:
        if not current(db,tenant,APP)["enabled"]:
            return False
        last = db.execute("SELECT problem,now()-recorded_at AS age FROM device_list WHERE tenant=%s ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
        if last and last["age"] < (AGAIN if last["problem"] else FRESH):
            return False
    body, problem = None, ""
    try:
        body = [list(r) for r in SOURCE.names()]
    except (httpx.HTTPError,ValueError,KeyError,TypeError,AttributeError) as exc:
        log.warning("Device catalogue not read: %s",type(exc).__name__)
        problem = "The catalogue could not be read."
    with connect() as db:
        before = db.execute("SELECT body FROM device_list WHERE tenant=%s AND body IS NOT NULL ORDER BY id DESC LIMIT 1",(tenant,)).fetchone()
        new = body is not None and not (before and before["body"] == body)
        db.execute("INSERT INTO device_list(tenant,body,problem) VALUES (%s,%s,%s)",(tenant,Jsonb(body) if new else None,problem))
    return True


def tick(connect):
    tenant = os.getenv("APP_STORE_TENANT")
    return refresh(connect,tenant) if tenant else False


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    maker: str = Field(min_length=1,max_length=200)
    model: str = Field(min_length=1,max_length=200)
    # Empty: none of the list. Nothing: ask again.
    name: str | None = Field(max_length=120)


def register_catalogue(app, identity, connect):
    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    @app.get("/catalogue.js")
    def script(user=Depends(identity)):
        return FileResponse("catalogue.js",media_type="text/javascript")

    @app.get("/owned/models")
    def models(maker:str="",model:str="",user=Depends(administrator)):
        """Suggestions while somebody types: models that are here already, then the ones of the list."""
        import owned
        if len(maker) > 200 or len(model) > 200:
            raise HTTPException(422,"This is too long.")
        with connect() as db:
            mine = {}
            for r in owned.records(db,user.tenant).values():
                if r["type"] == "asset" and r["maker"] and r["model"]:
                    name = agreed_maker(r["maker"]) or r["maker"]
                    mine.setdefault(made(name),dict(maker=name,models=[]))["models"].append((r["called"],fold(r["called"]),frozenset(words(r["called"]))))
            index = listed(db,user.tenant)
        return dict(on=bool(index),rows=search([*(("yours",r) for r in mine.values()),*(("list",r) for r in index.values())],maker,model))

    @app.post("/owned/models")
    def choose(c:Choice,user=Depends(administrator)):
        """One answer for every device with this text, now and later."""
        with connect() as db:
            key = (made(c.maker),fold(c.model))
            if not all(key):
                raise HTTPException(422,"Maker and model are needed.")
            if c.name and c.name not in {m[0] for m in listed(db,user.tenant).get(key[0],dict(models=[]))["models"]}:
                raise HTTPException(422,"Choose a name of the list.")
            if (chosen(db,user.tenant).get(key)) == c.name:
                raise HTTPException(409,"This is saved already.")
            db.execute("INSERT INTO model_choice(tenant,maker,said,name,actor) VALUES (%s,%s,%s,%s,%s)",(user.tenant,*key,c.name,user.subject))
        return dict(saved=True)
