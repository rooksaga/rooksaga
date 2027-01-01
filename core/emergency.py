"""Break the glass: a way in when nobody can sign in, because the accounts are missing or the sign-in service does not answer.

Only a command on the server opens it. Who can run it controls the application and its data already. It shows a code that works
once and for a quarter of an hour. The page /emergency takes the code, and then this one browser is an administrator for an hour.
Code and session lie in the table of the sessions as checksums, so no copy of the database can be used to get in, and no backup
holds them. Nothing here depends on the chosen sign-in."""
import html
import os
import sys
import time
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from psycopg.types.json import Jsonb
from core.rights import Principal

PAGE, COOKIE, WHO = "/emergency", "__Host-rooksaga-emergency", "emergency"
CODE, SESSION = "emergency code", "emergency session"
CODE_LASTS, LASTS, TOLD = 15*60, 60*60, 7


def tenant():
    return os.getenv("APP_STORE_TENANT")


def keep(connect, kind, seconds):
    from core import sessions
    return sessions.create(connect,Principal(tenant(),WHO,"Emergency access","administrator",time.time()+seconds),kind)


def noted(db, action):
    db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'emergency',%s,%s,true,true,%s)",(tenant(),WHO,"change",Jsonb(dict(what=action))))


def found(connect, request):
    """The administrator of this hour, or None."""
    from core import sessions
    key = request.cookies.get(COOKIE)
    return sessions.find(connect,key,SESSION,time.time()) if key and tenant() else None


def waits(db):
    return bool(db.execute("SELECT 1 FROM login_session WHERE settings=%s AND tenant=%s AND expires_at>now() LIMIT 1",(CODE,tenant())).fetchone())


def used(connect, code):
    """Turns a code into a session. Two browsers with the same code cannot both get in."""
    from core import sessions
    with connect() as db:
        gone = db.execute("DELETE FROM login_session WHERE key_hash=%s AND settings=%s AND tenant=%s AND expires_at>now() RETURNING 1",(sessions.digest(code.strip()),CODE,tenant())).fetchone()
        if gone:
            noted(db,"used")
    return keep(connect,SESSION,LASTS) if gone else None


def lately(db):
    """When it was used in the last days, for every administrator."""
    row = db.execute("""SELECT max(recorded_at) AS at FROM integration_event WHERE tenant=%s AND app_id='emergency' AND settings->>'what'='used'
        AND recorded_at>now()-%s*interval '1 day'""",(tenant(),TOLD)).fetchone()
    return row["at"]


def page(text, form=False, status=200):
    from core.door import LOGO, PAGE as LOOK
    body = LOOK
    for name, value in dict(title="Emergency access",text=html.escape(text),logo=LOGO).items():
        body = body.replace(f"@{name}@",value)
    field = """<form method="post" action="/emergency"><p><label>Code from the server<br><input name="code" autocomplete="off" autofocus required></label></p><button>Open Rooksaga for one hour</button></form>"""
    start, end = body.index('<a href="/auth/login">'), body.index("</a>")+4
    return HTMLResponse(body[:start]+(field if form else "")+body[end:],status,headers={"Cache-Control":"no-store"})


HOW = "If nobody can sign in, the person who runs the server can open this page. They run the command: bash emergency.sh. It shows a code for one use."


def register_emergency(app, connect):
    @app.get(PAGE)
    def show():
        with connect() as db:
            opened = bool(tenant()) and waits(db)
        return page("Enter the code that the command on the server shows. It works once.",True) if opened else page(HOW)

    @app.post(PAGE)
    async def enter(request: Request):
        from starlette.concurrency import run_in_threadpool
        raw = (await request.body())[:1000].decode(errors="replace")
        code = parse_qs(raw).get("code",[""])[0]
        key = await run_in_threadpool(used,connect,code) if tenant() and 20 <= len(code.strip()) <= 200 else None
        if not key:
            from core import refused
            await run_in_threadpool(refused.note,connect,"emergency")
            return page("This code does not work. It may be used already or too old. Run the command on the server again for a new one.",True,403)
        answer = RedirectResponse("/",303)
        answer.set_cookie(COOKIE,key,max_age=LASTS,path="/",secure=True,httponly=True,samesite="lax")
        return answer

    @app.post(PAGE+"/end")
    def leave(request: Request):
        from core import sessions
        sessions.end(connect,request.cookies.get(COOKIE))
        answer = RedirectResponse("/",303)
        answer.delete_cookie(COOKIE,path="/",secure=True,httponly=True,samesite="lax")
        return answer


def command(what):
    from core import settings
    from core.clock import connect
    settings.fill()
    if not tenant():
        sys.exit("APP_STORE_TENANT is missing in .env. It names the organization that this installation belongs to.")
    if what == "end":
        with connect() as db:
            count = db.execute("DELETE FROM login_session WHERE settings IN (%s,%s) AND tenant=%s",(CODE,SESSION,tenant())).rowcount
        return print("Emergency access is closed." if count else "Emergency access was not open.")
    with connect() as db:
        db.execute("DELETE FROM login_session WHERE settings=%s AND tenant=%s",(CODE,tenant()))
        noted(db,"opened")
    code = keep(connect,CODE,CODE_LASTS)
    print(f"Code, for one use in the next 15 minutes:\n\n    {code}\n\nOpen the address of Rooksaga with /emergency at the end and enter it.\nBeside the server itself this needs https. Close it again with: bash emergency.sh end")


if __name__ == "__main__":
    command(sys.argv[1] if len(sys.argv) > 1 else "")
