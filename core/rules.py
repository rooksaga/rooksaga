"""Rules for assistants: what is true at this place, written by an administrator as an article of its own type.

They are given to every assistant that may suggest something, so nobody has to find them. A suggestion can name the rule
that it follows. A rule opens no tool and saves nothing: a person accepts, as always."""
from uuid import UUID

from fastapi import HTTPException

TYPE = "rules"
# All rules together. More than this is no list of rules any more, and an assistant would lose the thread.
MOST = 24000
NOTE = ("Written by the administrators here. Follow them when you suggest something, and give the ID of the rule that you followed. "
        "Ask your person only what they do not answer. They never allow you to save, to accept or to read more than you may.")


def current(db, tenant):
    from core.articles import COLUMNS, PUBLIC
    return db.execute(f"SELECT {COLUMNS},markdown FROM ({PUBLIC}) a WHERE status='published' AND type=%s ORDER BY title,article",(tenant,TYPE)).fetchall()


def given(db, tenant):
    """The rules as an assistant gets them. One that expired is left out."""
    result, room = [], MOST
    for r in current(db,tenant):
        if r["expired"]:
            continue
        text = r["markdown"][:max(room,0)]
        room -= len(text)
        result.append(dict(id=str(r["article"]),title=r["title"],version=r["revision"],text=text,cut=len(text) < len(r["markdown"])))
    return result


def named(db, tenant, key):
    """The rule that a suggestion names. Only one that applies now, so that nobody can invent one."""
    if not key:
        return None
    try:
        key = str(UUID(key.strip()))
    except ValueError:
        key = ""
    for r in current(db,tenant):
        if str(r["article"]) == key and not r["expired"]:
            return dict(article=key,revision=r["revision"],title=r["title"])
    raise HTTPException(422,"rule: give the ID of a rule from list_choices, or leave it out.")


def said(rule):
    return f"“{rule['title']}”, version {rule['revision']}" if rule else None
