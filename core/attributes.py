"""Names, types and units of attributes come from model/catalog.json. An app translates, it never names.

A new attribute is a reviewed change to the catalog, see model/GOVERNANCE.md."""
from ipaddress import ip_address, ip_network
import json
import re
import unicodedata

from model.validate import BASE, CATALOG
from core.week import ON_DEMAND, usual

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


def written(name):
    """How a value of this attribute is written here, in words. It follows the same entries of the model that gate() and agreed() use."""
    row = LIST.get(name,{})
    said = []
    if row.get("known") == "makers":
        said.append(f"One agreed name for each maker. Other ways to write it are recognised, from a list of {len(MAKERS['makers'])} makers that comes with Rooksaga.")
    if row.get("form"):
        said.append({"mac":"Always in the form 02:00:00:00:00:01, however the source writes it.","place":"Only an IP address or a host name is accepted.",
                     "range":"Always as a network, such as 192.0.2.0/24.","hours":"Always as a week with its time zone, such as "+row.get("example","Sun 02:00-04:00 (UTC)")+"."}[row["form"]])
    if row.get("unit"):
        said.append(f"Stored as a whole number in the unit {row['unit']}. Each person sees it in the units of their own settings.")
    elif row.get("type") == "integer":
        said.append("A whole number"+(f" from {row['least']} to {row['most']}." if "most" in row else "."))
    if row.get("type") == "boolean":
        said.append("Yes or no.")
    if row.get("list"):
        said.append("Can hold several values.")
    return said or ["Kept as the source writes it, only without extra spaces."]


def similar(name):
    """Entries that list this as another name. A hint for a person, never a translation."""
    return sorted(key for key,row in LIST.items() if name.casefold() in row.get("aliases", []))


def readable_as(fields, reads):
    """Some classes read an attribute as another one: the domains of an application are the names under which people open it."""
    result = dict(fields)
    for was,now in reads.items():
        if was in result and not result.get(now):
            result[now] = result.pop(was)
    return result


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
        if isinstance(rule.get("primary"),list) and not set(rule["primary"]) <= set(rule["attributes"]):
            found.append(f"{source}: primary names an attribute that this kind does not report")
        for what in ("may_change","may_add"):
            found += [f"{source}: {what} names {name}, which this kind does not report" for name in rule.get(what,()) if name not in rule["attributes"]]
        if on := rule.get("runs_on"):
            if on["kind"] not in manifest["discovery"] or on["attribute"] not in rule["attributes"] or not on["why"]:
                found.append(f"{source}: runs_on needs a kind of this app, an attribute that names the host, and why")
    reported = {name for rule in manifest.get("discovery", {}).values() for name in rule["attributes"]}
    for cls,names in manifest.get("leads", {}).items():
        if cls != "*" and cls not in CATALOG["classes"]:
            found.append(f"leads: class {cls} is not in the catalog")
        found += [f"leads: {name} is not reported by this app" for name in names if name not in reported]
    if "only_class" in manifest and manifest["only_class"] not in CATALOG["classes"]:
        found.append(f"only_class: class {manifest['only_class']} is not in the catalog")
    for name in manifest.get("live", {}).get("attributes", []):
        if LIST.get(name, {}).get("kind") != "state":
            found.append(f"live: {name} is not a reading in the catalog")
    return found


# An icon is one line on a grid of 20 by 20. Letters of a path and numbers, nothing that could load, run or color something.
ICON = re.compile(r"M[MmLlHhVvCcSsQqAaZz0-9 .,-]{4,599}")


def icon_problems(manifest):
    path = manifest.get("icon")
    if path is None:
        return []
    if not isinstance(path,str) or not ICON.fullmatch(path) or any(float(n) > 20 for n in re.findall(r"[0-9]*\.?[0-9]+",path)):
        return ["icon: one path on a grid of 20 by 20, without colors or anything else"]
    return []


def unexplained(manifest):
    """What an app leaves open on its own page, or claims without doing it."""
    found = []
    about = manifest.get("about", {})
    if not all(about.get(k) for k in ("group","headline","answers","never")):
        found.append("about: say what the app is for, which questions it answers and what it never does")
    if any(len(step) != 2 or not all(step) or isinstance(step[1],list) and not all(isinstance(line,str) and line for line in step[1]) for step in about.get("steps", [])):
        found.append("about: each step needs a title and a text")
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


def host(value):
    if not isinstance(value, str):
        return ""
    value = value.strip().rstrip(".").lower()
    try:
        return str(ip_address(value))
    except ValueError:
        pass
    try:
        name = value.encode("idna").decode("ascii")
    except UnicodeError:
        return ""
    if len(name) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                                  for part in name.split(".")):
        return ""
    return name


# What devices and programs say when nobody filled it in.
BLANK = {"none","unknown","n/a","null","default string","to be filled by oem","to be filled by o.e.m.","system serial number","system product name","system manufacturer","not specified","0123456789","123456789"}
LONGEST = 512


def shaped(form, text):
    """The value in its usual way of writing, or None if it is something else."""
    if form == "mac":
        parts = [re.sub("[-:.]","",p).lower() for p in text.replace(","," ").split()]
        return ", ".join(":".join(p[i:i+2] for i in range(0,12,2)) for p in parts) if parts and all(re.fullmatch("[0-9a-f]{12}",p) for p in parts) else None
    if form == "range":
        try:
            return str(ip_network(text,strict=False))
        except ValueError:
            return None
    if form == "hours":
        return usual(text)
    return text if host(text) else None


def strange(facts, now=()):
    """Why an assistant may not write these facts of a CI, or nothing. What a person bought is an asset and never a fact of a CI."""
    key = next((k for k in facts if k not in LIST and k not in now),None)
    return f"“{key[:64]}” is no attribute. Use one of: "+", ".join(sorted(LIST))+". When, where and for how much something was bought belongs to an asset." if key else ""


def gate(values, names=None, own=False):
    """The one gate for attribute values. Everything passes here: what a person types, what an app or a computer reports, what
    an assistant suggests and what a file brings. The rules are in the model and nowhere else.

    names: what this source may report. own: a person may keep a detail under a name of their own.
    Returns what fits, and for the rest the attribute with a sentence why not."""
    good, refused = {}, []
    for key,value in values.items():
        row = LIST.get(key)
        if not row and own and names is None:
            good[key] = value
            continue
        if not row or names is not None and key not in names:
            refused.append((key,"is not in the model" if not row else "is not reported by this source"))
            continue
        label = row["label"]
        if type(value) is not TYPES[row["type"]]:
            refused.append((key,f"{label} needs "+{"string":"a text","integer":"a whole number","boolean":"yes or no"}[row["type"]]+"."))
        elif row["type"] == "integer" and not row.get("least",-2**53) <= value <= row.get("most",2**53):
            refused.append((key,f"{label} is outside of what is possible."))
        elif row["type"] == "string":
            text = " ".join(value.split())
            if len(text) > LONGEST or not text.isprintable():
                refused.append((key,f"{label} is too long or has signs that cannot be shown."))
            elif text.casefold() in BLANK or not text:
                refused.append((key,f"{label} says nothing."))
            elif row.get("form") and ((shape := shaped(row["form"],text)) is None or shape == ON_DEMAND and not row.get("on_demand")):
                refused.append((key,f"{label} is not "+{"mac":"a MAC address such as 02:00:00:00:00:01","place":"an IP address or a host name","range":"a network such as 192.0.2.0/24","hours":"a week such as Mon-Fri 17:00-23:00, Sat 04:00-23:00 (Europe/Copenhagen)"+(", or On demand" if row.get("on_demand") else "")}[row["form"]]+"."))
            else:
                good[key] = shape if row.get("form") else text
        else:
            good[key] = value
    return good, refused


def accept(names, values):
    """What an app may report for one record. The rest is left out."""
    return gate({k:v for k,v in values.items() if v is not None and v != ""},names)[0]


def register_attributes(app, identity):
    from fastapi import Depends
    from fastapi.responses import FileResponse

    @app.get("/attributes")
    def attributes(user=Depends(identity)):
        return {"attributes": LIST, "units": UNITS}

    @app.get("/units.js")
    def script(user=Depends(identity)):
        return FileResponse("units.js", media_type="text/javascript")


def readable(v, known):
    if isinstance(v,bool):
        return "yes" if v else "no"
    if known.get("unit") == "byte" and isinstance(v,int):
        base, names = (1024,("KiB","MiB","GiB","TiB")) if known.get("base") == 1024 else (1000,("KB","MB","GB","TB"))
        size, name = float(v), "byte"
        for n in names:
            if size < base:
                break
            size, name = size/base, n
        return f"{size:.1f}".removesuffix(".0")+" "+name
    return f"{v} {known.get('unit') or ''}".strip()
