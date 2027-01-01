"""A computer tells what it is. Nobody knows it better: a network tool sees only its network card, and that can belong to a dock.

The report is evidence like that of every other tool and joins in core/dots.py. It changes nothing in the inventory.
A token belongs to one item, can only report for it, and ends with one click."""
from hashlib import sha256
import logging
import secrets
from types import SimpleNamespace

from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse
from psycopg.types.json import Jsonb

from core import dots
from core.attributes import gate
from core.rights import manager

log = logging.getLogger("rooksaga.own_report")
TITLE, PREFIX = "The computer itself", "rkr_"
FIELDS = ("maker","model","serial","processor","cpu_count","memory_bytes","software","version","mac")
MOST = 4096


def accepted(body):
    """What fits the model, and why the rest does not. The rules are those for everybody, see attributes.gate."""
    if not isinstance(body,dict) or len(body) > 40:
        raise HTTPException(422,"This is not a report. Paste everything from the first to the last bracket.")
    good, refused = gate(body,FIELDS)
    if not set(good) & {"model","maker","processor"}:
        raise HTTPException(422,"The report says nothing about the computer."+("" if not refused else " "+" ".join(f"{str(k)[:40]}: {why}" for k,why in refused[:5])))
    return good, [dict(attribute=str(k)[:40],why=why) for k,why in refused[:20]]


def keep(db, tenant, item, token, actor, body):
    """A new row for news, or once a day as a sign that it is still there."""
    last = db.execute("SELECT body,recorded_at>now()-interval '20 hours' AS fresh FROM own_report WHERE tenant=%s AND item=%s ORDER BY id DESC LIMIT 1",(tenant,item)).fetchone()
    if last and last["body"] == body and last["fresh"]:
        return False
    db.execute("INSERT INTO own_report(tenant,item,token,actor,body) VALUES (%s,%s,%s,%s,%s)",(tenant,item,token,actor,Jsonb(body)))
    return not last or last["body"] != body


def latest(db, tenant):
    return {r["item"]:r for r in db.execute("SELECT DISTINCT ON (item) item,body,token,recorded_at FROM own_report WHERE tenant=%s ORDER BY item,id DESC",(tenant,)).fetchall()}


def feed(db, tenant):
    """The reports in the form of every other source. None if there is no report."""
    rows = [dict(ref="own:"+item,item=item,how="told by the computer",source="computer",external=item,name="",fields=r["body"]) for item,r in latest(db,tenant).items()]
    return dict(provider="own",connection="",title=TITLE,app=SimpleNamespace(manifest={"dots":{"computer":"is"}},discover=lambda _:(rows,{}))) if rows else None


def register_own_report(app, identity, connect):
    from core.inventory import snapshot
    from core.live import machine

    def administrator(user=Depends(identity)):
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    def known(db, tenant, item):
        state = snapshot(db,tenant)
        if item not in state["item"] or not machine(state,item):
            raise HTTPException(404,"Only a computer in the inventory can report.")
        return state

    @app.get("/report/computer.sh")
    def script():
        # Everybody can read it. It holds no secret, and somebody should look at it before running it.
        return FileResponse("computer.sh",media_type="text/plain; charset=utf-8")

    @app.post("/report")
    async def report(request: Request):
        """From the computer itself. There is no person here, the token says which computer it is."""
        from starlette.concurrency import run_in_threadpool
        token = request.headers.get("authorization","").removeprefix("Bearer ").strip()
        raw = b""
        async for part in request.stream():
            raw += part
            if len(raw) > MOST:
                raise HTTPException(413,"This report is too long.")
        import json
        try:
            body = json.loads(raw)
        except ValueError:
            raise HTTPException(422,"This is not a report.") from None

        def save():
            with connect() as db:
                row = db.execute("""SELECT t.id,t.tenant,t.item FROM report_token t LEFT JOIN report_token_end e ON e.token=t.id
                    WHERE t.key_hash=%s AND e.token IS NULL""",(sha256(token.encode()).hexdigest(),)).fetchone() if token.startswith(PREFIX) else None
                if not row:
                    raise HTTPException(401,"This token is not valid any more. Create a new one on the page of the computer.")
                known(db,row["tenant"],row["item"])
                good, refused = accepted(body)
                news = keep(db,row["tenant"],row["item"],row["id"],"computer",good)
            log.info("A computer reported: token %s, %s",row["id"],"something new" if news else "nothing new")
            if news:
                dots.later(connect,row["tenant"])
            return {"saved":sorted(good),"news":news,"refused":refused}
        return await run_in_threadpool(save)

    @app.get("/own-report/{item}")
    def show(item: str, user=Depends(administrator)):
        with connect() as db:
            known(db,user.tenant,item)
            tokens = db.execute("""SELECT t.id,t.actor,t.recorded_at,(SELECT max(r.recorded_at) FROM own_report r WHERE r.token=t.id) AS used FROM report_token t
                LEFT JOIN report_token_end e ON e.token=t.id WHERE t.tenant=%s AND t.item=%s AND e.token IS NULL ORDER BY t.id""",(user.tenant,item)).fetchall()
            last = latest(db,user.tenant).get(item)
        return dict(tokens=tokens,last=last and last["recorded_at"])

    @app.post("/own-report/{item}/token")
    def create(item: str, user=Depends(administrator)):
        token = PREFIX+secrets.token_urlsafe(32)
        with connect() as db:
            known(db,user.tenant,item)
            db.execute("INSERT INTO report_token(tenant,item,key_hash,actor) VALUES (%s,%s,%s,%s)",(user.tenant,item,sha256(token.encode()).hexdigest(),user.subject))
        return {"token":token}

    @app.post("/own-report/{item}/token/{token}/end")
    def end(item: str, token: int, user=Depends(administrator)):
        with connect() as db:
            done = db.execute("""INSERT INTO report_token_end(token,actor) SELECT id,%s FROM report_token WHERE id=%s AND tenant=%s AND item=%s
                ON CONFLICT DO NOTHING RETURNING token""",(user.subject,token,user.tenant,item)).fetchone()
        if not done:
            raise HTTPException(404,"This token has ended already.")
        return {"ended":True}

    @app.post("/own-report/{item}/paste")
    def paste(item: str, body: dict, user=Depends(administrator)):
        with connect() as db:
            known(db,user.tenant,item)
            good, refused = accepted(body)
            news = keep(db,user.tenant,item,None,user.subject,good)
        if news:
            dots.refresh(connect,user.tenant)
        return {"news":news,"refused":refused}

    @app.get("/own_report.js")
    def page(user=Depends(identity)):
        return FileResponse("own_report.js",media_type="text/javascript")
