"""Every source that discovery can read: each app whose manifest has discovery. What is special about one, its manifest says."""
from core import appstate
from model.validate import CATALOG

# By category, and within one as the apps stand in the App Store.
APPS = {key:app for key,app in sorted(appstate.REGISTRY.items(),key=lambda row:row[1].manifest["category"]) if "discovery" in app.manifest}
FIRST = next(iter(APPS))
LABELS = {key:getattr(app,"LABEL",app.manifest["name"]) for key,app in APPS.items()}
# What a record is about, in the words of its app. The application goes by this word and not by the name of a source.
KINDS = ("website","name","watched")
ABOUT = {source:rule["what"] for app in APPS.values() for source,rule in app.manifest["discovery"].items() if "what" in rule}
# A machine with such a record runs: the source sees the machine itself and not only something written about it.
RUNS = frozenset(s for app in APPS.values() for s,rule in app.manifest["discovery"].items() if rule.get("runs"))
# What is written down about machines in the repository of an automation.
AUTOMATED = frozenset(s for app in APPS.values() if "repository.read" in app.manifest["capabilities"] for s in app.manifest["discovery"])
WEBSITES, NAMES, WATCHED = (frozenset(s for s,what in ABOUT.items() if what == kind) for kind in KINDS)


def class_label(key):
    """The name of a class of the model. "*" stands for every class and has none."""
    return "" if key == "*" else CATALOG["classes"][key]["label"]


# By the name that a record carries. ONLY: the one class its records may be linked to. SINGLE: a CI has at most one of its records.
ONLY = {LABELS[k]:class_label(app.manifest["only_class"]) for k,app in APPS.items() if "only_class" in app.manifest}
SINGLE = frozenset(LABELS[k] for k,app in APPS.items() if app.manifest.get("one_record"))
# Which source knows an attribute best: class to attribute to its name, from what the apps say under leads.
LEADS = {}
for key,app in APPS.items():
    for cls,fields in app.manifest.get("leads",{}).items():
        for field in fields:
            LEADS.setdefault(class_label(cls),{}).setdefault(field,LABELS[key])


def leader(lineage, field):
    """lineage: a class and those above it. The most exact class counts first, a claim for every class last."""
    return next((LEADS[cls][field] for cls in (*lineage,"") if field in LEADS.get(cls,{})),"Manual")


def feed_of(provider, source):
    """The name under which a record of this kind counts: the app, or app and kind if each of its kinds has a feed of its own."""
    app = APPS[provider]
    return LABELS[provider]+" / "+app.manifest["discovery"][source]["feed"] if app.manifest.get("feed_per_kind") else LABELS[provider]


def connections(provider):
    """Names of the saved connections. A source that has just one has no name for it."""
    app = APPS[provider]
    return app.connections() if hasattr(app,"connections") else {"":{}}


def settings_of(provider, connection):
    """What discover() of the app is given: the saved connection, the only one it has, or nothing."""
    app = APPS[provider]
    if hasattr(app,"connections"):
        return app.config(connection)
    return app.config() if hasattr(app,"config") else None


def feeders(db, tenant):
    """What the Discovery page can offer, connected or not. first: it knows the machines themselves, so it is read before what only points to them."""
    result = []
    for key in APPS:
        on, first = appstate.current(db,tenant,key)["enabled"], "inventory.read" in APPS[key].manifest["capabilities"]
        names = [n for n,c in connections(key).items() if not c.get("paused")] if on else []
        result += [dict(provider=key,title=LABELS[key]+(" · "+n if n else ""),connection=n,ready=True,first=first) for n in names]
        if not names:
            result.append(dict(provider=key,title=LABELS[key],connection="",ready=False,first=first))
    return result
