"""A thing that gets another name stays the same thing.

A source recognizes a record by its own ID. If that stays and the name is new, a person is asked once whether the CI takes it.
A source that knows a thing only by its name reports a new one instead. Then the address or the roles say whether it is the old one.
Earlier names stay with the CI, so that a tool which still uses one is understood. Nothing is written back into another system."""
from core.reconcile import clean, signals

NAMES = {"name or hostname","short hostname"}
EARLIER = "earlier name"
MOST = 20
# How the source tells a record apart, as its app says. Without a word it is the name, which is weak.
BY = {"mac":"its MAC address","number":"its machine number","id":"its ID in that system","connection":"the connection to it","name":"its name only"}


def nameless(row):
    """Whether a source has no name for a device and repeats its address instead. That is never a new name."""
    return clean(row["name"]) in {clean(str(row["fields"][k])) for k in ("mac","address") if row["fields"].get(k)}


def tokens(name):
    return {value for kind,value in signals(name,{}) if kind in NAMES}


def like(a, b):
    return bool(tokens(a) & tokens(b)) or clean(a) == clean(b)


def elsewhere(state):
    """CI to the name that its tools use now, if it is another one: at least two of them agree, and fewer still use the name of the CI."""
    from core.inventory import retired
    said = {}
    for ref,link in state["link"].items():
        if link["target"] and ref in state["source"]:
            source = state["source"][ref]
            said.setdefault(link["target"],{}).setdefault(clean(source["name"]),(source["name"],set()))[1].add(source["feed"])
    found = {}
    for key,names in said.items():
        if key not in state["item"] or retired(state,key):
            continue
        own = state["item"][key]["name"]
        name, tools = max(names.values(),key=lambda n:(len(n[1]),n[0]))
        if len(tools) > 1 and not like(own,name) and len(tools) > len({t for n,who in names.values() if like(own,n) for t in who}):
            found[key] = dict(name=name,by=sorted(tools))
    return found


def before(old, name):
    """The names that a CI had until now, if it is called this from now on. The newest is last."""
    had = [n for n in (*old.get("earlier",()),old["name"]) if clean(n) != clean(name)]
    return [n for i,n in enumerate(had) if clean(n) not in {clean(x) for x in had[i+1:]}][-MOST:]


def attach(state):
    """Which earlier names still count. One that another CI has now, or had as well, says nothing."""
    if not any(i.get("earlier") for i in state["item"].values()):
        return state
    present, past = {}, {}
    for key,item in state["item"].items():
        if not item.get("withdrawn"):
            for t in tokens(item["name"]):
                present.setdefault(t,set()).add(key)
            for name in item.get("earlier",()):
                for t in tokens(name):
                    past.setdefault(t,set()).add(key)
    for ref,link in state["link"].items():
        if link["target"]:
            for t in tokens(state["source"][ref]["name"]):
                present.setdefault(t,set()).add(link["target"])
    for t,keys in past.items():
        if len(keys) == 1 and present.get(t,keys) <= keys:
            item = state["item"][next(iter(keys))]
            item["known_as"] = sorted({*item.get("known_as",()),t})
    return state


def hard(fields):
    return {s for s in signals("",fields) if s[0] in ("MAC","IP address","serial","uuid")}


def another(old, row):
    """What says that the same place in the source holds another thing now, such as a machine number that was given away. Empty if nothing does."""
    a, b = hard(old["fields"] | old.get("raw",{})), hard(row["fields"] | row.get("raw",{}))
    of = lambda signs,kind:{v for k,v in signs if k == kind}
    if of(a,"uuid") and of(b,"uuid"):
        return "" if of(a,"uuid") & of(b,"uuid") else "hardware ID"
    if of(a,"serial") and of(b,"serial"):
        return "" if of(a,"serial") & of(b,"serial") else "serial number"
    # A new network card alone is no other machine. A new card and a new name are.
    if old["name"] != row["name"] and of(a,"MAC") and of(b,"MAC") and not of(a,"MAC") & of(b,"MAC"):
        return "MAC address and another name"
    return ""


def only_named(before_, row, old_name):
    """The attributes that repeat the name of the record and changed with it."""
    return {k for k,v in row["raw"].items() if k in before_ and before_[k] != v and before_[k] == old_name and v == row["name"]}


def successors(state, rows, missing):
    """Marks each new record that is probably a linked one under another name: the source no longer returns the old one, and the new one has
    the same address, number or roles. missing: what this one connection no longer returns. One to one only. If two could be it, a person looks at each."""
    gone = {ref:state["source"][ref] for ref in missing if state["link"].get(ref,{}).get("target")}
    fresh = {r["ref"]:r for r in rows if not r["linked"] and state["link"].get(r["ref"],{}).get("action") != "skip" and not r["raw"].get("template")}

    def same(old, row):
        a, b = hard(old["fields"] | old.get("raw",{})), hard(row["fields"] | row["raw"])
        kinds = {k for k,_ in a & b}
        if any({v for k,v in a if k == kind} and {v for k,v in b if k == kind} and kind not in kinds for kind in ("uuid","serial","MAC","IP address")):
            return ""
        return " and ".join(sorted({"MAC":"MAC address","uuid":"hardware ID","serial":"serial number"}.get(k,k) for k in kinds))

    def work(old, row):
        a, b = ([f.get(k) for k in ("automation_roles","automation_groups")] for f in (old.get("raw") or old["fields"],row["raw"]))
        addresses = [{v for k,v in hard(f) if k == "IP address"} for f in (old["fields"],row["raw"])]
        return "roles and groups" if a[0] and a == b and not all(addresses) else ""
    for test in (same,work):
        found = {(o,n):why for o,old in gone.items() for n,row in fresh.items() if old["source"] == row["source"] and (why := test(old,row))}
        for (o,n),why in found.items():
            target, row = state["link"][o]["target"], fresh[n]
            if sum(x == o for x,_ in found) > 1 or sum(x == n for _,x in found) > 1 or set(row["matches"])-{target}:
                continue
            row.update(successor_of=o,same=why,matches=[target],match_reasons={target:row["match_reasons"].get(target) or [why]})
        taken = {n for _,n in found} | {o for o,_ in found}
        gone, fresh = ({k:v for k,v in d.items() if k not in taken} for d in (gone,fresh))
    return rows


def recognised(source, rules):
    """How the source knows this record, in words, and whether that is weak."""
    by = rules.get(source["source"],{}).get("known_by","name")
    more = [text for kind,text in (("uuid","its hardware ID"),("serial","its serial number")) if any(k == kind for k,_ in hard(source["fields"]))]
    return dict(by=" and ".join(["its name" if by == "name" and more else BY[by],*more]),weak=by == "name" and not more)
