"""What a monitoring tool checks inside a machine: its containers, by name.

The names are a fact of the machine (`watched_containers`), read from the tool with its other facts. Which application a
container belongs to follows from its name: "gallery-db" belongs to "Gallery" on the same machine. How a container is right
now follows from the open problems of the machine, which are asked live and name the containers that they are about. So
nothing more is asked, on the page of a CI and on the map alike. What a problem is about is never guessed: if it names no
container, nobody can say what it means for an application, and the usual conclusion stands."""
import re
from types import SimpleNamespace

FACT = "watched_containers"
CUT, MOST = 200, 5     # live.answer cuts what is longer and keeps no more messages. Then a name can be missing.


def words(name):
    return [w for w in re.split(r"[^\w]+|_",name.casefold()) if w]


def owner(container, programs):
    """The application of a container: the one whose name it begins with, word by word. The longest name counts. None if two fit equally well."""
    own, best = words(container), {}
    starts = {"".join(own[:n]):n for n in range(1,len(own)+1)}
    for key,names in programs.items():
        if fits := [starts[s] for n in names if (s := "".join(words(n))) in starts]:
            best.setdefault(max(fits),[]).append(key)
    top = best.get(max(best,default=0),[])
    return top[0] if len(top) == 1 else None


def known(state, facts):
    """Machine to the tool that checks its containers, and each container to its application (None without one)."""
    from core import inventory
    result, mine, on = {}, inventory.programs(state), inventory.edges(state,"runs-on")
    for machine,rows in facts.items():
        told = [f for f in rows if f["attribute"] == FACT and f["state"] == "seen"]
        if not told or machine not in state["item"]:
            continue
        there = {k:[state["item"][k]["name"],*state["item"][k].get("known_as",()),str(state["item"][k]["fields"].get("software") or ""),
                    *(f["value"] for f in facts.get(k,()) if f["attribute"] == "software" and f["state"] == "seen")] for k in mine if (k,machine) in on}
        names = {n for f in told for n in str(f["value"]).split(", ") if n}
        result[machine] = dict(tool=told[0]["source"],of={n:owner(n,there) for n in sorted(names)})
    return result


def about(message, names):
    """The containers that a problem names. A name inside a longer one does not count: "gallery" is not "gallery-db"."""
    return {n for n in names if re.search(r"(?<![\w.-])"+re.escape(n)+r"(?![\w-])",message)}


def judged(state, checks, key, said):
    """What the tool says about an application through its containers, or None if it says nothing clear.
    said: machine to the answers about it, each with the tool that gave it."""
    for machine,check in checks.items():
        own = [n for n,k in check["of"].items() if k == key]
        a = next((a for a in said.get(machine,()) if a.get("tool") == check["tool"]),None)
        # A machine that is silent or switched off says nothing about what is in it.
        if not own or not a or a.get("silent") or a["state"] in ("off","unknown","noted"):
            continue
        where = f"{'container' if len(own) == 1 else 'containers'} {', '.join(own)} on {state['item'][machine]['name']}"
        # The words of the tool stay apart. They are data, for people and for assistants.
        row = lambda s,says,why,words=():dict(state=s,says=says,why=f"{check['tool']} looks at the {where}{why}",messages=list(words),parts=[dict(item=machine,name=state["item"][machine]["name"])],sure="seen",tool=check["tool"])
        if hit := [m for m in a["messages"] if about(m,own)]:
            return row("warning","Needs a look"," and reports something.",hit) if a["state"] == "warning" and not a.get("severe") else row("problem","Problem"," and reports a problem.",hit)
        if hit := [m for m in a["settled"] if about(m,own)]:
            return row("off","Acknowledged",". Somebody acknowledged there what it reports.",hit)
        if len(a["messages"]) >= MOST or a.get("severe") and not elsewhere(a,check):
            return None
        return row("working","Works"," and has nothing to report.")
    return None


def elsewhere(a, check):
    """Whether every open problem of a machine belongs to an application, by its containers. Then it says nothing about the rest."""
    names = [about(m,check["of"]) for m in a["messages"]]
    return 0 < len(names) < MOST and all(n and all(check["of"][c] for c in n) and len(m) < CUT for n,m in zip(names,a["messages"]))


def feed(db, tenant):
    """Says on each application under which names it is watched, in the form of every other source. None if there is nothing to tell."""
    from core import dots
    from core.inventory import snapshot
    facts = dots.stored(db,tenant)
    if not dots.having(facts,FACT):
        return None
    rows, tools = [], set()
    for check in known(snapshot(db,tenant),facts).values():
        for key in sorted({k for k in check["of"].values() if k}):
            tools.add(check["tool"])
            rows.append(dict(ref="inside:"+key,item=key,how="its containers are checked",source="inside",external=key,name="",
                             fields=dict(watched_as=", ".join(n for n,k in check["of"].items() if k == key))))
    return dict(provider="inside",connection="",title=" and ".join(sorted(tools))+" · containers",app=SimpleNamespace(manifest={"dots":{"inside":"is"}},discover=lambda _:(rows,{})))
