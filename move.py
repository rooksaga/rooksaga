"""Articles from another documentation system, with their audience. Nothing is opened by accident.

The old access rule is only a word. A person says once which library each word stands for. Without that, or without a
rule at all, the article stays with the team. Everything arrives as a draft, and a second run creates no duplicates."""
from hashlib import sha256
import re
from uuid import UUID

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
from uuid import uuid4

from integrations import manager
from libraries import FIRST, libraries
from told import HIDDEN, IPV4, private

PICTURE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
LINE = r"^[^\x00-\x1f]*$"


class Moved(BaseModel):
    model_config = ConfigDict(extra="ignore",str_strip_whitespace=True)
    id: str = Field(min_length=1,max_length=200,pattern=LINE)
    title: str = Field(min_length=1,max_length=200,pattern=LINE)
    markdown: str = Field(min_length=1,max_length=80000,pattern=r"^[^\x00]*$")
    language: str = Field(default="",max_length=20,pattern=LINE)
    translation_of: str = Field(default="",max_length=200,pattern=LINE)
    address: str = Field(default="",max_length=500,pattern=LINE)
    audience: str = Field(default="",max_length=80,pattern=LINE)
    # Names of pictures in the preview, name to content when it is taken over.
    images: dict[str,str] | list[str] = Field(default_factory=dict,max_length=12)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    source: str = Field(min_length=1,max_length=80,pattern=LINE)
    # The word at the source to a library here. A word without one means the team only.
    rules: dict[str,UUID] = Field(default_factory=dict,max_length=50)
    articles: list[Moved] = Field(min_length=1,max_length=1000)


class One(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    source: str = Field(min_length=1,max_length=80,pattern=LINE)
    library: UUID | None = None
    article: Moved


def mark(a):
    return sha256("\0".join((a.title,a.markdown,a.audience,a.language)).encode()).hexdigest()


def moved(db, tenant, source=None):
    return {(r["source"],r["external"]):r for r in db.execute("""SELECT DISTINCT ON (source,external) * FROM article_move
        WHERE tenant=%s AND (%s::text IS NULL OR source=%s) ORDER BY source,external,id DESC""",(tenant,source,source)).fetchall()}


def translations(db, tenant):
    """Article to its language and the articles that say the same in another one."""
    groups, result = {}, {}
    for (source,_),r in moved(db,tenant).items():
        if r["together"]:
            groups.setdefault((source,r["together"]),[]).append(r)
    for rows in groups.values():
        if len(rows) > 1:
            for r in rows:
                result[str(r["article"])] = dict(language=r["language"],others=[dict(article=str(o["article"]),language=o["language"]) for o in rows if o is not r])
    return result


def state_of(db, tenant, old, a):
    """What a run would do with it now."""
    if not old:
        return "new"
    if old["seen"] == mark(a):
        return "same"
    last = db.execute("SELECT revision,status FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(tenant,old["article"])).fetchone()
    return "archived" if last["status"] == "archived" else "update" if last["revision"] == old["revision"] else "both"


def look(a, open_):
    """What a person should see before this text is open to guests."""
    found, names = [], set(a.images)
    if not a.audience:
        found.append("It has no access rule. It stays with the team.")
    for alt,src in PICTURE.findall(a.markdown):
        if src not in names:
            found.append(f"The picture {src[:80]} is not in the file.")
        elif not alt.strip():
            found.append(f"The picture {src[:80]} needs a description.")
    if open_:
        if any(private(x) for x in IPV4.findall(a.markdown)):
            found.append("It is for guests, but names an address inside your network. Split it first.")
        if HIDDEN.search(a.markdown):
            found.append("It is for guests, but speaks about a password or a key. Read it first.")
    return found


def register_move(app, identity, connect):
    from articles import Article, record

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    async def body(request, model):
        raw = bytearray()
        async for part in request.stream():
            raw.extend(part)
            if len(raw) > 12_582_912:
                raise HTTPException(413,"This is too large. The limit is 12 MiB for the texts together, and for each article with its pictures.")
        try:
            return model.model_validate_json(raw)
        except ValidationError as exc:
            where = ".".join(str(x) for x in exc.errors()[0]["loc"][:4])
            raise HTTPException(422,f"The file does not have the expected form. Check {where}.") from None

    @app.get("/move.js")
    def script(user=Depends(identity)):
        return FileResponse("move.js",media_type="text/javascript")

    @app.get("/knowledge/move")
    def addresses(user=Depends(administrator)):
        """The old addresses and what they lead to now, for redirects."""
        with connect() as db:
            return dict(moved=[dict(source=s,id=e,address=r["address"],article=str(r["article"])) for (s,e),r in sorted(moved(db,user.tenant).items())])

    @app.post("/knowledge/move/preview")
    async def preview(request:Request,user=Depends(administrator)):
        return await run_in_threadpool(plan,user,await body(request,Batch))

    def plan(user, b):
        from reading import EVERY, audience_groups
        if len({a.id for a in b.articles}) != len(b.articles):
            raise HTTPException(422,"Two articles in the file have the same id.")
        with connect() as db:
            known, before = libraries(db,user.tenant), moved(db,user.tenant,b.source)
            names = {EVERY:"All guests"} | {k:e["name"] for k,e in audience_groups(db,user.tenant).items()}
            if not {str(l) for l in b.rules.values()} <= {k for k,l in known.items() if l["active"]}:
                raise HTTPException(422,"Choose a library that is in use.")
            rows = []
            for a in b.articles:
                target = known[str(b.rules[a.audience])] if a.audience and a.audience in b.rules else None
                readers = [names.get(x,"A former group") for x in target["audience"]] if target else []
                rows.append(dict(id=a.id,title=a.title,language=a.language,before=a.audience,state=state_of(db,user.tenant,before.get((b.source,a.id)),a),
                                 library=target["library"] if target else None,name=target["name"] if target else known[FIRST]["name"],readers=readers,
                                 look=look(a,bool(readers))+(["Its original is not in the file."] if a.translation_of and a.translation_of not in {x.id for x in b.articles} else [])))
            return dict(rows=rows,words=sorted({a.audience for a in b.articles if a.audience}))

    @app.post("/knowledge/move")
    async def take(request:Request,user=Depends(administrator)):
        return await run_in_threadpool(save,user,await body(request,One))

    def save(user, o):
        a, uploads = o.article, {}
        if not isinstance(a.images,dict):
            raise HTTPException(422,"The pictures are missing.")

        def picture(m):
            if m[2] not in a.images:
                return m[0]
            key = uuid4()
            uploads[key] = a.images[m[2]]
            return f"![{m[1]}](/knowledge/images/{key.hex})"
        markdown = PICTURE.sub(picture,a.markdown)
        with connect() as db:
            known, old = libraries(db,user.tenant), moved(db,user.tenant,o.source).get((o.source,a.id))
            if o.library and not known.get(str(o.library),{}).get("active"):
                raise HTTPException(422,"Choose a library that is in use.")
            state = state_of(db,user.tenant,old,a)
            if state == "same":
                return dict(state="same",article=old["article"])
            if state in ("both","archived"):
                raise HTTPException(409,"It was changed here as well. Nothing was replaced." if state == "both" else "It was archived here. Nothing was replaced.")
            last = db.execute("SELECT * FROM knowledge_revision WHERE tenant=%s AND article=%s ORDER BY revision DESC LIMIT 1",(user.tenant,old["article"])).fetchone() if old else {}
        kept = {k:last[k] for k in ("links","steward","scope","cadence","expires")} if last else {}
        try:
            data = Article(article=old["article"] if old else None,revision=last["revision"] if last else 0,status="draft",title=a.title,markdown=markdown,
                           note=f"Taken over from {o.source}"[:500],uploads=uploads,**kept)
        except ValidationError:
            raise HTTPException(422,"This article cannot be saved here. It may be too long.") from None

        def also(db, key, revision):
            """In the same step, so that a failure leaves nothing half done."""
            db.execute("SELECT pg_advisory_xact_lock(hashtext(%s),hashtext('move'))",(user.tenant,))
            now = moved(db,user.tenant,o.source).get((o.source,a.id))
            if (now or {}).get("id") != (old or {}).get("id"):
                raise HTTPException(409,"Somebody else takes this over right now. Look at the preview again.")
            if not old:
                # Without a library for its old rule it is in the first one, for the team only.
                db.execute("INSERT INTO library_article(tenant,article,library,actor,team_only) VALUES (%s,%s,%s,%s,%s)",
                           (user.tenant,key,o.library or UUID(FIRST),user.subject,not o.library))
            db.execute("""INSERT INTO article_move(tenant,source,external,article,revision,seen,address,language,together,old_access,actor)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(user.tenant,o.source,a.id,key,revision,mark(a),a.address,a.language,
                (a.translation_of or a.id) if a.language else "",a.audience,user.subject))
        made = record(user,data,connect,also=also)
        return dict(state=state,article=made["article"])
