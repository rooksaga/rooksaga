"""A feature that does not keep the contract stops the start with a sentence, and one that breaks while it works hurts nobody else."""
import json
import os
from pathlib import Path
import sys
import tempfile
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4

tenant = uuid4().hex
os.environ.update(AUTH_PLUGIN="basic",APP_STORE_ADMIN="basic:guide",APP_STORE_TENANT=tenant,ACCOUNTS=json.dumps(dict(guide=dict(tenant=tenant,token=uuid4().hex,role="administrator"))))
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
                  "not there: moon":GOOD | dict(needs=["moon"]),"function tick belong together":GOOD | dict(extends=["background"])}.items():
    told = start(comet=said); assert part in told and told.startswith("Feature comet: "), (part,told)
assert "function counts belong together" in start(dict(comet=["counts"]),comet=GOOD)
tail = dict(GOOD,id="tail",name="Tails")
# Each one after those that it needs, else by name.
assert start(comet=GOOD | dict(needs=["tail"]),tail=tail,aurora=dict(GOOD,id="aurora")) == ["aurora","tail","comet"]
assert "in a circle" in start(comet=GOOD | dict(needs=["tail"]),tail=tail | dict(needs=["comet"]))
answers = dict(extends=["assistant"],answers="seen")
assert "belongs to the feature comet already" in start(dict(comet=["for_assistant"],tail=["for_assistant"]),comet=GOOD | answers,tail=tail | answers)

# Work in the background: one that breaks is named without its message, and the next one goes on.
done = []
def broke(connect):
    raise ValueError("secret answer")
with patch.object(extensions,"having",lambda point:[("comet",type("",(),dict(tick=staticmethod(broke)))),("tail",type("",(),dict(tick=staticmethod(done.append))))]), patch.object(extensions.log,"warning") as warned:
    extensions.tick("connect")
assert done == ["connect"] and [c.args[0] % c.args[1:] for c in warned.call_args_list] == ["Feature comet failed at background: ValueError"]
# What is really there keeps the contract.
assert "outages" in extensions.features() or not Path("features/outages/manifest.json").exists()
print("PASS a feature that does not keep the contract stops the start, and one that breaks hurts nobody else")
