"""A feature that does not keep the contract stops the start with a sentence, and one that breaks while it works hurts nobody else."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4

tenant, login = uuid4().hex, uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(dict(guide=dict(tenant=tenant,token=login,role="administrator"))))
import extensions

GOOD = dict(id="comet",name="Comets",description="When a comet can be seen.",api_version=1)


def start(programs=None, **manifests):
    """The sentence with which an invented set of features stops the start, or the order in which they are loaded."""
    with tempfile.TemporaryDirectory() as folder:
        for key,said in manifests.items():
            home = Path(folder)/"features"/key
            home.mkdir(parents=True)
            (home/"__init__.py").write_text("")
            if said is not None:
                (home/"manifest.json").write_text(said if isinstance(said,str) else json.dumps(said))
        made = {"features."+k:ModuleType(k) for k in manifests}
        for key,names in (programs or {}).items():
            for name in names:
                setattr(made["features."+key],name,lambda *a:None)
        for cached in (extensions.manifests,extensions.features):
            cached.cache_clear()
        try:
            with patch.object(extensions,"HERE",Path(folder)), patch.dict(sys.modules,made):
                return list(extensions.features())
        except RuntimeError as exc:
            return str(exc)
        finally:
            for cached in (extensions.manifests,extensions.features):
                cached.cache_clear()


assert start() == [] and start(comet=GOOD) == ["comet"]
for part,said in {"missing or is no JSON":None,"is no JSON":"{","unknown fields: colour":GOOD | dict(colour="red"),"lacks: name":{k:v for k,v in GOOD.items() if k != "name"},
                  "not the name of the folder":GOOD | dict(id="tail"),"api_version must be 1":GOOD | dict(api_version=2),"unknown points: tide":GOOD | dict(extends=["tide"]),
                  "needs the word under":GOOD | dict(extends=["assistant"]),"must be GET or POST":GOOD | dict(editors=["DELETE /comets"]),"page.js is missing":GOOD | dict(script="/comets.js"),
                  "needs a title and what it says":GOOD | dict(pages={"Comets":{"title":"Comets"}}),"not there: moon":GOOD | dict(needs=["moon"]),"function tick belong together":GOOD | dict(extends=["background"])}.items():
    told = start(comet=said); assert part in told and told.startswith("Feature comet: "), (part,told)
assert "function counts belong together" in start(dict(comet=["counts"]),comet=GOOD)
tail = dict(GOOD,id="tail",name="Tails")
# Each one after those that it needs, else by name.
assert start(comet=GOOD | dict(needs=["tail"]),tail=tail,aurora=dict(GOOD,id="aurora")) == ["aurora","tail","comet"]
assert "in a circle" in start(comet=GOOD | dict(needs=["tail"]),tail=tail | dict(needs=["comet"]))
answers = dict(extends=["assistant"],answers="seen")
assert "belongs to the feature comet already" in start(dict(comet=["for_assistant"],tail=["for_assistant"]),comet=GOOD | answers,tail=tail | answers)

page = dict(pages={"Sky":dict(title="Sky",says="What can be seen tonight.")})
assert "the page “Sky” belongs to the feature comet already" in start(comet=GOOD | page,tail=tail | page)

# Work in the background: one that breaks is named without its message, and the next one goes on.
done = []
def broke(connect):
    raise ValueError("secret answer")
with patch.object(extensions,"having",lambda point:[("comet",type("",(),dict(tick=staticmethod(broke)))),("tail",type("",(),dict(tick=staticmethod(done.append))))]), patch.object(extensions.log,"warning") as warned:
    extensions.tick("connect")
assert done == ["connect"] and [c.args[0] % c.args[1:] for c in warned.call_args_list] == ["Feature comet failed at background: ValueError"]
# A task of a feature begins with its name. Another one is left out and named, without what it says.
from datetime import date
from fastapi.testclient import TestClient
from api import app
import tasks
given = [dict(key=key,version=1,title=title,ask="Look up.",since=date(2026,12,23),item=None) for key,title in (("comet:one","Comet seen"),("tail:one","Secret tail"))]
comet = type("",(),dict(waiting=staticmethod(lambda db,tenant,state:given)))
with patch.object(extensions,"having",lambda point:[("comet",comet)] if point == "tasks" else []), patch.object(tasks.log,"warning") as warned:
    r = TestClient(app).get("/tasks",auth=("guide",login))
assert r.status_code == 200, r.text[:300]
assert [(t["key"],t["kind"],t["title"]) for t in r.json()["tasks"] if t["kind"] == "comet"] == [("comet:one","comet","Comet seen")]
assert [c.args[0] % c.args[1:] for c in warned.call_args_list] == ["A task of the feature comet is left out: its key does not begin with that name."]
# One that breaks in the middle of its work on the database is left out of the answer about a CI. The next one still finds the database usable.
from clock import connect
def spoiled(db, *_):
    db.execute("SELECT secret FROM no_such_table")
def fine(db, *_):
    return db.execute("SELECT 7 AS n").fetchone()["n"]
two = [("comet",type("",(),dict(for_assistant=staticmethod(spoiled),counts=staticmethod(spoiled)))),("tail",type("",(),dict(for_assistant=staticmethod(fine),counts=staticmethod(fine))))]
with patch.object(extensions,"having",lambda point:two), patch.object(extensions.log,"warning") as warned, connect() as db:
    assert extensions.ask("assistant",db,tenant,{},"x") == {"tail":7} == extensions.ask("map",db,tenant)
assert [c.args[0] % c.args[1:] for c in warned.call_args_list] == [f"Feature comet failed at {point}: UndefinedTable" for point in ("assistant","map")]
# What is really there keeps the contract.
for key in ("alerts","outages"):
    assert key in extensions.features() or not Path("features",key,"manifest.json").exists()
print("PASS a feature that does not keep the contract stops the start, and one that breaks hurts nobody else")
