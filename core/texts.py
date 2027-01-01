"""Which records a text names, what its author marked in it, and the links of an article.

Matching names is free and stays on this server. Nothing is linked until somebody says so, and a link never decides who
may read an article."""
import re
import unicodedata
from typing import Literal

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from core.inventory import parents, retired

MOST = 8

LETTERS = str.maketrans({"ø":"o","æ":"ae","œ":"oe","ß":"ss","đ":"d","ł":"l","þ":"th","ð":"d"})
# Words so common that they say nothing when they stand somewhere in a text. In the title they count.
COMMON = {"mail","email","web","website","server","home","house","office","storage","backup","photos","files","calendar","network",
          "router","switch","internet","database","monitoring","test","printer","phone","camera","garden","kitchen","device","host","service"}
PICTURE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")


def scan(said, index, longest):
    """Names in a list of words, from left to right. The longest name wins."""
    at = 0
    while at < len(said):
        tries = (tuple(said[at:at+n]) for n in sorted(longest.get(said[at],()),reverse=True))
        name = next((n for n in tries if n in index),None)
        if name:
            yield name
        at += len(name) if name else 1


def weak(name):
    """Says nothing when it stands somewhere in a text."""
    return len(name) == 1 and (len(name[0]) < 4 or name[0] in COMMON or name[0].isdigit())


def plain(text):
    """Lower case, without accents, so that Færge, faerge and FÆRGE are one word."""
    text = unicodedata.normalize("NFKD",text.casefold().translate(LETTERS))
    return "".join(c for c in text if not unicodedata.combining(c))


def words(text):
    return re.findall(r"[^\W_]+",plain(text))


def targets(state):
    """Items in use and places. A class is too general to be what an article is about."""
    result = {}
    for ref,item in state["item"].items():
        if not retired(state,ref):
            result["item",ref] = dict(name=item["name"],what=state["class"][item["category"]]["name"],
                service="Service" in parents(state["class"],item["category"]))
    for ref,place in state["place"].items():
        result["place",ref] = dict(name=place["name"],what="Place",service=False)
    return result


def named(state, title, text, known=(), also=()):
    """Records the text names, the best first. Whole words only, and the longest name wins."""
    able, index, longest = targets(state), {}, {}
    for key,t in able.items():
        name = tuple(words(t["name"]))
        if name:
            index.setdefault(name,[]).append(key)
            longest.setdefault(name[0],set()).add(len(name))
    # Another name people confirmed counts like the name itself.
    for name,key in dict(also).items():
        if key in able and key not in index.get(name,()):
            index.setdefault(name,[]).append(key)
            longest.setdefault(name[0],set()).add(len(name))
    count = {}
    for where,said in (("title",words(title)),("text",words(PICTURE.sub(r"\1",text)))):
        for name in scan(said,index,longest):
            if where == "title" or not weak(name):
                for key in index[name]:
                    count.setdefault(key,{"title":0,"text":0})[where] += 1
    rows = []
    for (kind,ref),n in count.items():
        if (kind,ref) not in known:
            t = able[kind,ref]
            times = "once" if n["text"] == 1 else f"{n['text']} times"
            rows.append(dict(kind=kind,ref=ref,name=t["name"],what=t["what"],origin="name",
                why="named in the title" if n["title"] else f"named {times} in the text",
                rank=(not n["title"],not t["service"],-n["text"],-len(t["name"]),t["name"].casefold(),ref)))
    rows.sort(key=lambda r:r.pop("rank"))
    return rows[:MOST]


def published(db, tenant):
    """Every published article as it is read now. One with a newer draft is left out, its author decides there."""
    return db.execute("""SELECT * FROM (SELECT DISTINCT ON (article) article,revision,type,title,markdown,status,links FROM knowledge_revision
        WHERE tenant=%s ORDER BY article,revision DESC) a WHERE status='published' AND type='article' ORDER BY title,article""",(tenant,)).fetchall()


def naming(db, tenant, name, alone=True, rows=None):
    """Published articles that name something, with the reason. alone: whether a single word in the text is enough."""
    want = tuple(words(name))
    if not want:
        return []
    found = []
    for r in published(db,tenant) if rows is None else rows:
        title, text = (sum(1 for _ in scan(words(t),{want},{want[0]:{len(want)}})) for t in (r["title"],PICTURE.sub(r"\1",r["markdown"])))
        if title or text and not weak(want) and (alone or len(want) > 1):
            found.append(dict(article=str(r["article"]),title=r["title"],links=r["links"],
                why="named in the title" if title else "named once in the text" if text == 1 else f"named {text} times in the text"))
    return found


def linked(db, tenant, article, ref):
    last = db.execute("SELECT links FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(tenant,article)).fetchone()
    return bool(last) and any((l["kind"],l["ref"]) == ("item",ref) for l in last["links"])


def attach(db, user, article, ref, note):
    """Links a published article to one more CI. Only the link is new: text, approval, steward and review date stay as they are."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,str(article)))
    last = db.execute("SELECT revision,status,links FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(user.tenant,article)).fetchone()
    if not last or last["status"] != "published":
        raise HTTPException(409,"The article changed meanwhile. Look at it again.")
    if any((l["kind"],l["ref"]) == ("item",ref) for l in last["links"]):
        return
    if len(last["links"]) >= 50:
        raise HTTPException(422,"The article has 50 links already. Remove one there first.")
    again(db,user,article,last["revision"],[*last["links"],dict(kind="item",ref=ref,inherit=False,origin="name")],note)


def detach(db, user, article, ref, note):
    """Takes such a link away again. A link that the author set stays, and so does everything else."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,str(article)))
    last = db.execute("SELECT revision,links FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(user.tenant,article)).fetchone()
    left = [l for l in last["links"] if (l["kind"],l["ref"],l.get("origin")) != ("item",ref,"name")] if last else []
    if last and len(left) < len(last["links"]):
        again(db,user,article,last["revision"],left,note)


def swap(db, user, article, old, new, note):
    """The CI is recorded under another one now. Only the link changes: text, approval, steward and review date stay as they are."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext(%s))",(user.tenant,str(article)))
    last = db.execute("SELECT revision,links FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(user.tenant,article)).fetchone()
    is_, there = lambda l,k:(l["kind"],l["ref"]) == ("item",k), any((l["kind"],l["ref"]) == ("item",new) for l in last["links"])
    again(db,user,article,last["revision"],[dict(l,ref=new) if is_(l,old) else l for l in last["links"] if not (there and is_(l,old))],note)


def again(db, user, article, revision, links, note):
    """The same article with other links."""
    db.execute("""INSERT INTO knowledge_revision (tenant,article,revision,title,markdown,status,links,images,review_on,note,author,decision_id,
            steward,cadence,expires,approved_by,scope,delegation,delegation_revision,type)
        SELECT tenant,article,revision+1,title,markdown,status,%s,images,review_on,%s,%s,decision_id,
            steward,cadence,expires,approved_by,scope,delegation,delegation_revision,type
        FROM knowledge_revision WHERE tenant=%s AND article=%s AND revision=%s""",
        (Jsonb(links),note[:500],user.subject,user.tenant,article,revision))

HIDDEN = re.compile(r"passwor|passwort|kennwort|adgangskode|passphrase|\bpin\b|token|secret|api.?key|credential",re.I)
RANDOM = re.compile(r"\b(?=[A-Za-z_-]*\d)(?=[\d_-]*[A-Za-z])[A-Za-z0-9_-]{16,}\b")


def key_of(name):
    return " ".join(words(name))


def marks(db, tenant, article=None):
    return [r for r in db.execute("""SELECT DISTINCT ON (article,lower(name)) * FROM article_mark WHERE tenant=%s AND (%s::uuid IS NULL OR article=%s)
        ORDER BY article,lower(name),id DESC""",(tenant,article,article)).fetchall() if r["active"]]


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
