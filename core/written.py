"""What a tool sees and what is nobody's business, unless somebody wrote about it.

A wireless network shows phones and visitors next to a wall charger. Only what is written down somewhere becomes a find.
All others are counted and dropped here, before anything is saved, logged or shown."""
import os

from core.reconcile import WRITTEN, candidates

LONGER = "a longer name, at the same location"
# What api.py brings: (db, tenant) gives rows of the names under which a device is known and the name of its record.
CALLED = []


def hidden(mac):
    """Most phones make up an address for each network. The second bit of the first number says so."""
    try:
        return bool(int(mac[:2],16) & 2)
    except ValueError:
        return False


def vague(name):
    """A name made of common or short words only says nothing."""
    from core.texts import weak, words
    return all(weak((w,)) for w in words(name))


def articles(db, tenant, name, rows=None):
    """Published articles with the whole name. A single word counts only in a title: in a text “gateway” is just a word."""
    from core.texts import naming
    return [] if vague(name) else naming(db,tenant,name,alone=False,rows=rows)


def called(db, tenant):
    """The names under which people know their devices, each with the name of its record."""
    from core.texts import words
    found = {}
    for names,record in (row for give in CALLED for row in give(db,tenant)):
        for said in names:
            if said and not vague(said):
                found.setdefault(tuple(words(said)),record)
    return found


def pick(state, index, rows):
    """(rows that are left, how many others there are by the words of the app). A device that was accepted stays, whatever it is called."""
    if not any(r["source"] in WRITTEN for r in rows):
        return rows, {}
    from core import clock
    from core.inventory import retired
    from core.texts import published, words
    # Connections belong to this one organization.
    tenant = os.environ["APP_STORE_TENANT"]
    with clock.connect() as db:
        db.execute("SET TRANSACTION READ ONLY")
        texts, own = published(db,tenant), called(db,tenant)

        def known(row, given):
            if state["link"].get(row["ref"],{}).get("target"):
                return True
            why = {w for k,signs in candidates(index,row["name"],dict(mac=row["external"])).items() if not retired(state,k) for w in signs}
            if "MAC" in why:
                return True
            if hidden(row["external"]) or vague(row["name"]):
                return False
            return bool(given or why & {"name or hostname","earlier name"} or tuple(words(row["name"])) in own or meant(state,row) or articles(db,tenant,row["name"],texts))
        left, others = [], {WRITTEN[r["source"]]:0 for r in rows if r["source"] in WRITTEN}
        for row in rows:
            given = row.pop("given",False)
            if row["source"] not in WRITTEN or known(row,given):
                left.append(row)
            else:
                others[WRITTEN[row["source"]]] += 1
    return left, {k:str(n) for k,n in others.items()}


def meant(state, row):
    """The CIs that a person made for this device already, under a longer name: “Comet Go east” for “Comet Go”.

    One word would find too much. The CI has to stand where the connection does, and no record of the same app may be its own."""
    from core.inventory import parents
    from core.live import machine
    from core.texts import words
    name, where = tuple(words(row["name"])), stands(state,row)
    if len(name) < 2 or not where:
        return []
    own = {l["target"] for ref,l in state["link"].items() if l.get("target") and state["source"].get(ref,{}).get("provider") == row["provider"]}
    holds = lambda text:any(tuple(text[i:i+len(name)]) == name for i in range(len(text)-len(name)+1))
    return [k for k,item in state["item"].items() if k not in own and where in parents(state["place"],item["place"]) and holds(list(words(item["name"]))) and machine(state,k)]


def stands(state, row):
    """The place where everything else stands that this connection reports, if that is one place."""
    near = {state["item"][l["target"]]["place"] for ref,l in state["link"].items() if l.get("target") and (s := state["source"].get(ref))
            and (s["provider"],s["instance"]) == (row["provider"],row["instance"]) and s["source"] not in WRITTEN}-{"",None}
    return near.pop() if len(near) == 1 else ""


def explain(db, tenant, card, by):
    """Why this one is asked about, for the card."""
    found, own = articles(db,tenant,card["record"]), called(db,tenant)
    from core.texts import words
    asset = own.get(tuple(words(card["record"])))
    card["articles"] = [dict(id=a["article"],title=a["title"],why=a["why"]) for a in found[:10]]
    if card["what"] == "new":
        card["how"] = ""
        if found:
            card["question"] = f"Is this the “{card['record']}” from your article “{found[0]['title']}”?"
        card["says"] = "It is on your Wi-Fi and not in your inventory yet."+("" if found else f" You have an asset with this name: “{asset}”." if asset else f" Somebody gave it this name in {by}.")
    return card
