"""Names, types and units of attributes come from model/catalog.json. An app translates, it never names.

A new attribute is a reviewed change to the catalog, see model/GOVERNANCE.md."""
import json
import re
import unicodedata

from model.validate import BASE, CATALOG

LIST = CATALOG["attributes"]
MAKERS = json.loads((BASE / "makers.json").read_text())
UNITS = CATALOG["units"]
TYPES = {"string": str, "integer": int, "boolean": bool}


def spelled(text, legal=False):
    """A name without case, accents, signs and, if wanted, without the form of the company."""
    plain = "".join(c for c in unicodedata.normalize("NFKD",text.casefold()) if not unicodedata.combining(c)).replace(".","")
    words = re.findall(r"[^\W_]+",plain)
    while legal and len(words) > 1 and words[-1] in MAKERS["legal"]:
        words.pop()
    return "".join(words)


KNOWN = {spelled(n,True):name for name,row in MAKERS["makers"].items() for n in (name,*row.get("also",[]))} | {spelled(name):name for name in MAKERS["makers"]}
NOBODY = {spelled(n,True) for n in MAKERS["nobody"]}


def maker(text):
    """The agreed name of a maker. A name that is not in the list stays as it is, without the form of the company."""
    text = " ".join(str(text or "").split())
    short = spelled(text,True)
    if not short or short in NOBODY:
        return ""
    if short in KNOWN or spelled(text) in KNOWN:
        return KNOWN.get(short) or KNOWN[spelled(text)]
    words = text.replace(",", " ").split()
    while len(words) > 1 and spelled(words[-1]) in MAKERS["legal"]:
        words.pop()
    return " ".join(words)


def agreed(name, value):
    """A value as the model writes it. Only names from a list of the model change, everything else stays."""
    return maker(value) if LIST.get(name,{}).get("known") == "makers" and isinstance(value,str) else value


def similar(name):
    """Entries that list this as another name. A hint for a person, never a translation."""
    return sorted(key for key,row in LIST.items() if name.casefold() in row.get("aliases", []))


def renamed(fields):
    """Values under the names used today. A replaced name is still read from old records. If both are there and
    differ, both stay, so that nothing is lost without a person seeing it."""
    old = {k:LIST[k]["replaced_by"] for k in fields if LIST.get(k, {}).get("replaced_by")}
    if not old:
        return fields
    result = {k:v for k,v in fields.items() if k not in old}
    for k,new in old.items():
        if result.setdefault(new, fields[k]) != fields[k]:
            result[k] = fields[k]
    return result


def problems(manifest):
    found = []
    for source,rule in manifest.get("discovery", {}).items():
        if rule["class"] not in CATALOG["classes"]:
            found.append(f"{source}: class {rule['class']} is not in the catalog")
        for name in rule["attributes"]:
            if name not in LIST:
                hint = similar(name)
                found.append(f"{source}: attribute {name} is not in the catalog" +
                             (f". Use {' or '.join(hint)}" if hint else ""))
            elif LIST[name].get("replaced_by"):
                found.append(f"{source}: attribute {name} was replaced. Use {LIST[name]['replaced_by']}")
        for name in rule.get("state", []):
            if name not in rule["attributes"] or LIST.get(name, {}).get("kind") != "state":
                found.append(f"{source}: {name} is not a reading")
    for name in manifest.get("live", {}).get("attributes", []):
        if LIST.get(name, {}).get("kind") != "state":
            found.append(f"live: {name} is not a reading in the catalog")
    return found


def unexplained(manifest):
    """What an app leaves open on its own page, or claims without doing it."""
    found = []
    about = manifest.get("about", {})
    if not all(about.get(k) for k in ("group","headline","answers","never")):
        found.append("about: say what the app is for, which questions it answers and what it never does")
    for example in about.get("examples", []):
        rule = manifest.get("discovery", {}).get(example["source"])
        if not rule or not set(example["fields"]) <= set(rule["attributes"]) or accept(rule["attributes"], example["fields"]) != example["fields"]:
            found.append(f"about: the example for {example['source']} shows something this app does not report")
    for source in manifest.get("discovery", {}):
        if source not in {m["source"] for m in manifest.get("mappings", [])}:
            found.append(f"{source}: no mapping is offered for it")
    labels = {row["label"] for row in CATALOG["relationships"].values()}
    for row in about.get("connects", []):
        if row["how"] not in labels:
            found.append(f"about: {row['how']} is not a relationship in the catalog")
    return found


def accept(names, values):
    """What an app may report for one record: agreed names, the right type, nothing empty."""
    return {k:v for k,v in values.items() if k in names and k in LIST and type(v) is TYPES[LIST[k]["type"]]
            and v != "" and len(str(v)) <= 512 and "\0" not in str(v)}


def wrong_type(fields, before):
    """Name of a value entered by hand that does not fit the catalog. Values saved earlier may stay."""
    return next((LIST[k]["label"] for k,v in fields.items() if k in LIST and
                 type(v) is not TYPES[LIST[k]["type"]] and (k not in before or before[k] != v)), None)


def register_attributes(app, identity):
    from fastapi import Depends
    from fastapi.responses import FileResponse

    @app.get("/attributes")
    def attributes(user=Depends(identity)):
        return {"attributes": LIST, "units": UNITS}

    @app.get("/units.js")
    def script(user=Depends(identity)):
        return FileResponse("units.js", media_type="text/javascript")
