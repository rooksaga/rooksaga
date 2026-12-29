"""A sign-in without an access provider: one account that lives here, and the page that makes it at the first start.

The page is only there as long as there is no account. It asks for a code that stands in the log of the container, so only somebody who
controls the server can become the administrator. The code is kept in the memory of the program and nowhere else.
Whoever runs the server can open it for strangers with LOOK_AROUND=yes, as for a demo. They read and change nothing, and nothing about
them is stored: the cookie of a visitor holds no secret, because it opens what the button opens for everybody.
An access provider replaces all of this: with AUTH_PLUGIN=oidc none of these addresses exists."""
import getpass
import hashlib
import hmac
import os
import secrets
import sys
import threading
import time

import psycopg
from fastapi import HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from first_page import FRESH, SETUP, encrypted, form, name_place, protected, restoring, ways

LOGIN, LOOK = "/auth/login", "/auth/look"
ACCOUNT = LOGIN+"?with=account"
# The one account that the settings of the server name, see compose.yaml of the installation.
OWNER = "owner"
# Browsers refuse a protected cookie on an address without encryption, and at home many start with one.
OPEN_COOKIE, SESSION, LASTS = "rooksaga-session", "local account", 14*24*60*60
# Without an account, and what the cookie holds then. No key of a session has this form.
VISITOR, LOOKS = "visitor", "look-around"
SHORTEST, LONGEST = 12, 200
WRONG, WAITS = 5, 60
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
COMMAND = "docker compose exec app python local_accounts.py"


def tenant():
    return os.getenv("APP_STORE_TENANT")


def looking():
    """Whether strangers may look around. It stands only in .env, so a restored backup never opens an installation."""
    return os.getenv("LOOK_AROUND","").strip().lower() == "yes"


def checksum(password, salt=None):
    """Slow on purpose, so that nobody can try millions of passwords with a copy of the database."""
    salt = salt or secrets.token_bytes(16)
    return "scrypt$"+salt.hex()+"$"+hashlib.scrypt(password.encode(),salt=salt,n=2**15,r=8,p=1,maxmem=2**26).hex()


def right(password, kept):
    return hmac.compare_digest(checksum(password,bytes.fromhex(kept.split("$")[1])),kept)


NOBODY = checksum(secrets.token_hex(16))


def the_account(db):
    return db.execute("SELECT name,password FROM local_account WHERE tenant=%s AND account=%s",(tenant(),OWNER)).fetchone()


def problem(name, password, again):
    if not 1 <= len(name) <= 80:
        return "Enter your name."
    if password != again:
        return "The two passwords are not the same."
    if not SHORTEST <= len(password) <= LONGEST:
        return f"Choose a password with {SHORTEST} to {LONGEST} characters."
    return ""


def changed(db, password):
    """A new password ends every session that began with the old one."""
    db.execute("UPDATE local_account SET password=%s,changed_at=now() WHERE tenant=%s AND account=%s",(checksum(password),tenant(),OWNER))
    db.execute("DELETE FROM login_session WHERE tenant=%s AND subject=%s AND settings=%s",(tenant(),OWNER,SESSION))


class Tries:
    """After five wrong answers the page waits a minute. Whoever is signed in does not notice it."""
    def __init__(self):
        self.lock, self.wrong, self.until = threading.Lock(), 0, 0

    def wait(self):
        return time.monotonic() < self.until

    def missed(self):
        with self.lock:
            self.wrong += 1
            if self.wrong >= WRONG:
                self.wrong, self.until = 0, time.monotonic()+WAITS

    def met(self):
        self.wrong = 0


class Code:
    """Made once for each start of the program and shown in its log."""
    def __init__(self):
        self.lock, self.value = threading.Lock(), None

    def show(self):
        with self.lock:
            if self.value:
                return
            self.value = "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(3))
            print(f"\n    Rooksaga is ready to be set up.\n    Open its address in a browser and enter this code: {self.value}\n",flush=True)

    def fits(self, said):
        plain = lambda t:"".join(c for c in t.upper() if c.isalnum())
        return bool(self.value) and hmac.compare_digest(plain(said).encode(),plain(self.value).encode())


def note(request):
    if protected(request):
        return ""
    return " This address is not encrypted, so others in this network could read your password. Use https for every day."


class NewPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    now: str = Field(max_length=LONGEST)
    new: str = Field(max_length=LONGEST)


def local_plugin(app, connect):
    import refused
    import sessions
    from auth import Principal
    from door import paper, sheet
    if not tenant() or os.getenv("APP_STORE_ADMIN") != "local:"+OWNER:
        raise RuntimeError(f"A local account needs APP_STORE_TENANT and APP_STORE_ADMIN=local:{OWNER}")
    code, codes, tries = Code(), Tries(), Tries()

    def account():
        with connect() as db:
            return the_account(db)

    def places():
        """Whether the inventory holds a location already, as after a restore."""
        from inventory import OUTSIDE, snapshot
        with connect() as db:
            return any(k != OUTSIDE for k in snapshot(db,tenant())["place"])

    def signed_in(request, name):
        """An answer that opens Rooksaga in this browser."""
        user = Principal(tenant(),OWNER,name,None,time.time()+LASTS)
        return opened(request,sessions.create(connect,user,SESSION),LASTS)

    def opened(request, key, lasts=None):
        answer, safe = RedirectResponse("/",303), encrypted(request)
        answer.set_cookie(sessions.COOKIE if safe else OPEN_COOKIE,key,max_age=lasts,path="/",secure=safe,httponly=True,samesite="lax")
        return answer

    def setup(request, text, status=200, **was):
        fields = [("code","Code from the log","text",was.get("code",""),"off"),("name","Your name","text",was.get("name",""),"username")]
        if not places():
            fields.insert(1,("place","What do you call this place?","text",was.get("place","Home"),"off"))
        fields += [("password",f"A password, at least {SHORTEST} characters","password","","new-password"),("again","The password again","password","","new-password")]
        return sheet("Set up Rooksaga",text+note(request),SETUP,fields,"Create my account",status)

    def login(request, text, status=200, name=""):
        return sheet("Sign in to Rooksaga",text+note(request),LOGIN,[("name","Your name","text",name,"username"),("password","Password","password","","current-password")],"Sign in",status,
                     f"Forgot the password? Whoever runs the server can set a new one there: {COMMAND}")

    def closed():
        """With the first account all of this is gone for good."""
        if account():
            raise HTTPException(404)

    @app.get(SETUP)
    def show_ways():
        closed()
        if places():
            # Something is here already, as after a restore. Only the account is missing.
            return RedirectResponse(FRESH,303)
        return ways("Make your account and connect the first tool.")

    @app.get(FRESH)
    def show_setup(request: Request):
        closed()
        code.show()
        return setup(request,"The log of the container shows a code: docker compose logs app. It proves that this server is yours. An account with a password is meant for trying Rooksaga out. For every day connect an access provider.")

    @app.post(SETUP)
    async def make(request: Request):
        return await run_in_threadpool(create,request,await form(request))

    def create(request, f):
        if account():
            raise HTTPException(404)
        name, place = f.get("name","").strip(), f.get("place","").strip()
        if codes.wait():
            return setup(request,"Too many wrong codes. Wait a minute, then try again.",429,**f)
        if not code.fits(f.get("code","")):
            codes.missed()
            refused.note(connect,"setup")
            return setup(request,"This code is not right. The log of the container shows it: docker compose logs app",403,**f)
        if wrong := problem(name,f.get("password",""),f.get("again","")) or (len(place) > 80 and "Choose a shorter name for this place."):
            return setup(request,wrong,422,**f)
        with connect() as db:
            made = db.execute("INSERT INTO local_account(tenant,account,name,password) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (tenant(),OWNER,name,checksum(f["password"]))).rowcount
            if not made:
                raise HTTPException(404)
            name_place(db,Principal(tenant(),OWNER,name),place)
        code.value = None
        return signed_in(request,name)

    def opens(said):
        """Who asks for the code, and how often, is the same for both ways."""
        if codes.wait():
            raise HTTPException(429,"Too many wrong codes. Wait a minute, then try again.")
        if not code.fits(said):
            codes.missed()
            refused.note(connect,"setup")
            raise HTTPException(403,"This code is not right. The log of the container shows it: docker compose logs app")

    restoring(app,closed,opens,code.show)

    @app.get(LOGIN)
    def show_login(request: Request):
        if not account():
            return RedirectResponse(SETUP,303)
        if looking() and request.query_params.get("with") != "account":
            return paper("Look around in Rooksaga","Open the services, the map and the articles. Nothing can be changed, so you cannot break anything. No name, no email, no password.",
                         f'<form method="post" action="{LOOK}"><button>Look around</button></form><p><br><a class="quiet" href="{ACCOUNT}">Sign in with the account</a></p>')
        return login(request,"Enter the name and the password that you chose at the setup.")

    @app.post(LOOK)
    async def look(request: Request):
        await form(request)
        if not (looking() and await run_in_threadpool(account)):
            raise HTTPException(404)
        return opened(request,LOOKS)

    @app.post(LOGIN)
    async def enter(request: Request):
        return await run_in_threadpool(check,request,await form(request))

    def check(request, f):
        name, row = f.get("name","").strip(), account()
        if tries.wait():
            return login(request,"Too many wrong passwords. Wait a minute, then try again.",429,name)
        # The same work for a name that does not exist, so the time does not tell.
        fits = right(f.get("password","")[:LONGEST],row["password"] if row else NOBODY)
        if not (row and fits and name.casefold() == row["name"].casefold()):
            tries.missed()
            refused.note(connect,"account")
            return login(request,"The name or the password is wrong.",403,name)
        tries.met()
        return signed_in(request,row["name"])

    @app.post("/auth/logout")
    def leave(request: Request):
        from fastapi.responses import JSONResponse
        sessions.end(connect,sessions.key_of(request))
        answer = JSONResponse({"signed_out":True,"provider":None,"local":True})
        answer.delete_cookie(sessions.COOKIE,path="/",secure=True,httponly=True,samesite="lax")
        answer.delete_cookie(OPEN_COOKIE,path="/",httponly=True,samesite="lax")
        return answer

    def authenticate(request: Request):
        key = sessions.key_of(request)
        if key == LOOKS and looking():
            return Principal(tenant(),VISITOR,"Visitor","reader",visitor=True)
        user = sessions.find(connect,key,SESSION,time.time())
        if user is None:
            if request.url.path == "/":
                raise HTTPException(303,headers={"Location":LOGIN})
            raise HTTPException(401,"Sign in at "+LOGIN)
        return user

    @app.post("/me/password")
    def password(c: NewPassword, request: Request):
        user = authenticate(request)
        if user.visitor:
            raise HTTPException(403,"You are only looking around. Nothing can be changed here.")
        if tries.wait():
            raise HTTPException(429,"Too many wrong passwords. Wait a minute, then try again.")
        if not right(c.now,account()["password"]):
            tries.missed()
            refused.note(connect,"account",user.tenant,user.display_name)
            raise HTTPException(422,"The password of today is wrong.")
        if wrong := problem(user.display_name,c.new,c.new):
            raise HTTPException(422,wrong)
        with connect() as db:
            changed(db,c.new)
        return {"message":"Your password is changed. Sign in again with the new one."}

    try:
        if not account():
            code.show()
    except psycopg.OperationalError:
        # The database is not there yet. The page shows the code in the log when somebody opens it.
        pass
    return authenticate


def command(name):
    """On the server: a new password, or the first account without the page. Whoever can run this controls the application already."""
    import settings
    from clock import connect
    settings.fill()
    if os.getenv("AUTH_PLUGIN") != "local":
        sys.exit("This installation does not use local accounts.")
    with connect() as db:
        row = the_account(db)
    if not row and not name:
        sys.exit(f"There is no account yet. Use the page in the browser, or say the name: {COMMAND} \"Your name\"")
    # Typed by a person it is not shown. A program hands it over on standard input.
    password = getpass.getpass("New password: ") if sys.stdin.isatty() else sys.stdin.readline().rstrip("\n")
    again = getpass.getpass("The same again: ") if sys.stdin.isatty() else password
    if wrong := problem(name or row["name"],password,again):
        sys.exit(wrong)
    with connect() as db:
        if row:
            changed(db,password)
        else:
            db.execute("INSERT INTO local_account(tenant,account,name,password) VALUES (%s,%s,%s,%s)",(tenant(),OWNER,name,checksum(password)))
    print("The password is changed. Every browser has to sign in again." if row else "The account is there. Sign in with this name and password.")


if __name__ == "__main__":
    command(" ".join(sys.argv[1:]).strip())
