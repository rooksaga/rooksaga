"""Finds the features in features/ and asks them. A feature plugs in at the points below, and the core names none of them.

ARCHITECTURE.md, "A small core", says what each point is for."""
from functools import cache
from importlib import import_module
import json
import logging

from fastapi import Depends
from fastapi.responses import FileResponse, HTMLResponse

from core import HERE

POINTS = dict(addresses="register",background="tick",assistant="for_assistant",tools="tools",map="counts",tasks="waiting",missing="still_missing")
NEEDED = {"id","name","description","api_version"}
KNOWN = NEEDED | {"needs","extends","answers","editors","script","styles","pages","tools","old_tasks"}
MARKER, STYLES = "<!-- features and apps -->", "<!-- styles of features -->"
# What a feature brings for the page: field of the manifest with the address, and the file behind it.
FILES = {"script":"page.js","styles":"page.css"}
MEDIA = {".js":"text/javascript",".css":"text/css"}
log = logging.getLogger("rooksaga.extensions")


def refuse(key, why):
    raise RuntimeError(f"Feature {key}: {why}")


def read(folder):
    """The manifest of one folder, or a sentence that says what is wrong with it."""
    key = folder.name
    try:
        said = json.loads((folder/"manifest.json").read_text(encoding="utf-8"))
    except (OSError,ValueError):
        refuse(key,"manifest.json is missing or is no JSON.")
    if wrong := sorted(set(said)-KNOWN):
        refuse(key,"the manifest has unknown fields: "+", ".join(wrong))
    if missing := sorted(NEEDED-set(said)):
        refuse(key,"the manifest lacks: "+", ".join(missing))
    if said["id"] != key:
        refuse(key,"the id in the manifest is not the name of the folder.")
    if said["api_version"] != 1:
        refuse(key,"api_version must be 1.")
    if wrong := sorted(set(said.get("extends",()))-set(POINTS)):
        refuse(key,"the manifest extends unknown points: "+", ".join(wrong))
    if "assistant" in said.get("extends",()) and not said.get("answers"):
        refuse(key,"it answers an assistant, so the manifest needs the word under “answers”.")
    for address in said.get("editors",()):
        method, _, path = address.partition(" ")
        if method not in ("GET","POST") or not path.startswith("/"):
            refuse(key,f"“{address}” under “editors” must be GET or POST and an address.")
    if not all(p.get("title") and p.get("says") for p in said.get("pages",{}).values()):
        refuse(key,"each page under “pages” needs a title and what it says.")
    if not all(t.get("title") and t.get("says") for t in said.get("tools",{}).values()) or ("tools" in said.get("extends",())) != bool(said.get("tools")):
        refuse(key,"each tool for assistants needs a title and what it says under “tools”, and the point “tools”.")
    for field,file in FILES.items():
        if (field in said) != (folder/file).is_file():
            refuse(key,f"“{field}” in the manifest and the file {file} belong together, and one of them is missing.")
    return said


@cache
def manifests():
    """id → manifest, each feature after those that it needs, else by id. No program of a feature is loaded."""
    folders = {p.parent for name in ("__init__.py","manifest.json") for p in (HERE/"features").glob("*/"+name)}
    waiting, ordered = {f.name:read(f) for f in sorted(folders)}, {}
    for key,said in waiting.items():
        if missing := sorted(set(said.get("needs",()))-set(waiting)):
            refuse(key,"it needs features that are not there: "+", ".join(missing))
    for word,key in (words := [(m["answers"],k) for k,m in waiting.items() if "answers" in m]):
        if other := next((k for w,k in words if w == word and k < key),None):
            refuse(key,f"the word “{word}” under “answers” belongs to the feature {other} already.")
    for what,field in (("page","pages"),("tool","tools"),("task","old_tasks")):
        for name,key in (names := [(n,k) for k,m in waiting.items() for n in m.get(field,())]):
            if other := next((k for n,k in names if n == name and k < key),None):
                refuse(key,f"the {what} “{name}” belongs to the feature {other} already.")
    while waiting:
        key = next((k for k,m in waiting.items() if set(m.get("needs",())) <= set(ordered)),None) or refuse(next(iter(waiting)),"what it needs goes in a circle.")
        ordered[key] = waiting.pop(key)
    return ordered


@cache
def features():
    """id → module. Loaded at the first call, so that a file of the core can import this one without a circle."""
    loaded = {}
    for key,said in manifests().items():
        loaded[key] = import_module("features."+key)
        for point,name in POINTS.items():
            if (point in said.get("extends",())) != hasattr(loaded[key],name):
                refuse(key,f"the point “{point}” under “extends” and the function {name} belong together, and one of them is missing.")
    return loaded


def tools():
    """name → the function behind it, for each tool that a feature gives to assistants."""
    found = {}
    for key,module in having("tools"):
        given = module.tools()
        if set(given) != set(manifests()[key]["tools"]):
            refuse(key,"the function tools and “tools” in the manifest do not name the same.")
        found |= given
    return found


def tools_said():
    """name → title and what it says, from the manifests. No program of a feature is loaded."""
    return {name:text for said in manifests().values() for name,text in said.get("tools",{}).items()}


def owns(key, task):
    """Whether a task is one of this feature. A task from before it had its folder keeps its name, with what was done to it."""
    return task.startswith(key+":") or task in manifests().get(key,{}).get("old_tasks",())


def having(point):
    return [(key,module) for key,module in features().items() if point in manifests()[key].get("extends",())]


def failed(key, point, exc):
    # Only the type. A message can repeat private values.
    log.warning("Feature %s failed at %s: %s",key,point,type(exc).__name__)


def ask(point, db, *args):
    """id → answer. One that fails is left out, and only its own work on the database is undone."""
    found = {}
    for key,module in having(point):
        try:
            with db.transaction():
                found[key] = getattr(module,POINTS[point])(db,*args)
        except Exception as exc:
            failed(key,point,exc)
    return found


def answers(db, tenant, state, ref):
    """What the features tell an assistant about a CI, each under its word."""
    return {manifests()[key]["answers"]:said for key,said in ask("assistant",db,tenant,state,ref).items()}


def background():
    """(name, function) of each feature that works by itself. The schedule asks each of them like everything else."""
    return [(manifests()[key]["name"],module.tick) for key,module in having("background")]


def editors():
    """The addresses of features that an editor may use, as pairs of method and address."""
    return [address.split(" ",1) for said in manifests().values() for address in said.get("editors",())]


def pages():
    """name → title and explanation of the pages that features bring."""
    return {name:text for said in manifests().values() for name,text in said.get("pages",{}).items()}


def send(app, identity, address, file):
    @app.get(address)
    def part(user=Depends(identity)):
        return FileResponse(file,media_type=MEDIA[file.suffix])


def register(app, identity, connect):
    for key,module in features().items():
        said = manifests()[key]
        for field,file in FILES.items():
            if field in said:
                send(app,identity,said[field],HERE/"features"/key/file)
        if "addresses" in said.get("extends",()):
            module.register(app,identity,connect)


def page(file, more=()):
    """A page with the styles and the scripts of all features at its markers. more: addresses of further scripts.

    Each is a file of its own, so that one with a mistake stops no other."""
    of = lambda field: [said[field] for said in manifests().values() if field in said]
    scripts = "\n".join(f'<script src="{at}"></script>' for at in (*of("script"),*more))
    styles = "\n".join(f'<link rel="stylesheet" href="{at}">' for at in of("styles"))
    return HTMLResponse((HERE/file).read_bytes().decode().replace(MARKER,scripts,1).replace(STYLES,styles,1))
