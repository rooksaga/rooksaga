"""What published articles say about things: names the inventory does not know, and statements it says differently.

A mention proves that the article says so, and nothing more. It never creates, changes, links or retires anything.
Several articles are not a proof either, because they may have copied each other, so only their number is shown."""
from hashlib import sha256
from ipaddress import ip_address
import re
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from appstate import current
from rights import manager
from inventory import RELATION_LABELS, Change, change, lifecycle, snapshot
from mentions import scan, weak, words

MOST, PER_ARTICLE = 200, 50
HIDDEN = re.compile(r"passwor|passwort|kennwort|adgangskode|passphrase|\bpin\b|token|secret|api.?key|credential",re.I)
RANDOM = re.compile(r"\b(?=[A-Za-z_-]*\d)(?=[\d_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b")
HOST = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z][a-z0-9-]*[a-z]\b",re.I)
IPV4 = re.compile(r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?!\.?\d)")

# How a sentence says that two things belong together: "A needs the B". Only these words may stand between the two names.
SAYS = {
    "depends-on":("needs","requires","depends on","relies on","does not work without","braucht","benotigt","hangt ab von","kraever","afhaenger af","har brug for"),
    "runs-on":("runs on","is running on","is hosted on","lauft auf","korer pa"),
    "stored-on":("is stored on","are stored on","lies on","lie on","liegt auf","liegen auf","ligger pa"),
    "part-of":("is part of","belongs to","is a part of","ist teil von","gehort zu","er en del af","horer til"),
}
FILLER = r"(?:the|a|an|our|its|der|die|das|den|dem|unser|unsere|den|det)"
BETWEEN = {k:re.compile(rf"(?:also |always |only |auch |immer |nur |ogsa |altid )?(?:{'|'.join(v)})(?: {FILLER})?") for k,v in SAYS.items()}
# These change the meaning of a sentence, so it suggests nothing.
OTHERWISE = re.compile(r"\b(?:not|never|no|longer|planned|plan|will|would|could|should|once|formerly|used to|if|instead|nicht|nie|kein|keine|mehr|geplant|wird|wurde|fruher|falls|ikke|aldrig|ingen|planlagt|skal|hvis|tidligere)\b")


def connection(said, one, two):
    """What a sentence says about two things, by fixed words between their names. None if it says something else."""
    a, b = f" {' '.join(one)} ", f" {' '.join(two)} "
    first, second = said.find(a), said.find(b)
    if first < 0 or second < first+len(a)-1 or said.count(a) != 1 or said.count(b) != 1:
        return None
    between = said[first+len(a):second]
    kind = next((k for k,p in BETWEEN.items() if p.fullmatch(between)),None)
    rest = said.replace("does not work without","needs") if kind == "depends-on" else said
    return kind if kind and not OTHERWISE.search(rest[:first]+rest[first+len(a)-1:]) else None


def sentences(text):
    """Plain sentences without code blocks and Markdown signs. A sentence about a password is never shown."""
    text = re.sub(r"```.*?(```|$)"," ",text,flags=re.S)
    text = re.sub(r"!?\[([^\]]*)\]\(([^)\s]*)[^)]*\)",r"\1 \2",text)
    result = []
    for line in text.split("\n"):
        line = " ".join(re.sub(r"^[\s>#*+-]+|[*`|]"," ",line).split())
        result += [s for s in re.split(r"(?<=[.!?])\s+",line) if s and not HIDDEN.search(s) and not RANDOM.search(s)]
    return result


def key_of(name):
    return " ".join(words(name))


def aliases(db, tenant):
    """Other names people confirmed: words to a record."""
    return {tuple(r["name"].split()):(r["kind"],r["ref"]) for r in choices(db,tenant).values() if r["outcome"] == "same"}


def choices(db, tenant):
    return {r["name"]:r for r in db.execute("SELECT DISTINCT ON (name) * FROM name_choice WHERE tenant=%s ORDER BY name,id DESC",(tenant,)).fetchall()}


def marks(db, tenant, article=None):
    return [r for r in db.execute("""SELECT DISTINCT ON (article,lower(name)) * FROM article_mark WHERE tenant=%s AND (%s::uuid IS NULL OR article=%s)
        ORDER BY article,lower(name),id DESC""",(tenant,article,article)).fetchall() if r["active"]]


def private(text):
    try:
        a = ip_address(text)
        return a.is_private and not a.is_loopback and not a.is_unspecified
    except ValueError:
        return False


def known_addresses(state):
    """Every address and host name on an item, and the domains that are our own."""
    found, domains = {}, set()
    for ref,item in state["item"].items():
        for value in [item["name"],*item["fields"].values()]:
            if isinstance(value,str):
                for a in [m.lower() for m in HOST.findall(value)]+IPV4.findall(value):
                    found.setdefault(a,set()).add(ref)
                    if not a[0].isdigit() or not IPV4.fullmatch(a):
                        domains.add(".".join(a.split(".")[-2:]))
    return found, domains


def read(db, tenant, pending=()):
    from articles import PUBLIC
    state = snapshot(db,tenant)
    chosen, addresses = choices(db,tenant), known_addresses(state)
    docs = db.execute(f"""SELECT article,revision,title,markdown,links,recorded_at,coalesce(expires<=CURRENT_DATE,false) AS expired
        FROM ({PUBLIC}) a WHERE status='published' ORDER BY title,article""",(tenant,)).fetchall()
    marked = {}
    for m in marks(db,tenant):
        marked.setdefault(m["article"],[]).append(m)
    names, longest = {}, {}
    for ref,item in state["item"].items():
        name = tuple(words(item["name"]))
        if name:
            names.setdefault(name,[]).append(ref)
            longest.setdefault(name[0],set()).add(len(name))
    places = {key_of(p["name"]) for p in state["place"].values()}
    reported = {}
    for f in pending:
        reported.setdefault(key_of(f["name"]),f)
    missing, against, links = {}, [], {}
    # What is recorded, or was called wrong by a person, is no question.
    settled = {(e["subject"],e["target"]) for e in state["relation"].values() if e["active"] or e.get("refused") or e.get("suspended")}

    def note(name, kind, how, doc, said):
        key = key_of(name)
        row = missing.setdefault(key,dict(key=key,name=name,kind=kind,how=how,articles={}))
        at = row["articles"].setdefault(str(doc["article"]),dict(article=str(doc["article"]),title=doc["title"],revision=doc["revision"],old=doc["expired"],sentences=[]))
        if said not in at["sentences"] and len(at["sentences"]) < 5:
            at["sentences"].append(said[:300])

    for doc in docs:
        said = sentences(doc["markdown"])
        plain = [f" {' '.join(words(s))} " for s in said]
        count = 0
        for m in marked.get(doc["article"],[]):
            key = key_of(m["name"])
            if m["revision"] > doc["revision"] or not key or tuple(key.split()) in names or key in places:
                continue
            for s,p in zip(said,plain):
                if f" {key} " in p:
                    note(m["name"],m["kind"],"marked by an author",doc,s)
        direct = {l["ref"] for l in doc["links"] if l["kind"] == "item"}
        for s,p in zip(said,plain):
            here = list(dict.fromkeys(n for n in scan(p.split(),names,longest) if not weak(n))) if count < PER_ARTICLE else []
            hosts, numbers = {h.lower() for h in HOST.findall(s)}, [a for a in IPV4.findall(s) if private(a)]
            if len(here) == 2 and all(len(names[n]) == 1 and lifecycle(state["item"][names[n][0]]) != "retired" for n in here):
                one, two = (names[n][0] for n in here)
                kind = connection(p,*here)
                if kind and (one,two) not in settled:
                    count += 1
                    row = links.setdefault((one,kind,two),dict(what="connection",subject=one,target=two,name=state["item"][one]["name"],other=state["item"][two]["name"],kind=kind,label=RELATION_LABELS[kind],articles=[]))
                    if len(row["articles"]) < 5:
                        row["articles"].append(dict(article=str(doc["article"]),title=doc["title"],old=doc["expired"],sentences=[s[:300]]))
            # One thing and one address in a sentence. With more of either, nobody can tell which belongs to which.
            if len(here) == 1 and len(numbers) == 1 and len(names[here[0]]) == 1:
                ref = names[here[0]][0]
                own = {a for a,refs in addresses[0].items() if ref in refs and IPV4.fullmatch(a)}
                if own and numbers[0] not in own and lifecycle(state["item"][ref]) != "retired":
                    against.append(dict(what="address",item=ref,name=state["item"][ref]["name"],article=str(doc["article"]),title=doc["title"],old=doc["expired"],
                        sentence=s[:300],said_at=doc["recorded_at"],known_at=state["item"][ref]["observed"],known="Its recorded address is "+", ".join(sorted(own))+"."))
                    # One question about it is enough.
                    numbers = []
            for a in [*(h for h in hosts if ".".join(h.split(".")[-2:]) in addresses[1]),*numbers]:
                if a not in addresses[0] and count < PER_ARTICLE:
                    count += 1
                    note(a,"unknown","an address of your own",doc,s)
            for k in here:
                refs = names[k]
                life = [lifecycle(state["item"][r]) for r in refs]
                if all(l == "retired" for l in life):
                    count += 1
                    against.append(dict(what="retired",item=refs[0],name=state["item"][refs[0]]["name"],article=str(doc["article"]),title=doc["title"],old=doc["expired"],
                        sentence=s[:300],said_at=doc["recorded_at"],known_at=state["item"][refs[0]]["observed"],known="It is retired."))
        for ref in direct:
            item = state["item"].get(ref)
            if item and lifecycle(item) == "retired" and not any(a["item"] == ref and a["article"] == str(doc["article"]) for a in against):
                against.append(dict(what="retired",item=ref,name=item["name"],article=str(doc["article"]),title=doc["title"],old=doc["expired"],sentence="",
                    said_at=doc["recorded_at"],known_at=item["observed"],known="It is retired."))

    def settle(key, said):
        """Decided already, unless the sentences are different ones now."""
        c = chosen.get(key)
        return bool(c) and (c["outcome"] == "same" or c["outcome"] == "ignore" and c["seen"] == said)

    rows, done = [], 0
    for key,row in missing.items():
        said = sha256("\n".join(sorted({s for a in row["articles"].values() for s in a["sentences"]})).encode()).hexdigest()
        if settle(key,said):
            done += 1
            continue
        also = reported.get(key)
        rows.append(dict(row,articles=list(row["articles"].values()),count=len(row["articles"]),seen=said,
                         also=dict(provider=also["provider"],connection=also["connection"],ref=also["ref"]) if also else None))
    fresh = []
    for a in {(a["what"],a["item"],a["article"]):a for a in reversed(against)}.values():
        key, said = f"against {a['what']} {a['item']} {a['article']}", sha256((a["sentence"]+a["known"]).encode()).hexdigest()
        if settle(key,said):
            done += 1
        else:
            fresh.append(dict(a,key=key,seen=said))
    joined = []
    for (one,kind,two),row in links.items():
        key, said = f"connection {one} {kind} {two}", sha256("\n".join(sorted({s for a in row["articles"] for s in a["sentences"]})).encode()).hexdigest()
        if settle(key,said):
            done += 1
        else:
            joined.append(dict(row,key=key,seen=said))
    joined.sort(key=lambda r:(r["name"].casefold(),r["other"].casefold(),r["kind"]))
    rows.sort(key=lambda r:(r["how"] != "marked by an author",-r["count"],r["name"].casefold()))
    fresh.sort(key=lambda a:(a["name"].casefold(),a["title"].casefold()))
    return dict(missing=rows[:MOST],against=fresh[:MOST],links=joined[:MOST],left=sum(max(len(x)-MOST,0) for x in (rows,fresh,joined)),decided=done)


def reported(db, tenant):
    """Names that connected sources reported and nobody has decided, so that both are decided once."""
    from findings import waiting
    from providers import APPS, connections
    state, result = snapshot(db,tenant), []
    for provider in APPS:
        if current(db,tenant,provider)["enabled"]:
            for connection in connections(provider):
                result += [dict(name=f["name"],ref=f["ref"],provider=provider,connection=connection) for f in waiting(db,tenant,state,provider,connection)]
    return result


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    name: str = Field(min_length=2,max_length=80,pattern=r"^[^\x00-\x1f]*$")
    kind: Literal["service","item","place","unknown"] = "unknown"
    active: bool = True


def keep_marks(db, user, article, revision, given):
    before = {m["name"].casefold():m for m in marks(db,user.tenant,article)}
    for m in given:
        if HIDDEN.search(m.name) or RANDOM.search(m.name) or not key_of(m.name):
            raise HTTPException(422,"This does not look like the name of a thing. Never mark a password or a key.")
        old = before.get(m.name.casefold())
        if m.active and (not old or old["kind"] != m.kind) or old and not m.active:
            db.execute("INSERT INTO article_mark(tenant,article,revision,name,kind,active,actor) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       (user.tenant,article,revision,m.name,m.kind,m.active,user.subject))


class Choice(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    key: str = Field(min_length=1,max_length=300)
    seen: str = Field(max_length=64)
    outcome: Literal["same","ignore","link"]
    kind: Literal["","item","place"] = ""
    ref: str = Field(default="",max_length=128)
    reason: str = Field(default="",max_length=300,pattern=r"^[^\x00]*$")


def register_told(app, identity, connect):
    @app.get("/told.js")
    def script(user=Depends(identity)):
        return FileResponse("told.js",media_type="text/javascript")

    @app.get("/knowledge/told")
    def show(user=Depends(identity)):
        with connect() as db:
            boss = manager(user)
            return dict(read(db,user.tenant,reported(db,user.tenant) if boss else ()),manager=boss)

    @app.post("/knowledge/told")
    def decide(c:Choice,user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        with connect() as db:
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('told'))",(user.tenant,))
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),4004)",(user.tenant,))
            now = read(db,user.tenant)
            row = next((r for r in now["missing"]+now["against"]+now["links"] if r["key"] == c.key),None)
            if not row or row["seen"] != c.seen:
                raise HTTPException(409,"The article or the inventory changed meanwhile. Look at it again.")
            if c.outcome == "link":
                if row.get("what") != "connection":
                    raise HTTPException(422,"This says nothing about a connection.")
                state = snapshot(db,user.tenant)
                # The normal save, with its rules about which kinds of items can be connected.
                change(db,user,state,Change(revision=state["revision"],kind="relation",subject=row["subject"],target=row["target"],name=row["label"],
                                            reason=("Described in “"+row["articles"][0]["title"]+"”: "+row["articles"][0]["sentences"][0])[:1000]),None)
                return {"saved":True}
            if c.outcome == "same":
                state = snapshot(db,user.tenant)
                if "what" in row or not c.kind or c.ref not in state[c.kind]:
                    raise HTTPException(422,"Choose the record that has this name too.")
            elif not c.reason:
                raise HTTPException(422,"Say in a few words why there is nothing to do.")
            db.execute("INSERT INTO name_choice(tenant,name,outcome,kind,ref,seen,reason,actor) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                       (user.tenant,c.key,c.outcome,c.kind if c.outcome == "same" else "",c.ref if c.outcome == "same" else "",c.seen,c.reason,user.subject))
        return {"saved":True}
