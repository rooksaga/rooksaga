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
from core import extensions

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
                  "needs the word under":GOOD | dict(extends=["assistant"]),"must be GET or POST":GOOD | dict(editors=["DELETE /comets"]),"the file page.js belong together":GOOD | dict(script="/comets.js"),"the file page.css belong together":GOOD | dict(styles="/comets.css"),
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
given = dict(extends=["tools"],tools={"see_comet":dict(title="See it",says="Whether it can be seen.")})
assert "the tool “see_comet” belongs to the feature comet already" in start(dict(comet=["tools"],tail=["tools"]),comet=GOOD | given,tail=tail | given)
for half in (dict(given,extends=[]),dict(given,tools={}),dict(given,tools={"see_comet":dict(title="See it")})):
    assert "needs a title and what it says" in start(dict(comet=["tools"]),comet=GOOD | half)
assert "the task “same:sky” belongs to the feature comet already" in start(comet=GOOD | dict(old_tasks=["same:sky"]),tail=tail | dict(old_tasks=["same:sky"]))

# Work in the background: the schedule asks each feature by its name, like everything else that goes on by itself.
import api  # It brings the jobs to the schedule.
from core import schedule
mine = extensions.background()
assert [n for n,_ in mine] == [extensions.manifests()[k]["name"] for k,_ in extensions.having("background")] and len(mine) > 1 and all(w in schedule.WORK for w in mine)
# What failed stays due, so the calls in between never look as if it worked.
for key,module in extensions.having("background"):
    module._last.clear()
    with patch.object(module,"look",side_effect=ValueError("secret answer")) as look:
        assert [schedule.attempt(key,module.tick,"connect") for _ in range(2)] == ["error"]*2 and look.call_count == 2, key
    with patch.object(module,"look") as look:
        assert [schedule.attempt(key,module.tick,"connect") for _ in range(2)] == [None]*2 and look.call_count == 1, key
    module._last.clear()
# Every part that the page names arrives with the right type, for who is signed in. The styles stand before what is drawn, and the form of an app after the common one.
import re
from datetime import date
from fastapi.testclient import TestClient
from api import app
whole = TestClient(app).get("/",auth=("guide",login)).text
styles, parts = re.findall(r'<link rel="stylesheet" href="([^"]+)">',whole), re.findall(r'<script src="([^"]+)">',whole)
assert "<!-- features" not in whole and "<!-- styles" not in whole and whole.index(f'href="{styles[-1]}"') < whole.index('<div class="app">') and len(set(parts)) == len(parts)
assert styles == ["/look.css"]+[m["styles"] for m in extensions.manifests().values() if "styles" in m] and len(styles) > 1
forms = [f"/apps/{p.parent.name}/page.js" for p in Path("apps").glob("*/page.js")]
assert forms and set(forms) < set(parts) and all(parts.index(f) > parts.index("/connect.js") for f in forms)
for at in styles+parts:
    r = TestClient(app).get(at,auth=("guide",login))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css" if at in styles else "text/javascript") and r.text.strip(), at
    assert TestClient(app).get(at).status_code == 401, at
# A task of a feature begins with its name. Another one is left out and named, without what it says.
from core import tasks
given = [dict(key=key,version=1,title=title,ask="Look up.",since=date(2026,12,23),item=None) for key,title in (("comet:one","Comet seen"),("tail:one","Secret tail"))]
comet = type("",(),dict(waiting=staticmethod(lambda db,tenant,state:given)))
with patch.object(extensions,"having",lambda point:[("comet",comet)] if point == "tasks" else []), patch.object(extensions,"manifests",lambda:dict(comet=GOOD)), patch.object(tasks.log,"warning") as warned:
    r = TestClient(app).get("/tasks",auth=("guide",login))
assert r.status_code == 200, r.text[:300]
assert [(t["key"],t["kind"],t["title"]) for t in r.json()["tasks"] if t["kind"] == "comet"] == [("comet:one","comet","Comet seen")]
assert [c.args[0] % c.args[1:] for c in warned.call_args_list] == ["A task of the part “"+GOOD["name"]+"” is left out: its key does not begin as agreed."]
# One that breaks is named under the name that people know, and the page goes on.
with patch.object(extensions,"having",lambda point:[("comet",type("",(),dict(waiting=staticmethod(lambda db,*_:db.execute("SELECT secret FROM no_such_table")))))] if point == "tasks" else []), patch.object(extensions,"manifests",lambda:dict(comet=GOOD)), patch.object(tasks.log,"warning") as warned:
    r = TestClient(app).get("/tasks",auth=("guide",login))
assert r.status_code == 200 and r.json()["missing"] == [GOOD["name"]] and warned.call_args.args[1:] == (GOOD["name"],"UndefinedTable")
# A task from before the feature had its folder keeps its name, and says itself where it belongs.
given = [dict(key="same:sky",version=1,kind="identity",title="Two skies?",ask="Look up.",why="Nobody owns the sky",count=2,page="Identity review",administrators=True)]
for old,seen in ((["same:sky"],1),([],0)):
    with patch.object(extensions,"having",lambda point:[("comet",comet)] if point == "tasks" else []), patch.object(extensions,"manifests",lambda:dict(comet=GOOD | dict(old_tasks=old))), patch.object(tasks.log,"warning"):
        found = [t for t in TestClient(app).get("/tasks",auth=("guide",login)).json()["tasks"] if t["key"] == "same:sky"]
    assert len(found) == seen and all((t["kind"],t["why"],t["count"],t["page"]) == ("identity","Nobody owns the sky",2,"Identity review") for t in found), found
# One that breaks in the middle of its work on the database is left out of the answer about a CI. The next one still finds the database usable.
from core.clock import connect
def spoiled(db, *_):
    db.execute("SELECT secret FROM no_such_table")
def fine(db, *_):
    return db.execute("SELECT 7 AS n").fetchone()["n"]
two = [("comet",type("",(),dict(for_assistant=staticmethod(spoiled),counts=staticmethod(spoiled)))),("tail",type("",(),dict(for_assistant=staticmethod(fine),counts=staticmethod(fine))))]
with patch.object(extensions,"having",lambda point:two), patch.object(extensions.log,"warning") as warned, connect() as db:
    assert extensions.ask("assistant",db,tenant,{},"x") == {"tail":7} == extensions.ask("map",db,tenant)
assert [c.args[0] % c.args[1:] for c in warned.call_args_list] == [f"Feature comet failed at {point}: UndefinedTable" for point in ("assistant","map")]
# A tool for assistants. The door checks who asks, notes the call and gives a connection that cannot write. The feature only answers.
import asyncio
from types import SimpleNamespace
from core.callers import Caller
import mcp_server
def see_comet(connect, caller, id:str, nights:int=1) -> dict:
    with connect() as db:
        if id == "write":
            db.execute("DELETE FROM agent_call")
        return dict(id=id,nights=nights,who=caller.name,calls=db.execute("SELECT count(*) AS n FROM agent_call WHERE tenant=%s",(tenant,)).fetchone()["n"])
said = dict(see_comet=dict(title="See it",says="Whether it can be seen."))
with patch.object(extensions,"tools_said",lambda:said), patch.object(extensions,"tools",lambda:dict(see_comet=see_comet)):
    server = mcp_server.build(connect)
made = server._tool_manager.get_tool("see_comet")
assert (made.title,made.description,made.annotations.readOnlyHint) == ("See it","Whether it can be seen.",True)
assert set(made.parameters["properties"]) == {"id","nights"} and made.parameters["required"] == ["id"] and made.parameters["properties"]["nights"]["type"] == "integer", made.parameters
def ask(profile, **values):
    caller = Caller(tenant,"key:"+profile,"Desk","key",profile,False)
    ctx = SimpleNamespace(request_context=SimpleNamespace(request=SimpleNamespace(scope={"rooksaga.caller":caller})))
    try:
        return asyncio.run(made.fn(ctx,**values))
    except Exception as exc:
        return str(exc)
notes = lambda:[(r["profile"],r["target"],r["outcome"]) for r in connect().__enter__().execute("SELECT profile,target,outcome FROM agent_call WHERE tenant=%s AND tool='see_comet' ORDER BY id",(tenant,)).fetchall()]
with patch.dict(mcp_server.TOOLS,see_comet=mcp_server.READ), patch.object(mcp_server.log,"error") as broken:
    assert ask("consult",id="halley",nights=3) == dict(id="halley",nights=3,who="Desk",calls=0,note=mcp_server.agent_read.NOTE)
    assert "does not include this tool" in ask("guest",id="halley")
    assert ask("consult",id="write") == "This could not be answered." and "ReadOnly" in broken.call_args.args[2]
assert notes() == [("consult","halley","answered"),("guest","halley","not allowed"),("consult","write","failed")], notes()
# What a person still has to say about a CI: a feature that knows more takes the place of the line of the core. A line that no page knows is left out.
from ci_page import joined
line = lambda what,says="core":dict(what=what,says=says)
assert joined([line("purpose"),line("place"),line("copy")],{"comet":[line("place","The comet says it"),line("tail")],"tail":[]}) == [line("purpose"),line("place","The comet says it"),line("copy")]
assert joined([line("copy")],{"comet":[line("place","new")]}) == [line("place","new"),line("copy")] and joined([line("owner")],{}) == [line("owner")]
# What is really there keeps the contract.
for key in ("alerts","outages"):
    assert key in extensions.features() or not Path("features",key,"manifest.json").exists()
print("PASS a feature that does not keep the contract stops the start, and one that breaks hurts nobody else")
