"""What people said about things, as evidence. The words stay as they were written, and nobody is named.

A person of the team marks the part of a message that says how something is. That decides nothing about the request."""
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from core.inventory import retired, snapshot

# Without a stored sign-in the role of a sender is not known, and nothing is claimed.
WHO = {"guest":"a guest","reader":"a member","reviewer":"the team","administrator":"the team"}


class Mark(BaseModel):
    model_config = ConfigDict(extra="forbid",str_strip_whitespace=True)
    # Empty takes it back.
    words: str = Field(default="",max_length=500,pattern=r"^[^\x00]*$")
    item: str = Field(default="",max_length=128,pattern=r"^[^\x00]*$")


def plain(text):
    return " ".join(text.split())


def marked(db, tenant):
    """The current statement of each message, the newest message first."""
    return db.execute("""SELECT * FROM (SELECT DISTINCT ON (s.feedback) s.feedback,s.item,s.words,f.sender,f.target_kind,f.target,f.target_revision,f.recorded_at AS said_at
        FROM feedback_statement s JOIN feedback f ON f.id=s.feedback WHERE f.tenant=%s ORDER BY s.feedback,s.id DESC) x WHERE words<>'' ORDER BY said_at DESC,feedback""",(tenant,)).fetchall()


def statements(db, tenant, state, item=None, team=False):
    from feedback import current
    from core.groups import latest_roles
    rows, roles, people = marked(db,tenant), latest_roles(db,tenant), {}
    for r in rows:
        people.setdefault(r["item"],set()).add(r["sender"])
    result = []
    for r in rows:
        if r["item"] not in state["item"] or item and r["item"] != item:
            continue
        now = current(db,tenant,state,r["target_kind"],r["target"])
        said = "an assistant" if r["sender"].startswith("agent:") else WHO.get((roles.get(r["sender"]) or {}).get("role"),"a person")
        result.append(dict(item=r["item"],name=state["item"][r["item"]]["name"],words=r["words"],said_at=r["said_at"],who=said,earlier=not now or now[1] != r["target_revision"],
                           # One sender counts once, however often they write.
                           people=len(people[r["item"]]),feedback=r["feedback"] if team else None))
    return result


def register_said(app, identity, connect):
    from feedback import team

    @app.get("/said.js")
    def script(user=Depends(identity)):
        return FileResponse("said.js",media_type="text/javascript")

    @app.get("/evidence/people")
    def show(item:str="",user=Depends(identity)):
        with connect() as db:
            return dict(said=statements(db,user.tenant,snapshot(db,user.tenant),item[:128],team(user))[:200])

    @app.post("/feedback/{feedback}/statement")
    def mark(feedback:UUID,m:Mark,user=Depends(identity)):
        if not team(user):
            raise HTTPException(403,"Reviewer role required")
        with connect() as db:
            row = db.execute("SELECT text FROM feedback WHERE tenant=%s AND id=%s",(user.tenant,feedback)).fetchone()
            if not row:
                raise HTTPException(404,"Unknown feedback")
            if not m.words:
                db.execute("INSERT INTO feedback_statement(feedback,words,actor) VALUES (%s,'',%s)",(feedback,user.subject))
                return dict(marked=False)
            state = snapshot(db,user.tenant)
            if m.item not in state["item"] or retired(state,m.item):
                raise HTTPException(422,"Choose what it is about.")
            if plain(m.words) not in plain(row["text"]):
                raise HTTPException(422,"Use the words as they were written. Shorten them, but do not change them.")
            db.execute("INSERT INTO feedback_statement(feedback,item,words,actor) VALUES (%s,%s,%s,%s)",(feedback,m.item,m.words,user.subject))
            return dict(marked=True)
