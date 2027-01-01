"""The library that comes with Rooksaga, and an organization's own version of a lesson beside the original.

Only people in a group with this purpose may write one. The group is empty at first, so the product keeps the library
up to date. Being an administrator is not enough, because an own version stops following the updates."""
from hashlib import sha256
import io
from itertools import groupby
import json
from pathlib import Path
import re
import zipfile

from fastapi import Depends, HTTPException, Response
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core import clock
from core.appstate import REGISTRY
from core.articles import directory
from core.inventory import snapshot, retired
from model.validate import CATALOG, SCHEMA
from core import people
from core.rights import role, manager
from core.responsible import members

PURPOSE = "lessons"
TOPIC = "Connect your tools"


def written(lines):
    """A step has one line for each thing to do. A list among them is a command. It stands apart and indented, so a page can offer to copy it."""
    parts = []
    for command, some in groupby(lines,lambda l:isinstance(l,list)):
        parts += ["\n".join("  "+c for c in l) for l in some] if command else ["\n".join(some)]
    return "\n\n".join(parts)


def brought():
    """The article of each app about itself, apps/<id>/guide.json. Without the folder of the app it is gone."""
    for key, app in REGISTRY.items():
        file = Path(app.__file__).with_name("guide.json")
        if file.exists():
            guide = json.loads(file.read_text())
            yield dict(topic=TOPIC,id="connect-"+key,title=guide["title"],intro=guide["intro"],sections=[[t,written(l)] for t,l in guide["sections"]],
                       apps=[key],solves=guide.get("solves",{}))


def library():
    """The articles of Rooksaga, and those of its apps where their topic stands."""
    own = json.loads((Path(__file__).parent/"knowledge.json").read_text())
    after = 1+max(n for n,l in enumerate(own) if l["topic"] == TOPIC)
    return own[:after]+sorted(brought(),key=lambda l:l["title"].casefold())+own[after:]


LESSONS = library()
KNOWN = {l["id"]:l for l in LESSONS}
if len(KNOWN) != len(LESSONS):
    raise RuntimeError("Every lesson needs its own id")
MODEL = Path(__file__).parent/"model"
VERSION = CATALOG["version"]
EXAMPLE = json.loads((MODEL/"examples/astronomy.json").read_text())
KIT = ("README.md","SPECIFICATION.md","REFERENCES.md","GOVERNANCE.md","catalog.json",
       "exchange.schema.json","examples/astronomy.json","validate.py","test_conformance.py",
       "LICENSE-CC-BY-4.0.txt","LICENSE-APACHE-2.0.txt")


def mark(lesson):
    return sha256(json.dumps([lesson["title"],lesson["intro"],lesson["sections"]],ensure_ascii=False).encode()).hexdigest()


def versions(db, tenant):
    return {r["lesson"]:r for r in db.execute("SELECT DISTINCT ON (lesson) * FROM lesson_revision WHERE tenant=%s ORDER BY lesson,revision DESC",(tenant,)).fetchall()}


def editors(entries):
    """The groups that may write, and the people in them."""
    groups = {k for k,e in entries.items() if e["kind"] == "group" and e["active"] and PURPOSE in e["purposes"]}
    return groups, set().union(*(members(entries,g) for g in groups)) if groups else set()


def may_write(db, user):
    me = people.person_of(db,user) if role(user) in ("reader","reviewer","editor","administrator") else None
    return bool(me) and str(me["id"]) in editors(directory(db,user.tenant))[1]


def shown(db, user):
    """Every lesson as people read it here. An own version says so and keeps the original next to it."""
    own, result = versions(db,user.tenant), []
    for lesson in LESSONS:
        r = own.get(lesson["id"])
        extra = dict(revision=r["revision"] if r else 0,own=None)
        if r and r["active"]:
            extra.update(title=r["title"],intro=r["intro"],sections=r["sections"],
                own=dict(at=r["recorded_at"],changed=r["original"] != mark(lesson),original={k:lesson[k] for k in ("title","intro","sections")}))
        result.append(lesson | extra | dict(original=mark(lesson)))
    return result


def parts(text):
    """(kind, lines) of each paragraph, by the same rule as preview.js: an indented one is a command, several lines are a list."""
    for part in text.split("\n\n"):
        lines = part.split("\n")
        if any(l.startswith("  ") for l in lines[len(lines) > 1:]):
            yield "command", [l.removeprefix("  ") for l in lines] if lines[0].startswith("  ") else lines
        elif part.strip():
            yield "list" if len(lines) > 1 else "text", [l for l in lines if l.strip()]


def markdown(lesson):
    """The whole text for somebody who reads no page, such as an assistant."""
    form = dict(command=lambda l:"```\n"+"\n".join(l)+"\n```",list=lambda l:"\n".join("- "+x for x in l),text=lambda l:l[0])
    return "\n\n".join([lesson["intro"],*(said for title,text in lesson["sections"] for said in ("## "+title,*(form[k](l) for k,l in parts(text))))])


def about(item):
    """This CI stands for Rooksaga itself, so its articles are the library that comes with the version that runs."""
    return str(item["fields"].get("software") or "").strip().casefold() == "rooksaga"


def outdated(db, tenant):
    """Own versions whose original was changed by an update."""
    return [r for k,r in versions(db,tenant).items() if r["active"] and k in KNOWN and r["original"] != mark(KNOWN[k])]


def waiting(db, tenant, state):
    """One task for each own version whose original changed, for the first group that keeps them and has somebody in it."""
    if not (old := outdated(db,tenant)):
        return
    entries = directory(db,tenant)
    party = next((g for g in sorted(editors(entries)[0]) if members(entries,g)),None)
    for l in old:
        yield dict(key="lesson:"+l["lesson"],version=l["original"]+mark(KNOWN[l["lesson"]])[:12],title=l["title"],since=clock.today(),party=party,full=True,
                   ask="An update of Rooksaga changed the original of this lesson. Compare it with your version.",because="keeps your versions of the Rooksaga library",
                   why="Nobody is in the group for the Rooksaga library",page="Knowledge",more=dict(lesson=l["lesson"]))


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    title: str = Field(min_length=1,max_length=200,pattern=r"^[^\x00-\x1f]*$")
    text: str = Field(min_length=1,max_length=6000,pattern=r"^[^\x00]*$")


class Own(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    revision: int = Field(ge=0)
    original: str = Field(max_length=64)
    # False: use the original again. The own version stays in the history.
    own: bool = True
    title: str = Field(default="",max_length=200,pattern=r"^[^\x00-\x1f]*$")
    intro: str = Field(default="",max_length=2000,pattern=r"^[^\x00]*$")
    sections: list[Section] = Field(default_factory=list,max_length=30)


def register_lessons(app, identity, connect):
    @app.get("/lessons.js")
    def script(user=Depends(identity)):
        return FileResponse("lessons.js",media_type="text/javascript")

    @app.get("/preview.js")
    def preview(user=Depends(identity)):
        return FileResponse("preview.js",media_type="text/javascript")

    @app.get("/knowledge/kit")
    def kit(user=Depends(identity)):
        output = io.BytesIO()
        with zipfile.ZipFile(output,"w",zipfile.ZIP_DEFLATED) as archive:
            for name in KIT:
                archive.write(MODEL/name,name)
        return Response(output.getvalue(),media_type="application/zip",headers={
            "Content-Disposition":f'attachment; filename="service-knowledge-{VERSION}.zip"'})

    @app.get("/knowledge")
    def knowledge(user=Depends(identity)):
        with connect() as db:
            library, editor, state = shown(db,user), may_write(db,user), snapshot(db,user.tenant)
        return dict(lessons=[dict(l,editor=editor) for l in library],apps={k:REGISTRY[k].manifest["name"] for l in library for k in l.get("apps",())},about=[k for k,i in state["item"].items() if about(i) and not retired(state,k)],catalog=CATALOG,schema=SCHEMA,example=EXAMPLE,
                    manager=manager(user),
                    references=re.findall(r"^\| \[([^\]]+)\]\((https://[^)]+)\) \| (.+?) \|",
                                          (MODEL/"REFERENCES.md").read_text(),re.M))

    @app.post("/knowledge/lessons/{key}")
    def save(key:str,o:Own,user=Depends(identity)):
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('lessons'))",(user.tenant,))
            if not may_write(db,user):
                raise HTTPException(403,"Only people in the group for the Rooksaga library may change a lesson.")
            if key not in KNOWN:
                raise HTTPException(404,"Unknown lesson")
            last = versions(db,user.tenant).get(key)
            if o.revision != (last["revision"] if last else 0) or o.original != mark(KNOWN[key]):
                raise HTTPException(409,"This lesson changed meanwhile. Copy your text and reload.")
            if o.own and (not o.title or not o.intro or not o.sections):
                raise HTTPException(422,"Enter a title, an introduction and at least one part.")
            if not o.own and not (last and last["active"]):
                raise HTTPException(409,"The original is in use already.")
            db.execute("""INSERT INTO lesson_revision(tenant,lesson,revision,active,title,intro,sections,original,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (user.tenant,key,o.revision+1,o.own,o.title,o.intro,Jsonb([[s.title,s.text] for s in o.sections]),o.original,user.subject))
        return dict(revision=o.revision+1)
