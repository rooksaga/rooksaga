"""The words of configuration and service management, each with a plain explanation.

One list for the pages, the glossary, guests and assistants. test_words.py keeps it complete."""
import json
import re
from pathlib import Path

from fastapi import Depends

import extensions

WORDS = json.loads((Path(__file__).parent/"words.json").read_text())


def explain(text):
    """Terms that go by this word, also by another name for it. All names without a word."""
    said = " ".join(text.casefold().split())
    one = said.removesuffix("s")
    if not said:
        return dict(terms=sorted(t["name"] for t in WORDS["terms"].values()))
    exact = [t for t in WORDS["terms"].values() if {said,one} & {w.casefold() for w in (t["name"],*t["also"])}]
    found = exact or [t for t in WORDS["terms"].values() if any(one in w.casefold() for w in (t["name"],*t["also"]))]
    return dict(found=[dict(name=t["name"],meaning=t["says"],example=t["example"],also=t["also"],related=[WORDS["terms"][k]["name"] for k in t["see"]]) for t in found])


def link(label, a, b, names=""):
    """What a connection means between two CIs, and what happens if one of them fails. Nothing for a kind of somebody's own."""
    said = WORDS["links"].get(label)
    if not said:
        return []
    # All at once, so that a name with braces in it stays what it is.
    told = dict(a=a,b=b,names=names)
    return [re.sub(r"\{(a|b|names)\}",lambda m:told[m[1]],text) for text in (said["named"] if names and "named" in said else said["says"],said["fails"])]


def register_words(app, identity):
    @app.get("/words")
    def words(user=Depends(identity)):
        from providers import LABELS
        return WORDS | {"tools":LABELS,"pages":extensions.pages() | WORDS["pages"]}
