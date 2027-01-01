"""The first page of an empty installation: start fresh, or restore a backup.

Without an access provider whoever has the code from the log may choose (local_accounts.py). With one it is an administrator who has
signed in, and no code is needed. Until somebody has chosen, a sign-in leaves no person behind, so the installation stays empty.

After a restore the sign-in of the new installation counts, not the one of the backup. The accounts are new then, so an
administrator says once which of the people that came back they are. If the app of the access provider reads its accounts and the
provider is the same, Rooksaga knows it by itself (known_accounts.py)."""
import hmac
import json
import secrets
import threading
from html import escape
from urllib.parse import parse_qs, urlsplit

from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from core import bring_back, door, settings
from core.rights import manager

SETUP = "/setup"
FRESH, BACK, WHO = SETUP+"/new", SETUP+"/backup", SETUP+"/person"
NOT_LISTED = "new"


def encrypted(request):
    """Whether the browser came by https, also if a proxy stands in between."""
    return "https" in (urlsplit(request.headers.get("origin","")).scheme,request.headers.get("x-forwarded-proto","").split(",")[0].strip(),request.url.scheme)


def protected(request):
    """Whether nobody on the way can read what the browser sends."""
    return encrypted(request) or request.url.hostname in ("localhost","127.0.0.1","::1")


async def form(request):
    # A form of another website cannot do anything here.
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403)
    raw = (await request.body())[:4000].decode(errors="replace")
    return {k:v[0] for k,v in parse_qs(raw,keep_blank_values=True).items()}


def ways(fresh, *more):
    return door.choice("Set up Rooksaga","This installation is empty. How do you want to begin?",(
        (FRESH,"Start fresh",fresh),
        (BACK,"Restore a backup","Bring back everything from the file of a backup, with your recovery key."),*more))


def name_place(db, user, name):
    """The name of the place becomes the first location. It can be changed like every other."""
    from core.inventory import Change, OUTSIDE, change, snapshot
    state = snapshot(db,user.tenant)
    if name and not any(k != OUTSIDE for k in state["place"]):
        change(db,user,state,Change(revision=state["revision"],kind="place",name=name),None)


# Restore a backup


class Opening(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(default="",max_length=100)


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(max_length=100)


def restoring(app, allowed, opens=None, show=None):
    """`allowed` refuses whoever may not restore here. `opens` checks the code from the log, and `show` writes it there."""
    job, back = bring_back.Job(), f'<a class="quiet" href="{SETUP if opens else "/"}">Go back</a>'
    code = '<p><label>Code from the log<br><input name="code" autocomplete="off" maxlength="100" required></label></p>' if opens else ""
    why = "The log of the container shows a code: docker compose logs app. It proves that this server is yours. " if opens else ""

    @app.get(BACK,dependencies=[Depends(allowed)])
    def show_back(request: Request):
        title = "Restore a backup"
        if not protected(request):
            return door.paper(title,f"This address is not encrypted, so others in this network could read your recovery key. Open Rooksaga by https, or on the server itself as localhost. {bring_back.BY_HAND}",back)
        if not bring_back.waits():
            return door.paper(title,f"The helper that restores a backup is not there. Start it on the server with: docker compose up -d. Then load this page again. {bring_back.BY_HAND}",back)
        if show:
            show()
        return door.paper(title,why+"The recovery key opens the file and is not kept.",
            f"""<form id="restore">{code}<p><label>The file, rooksaga-….tar.age or .tar.gz<br><input name="file" type="file" accept=".age,.gz" required></label></p>
<p><label>Recovery key, if the file is encrypted<br><input name="key" type="password" autocomplete="off" maxlength="2000"></label></p>
<button>Restore</button></form><p id="said" role="status"></p><p>{back}</p><script src="/setup.js"></script>""")

    @app.get("/setup.js",dependencies=[Depends(allowed)])
    def script():
        return FileResponse("setup.js",media_type="text/javascript")

    @app.post(BACK+"/open",dependencies=[Depends(allowed)])
    def open_back(c: Opening, request: Request):
        """Who asks first. Nothing of a file is taken before that is right."""
        if not protected(request):
            raise HTTPException(422,"This address is not encrypted.")
        if opens:
            opens(c.code)
        with job.lock:
            if job.runs():
                raise HTTPException(409,"A restore is running already.")
            job.ticket, job.state = secrets.token_urlsafe(24), {"state":"open"}
            return {"ticket":job.ticket}

    def holds(ticket):
        if not job.ticket or not hmac.compare_digest(ticket.encode(),job.ticket.encode()):
            raise HTTPException(403,"Load this page again and begin once more.")

    @app.post(BACK,dependencies=[Depends(allowed)])
    async def take(request: Request):
        """One line with the ticket and the key, then the file as it is. So the key never stands in an address or a header."""
        head, began, out = b"", False, None
        try:
            async for piece in request.stream():
                if not began:
                    head += piece
                    line, found, piece = head.partition(b"\n")
                    if not found:
                        if len(head) > 5000:
                            raise HTTPException(422,"This is not what the page sends.")
                        continue
                    said = json.loads(line)
                    holds(str(said.get("ticket","")))
                    with job.lock:
                        if job.runs():
                            raise HTTPException(409,"A restore is running already.")
                        job.state = {"state":"comes"}
                    began = True
                    out = await run_in_threadpool(open,bring_back.file(),"wb")
                await run_in_threadpool(out.write,piece)
            if not began:
                raise HTTPException(422,"This is not what the page sends.")
            await run_in_threadpool(out.close)
        except BaseException as e:
            if out:
                out.close()
            if began:
                bring_back.file().unlink(missing_ok=True)
                job.state = {"state":"open"}
            if isinstance(e,OSError):
                raise HTTPException(507,"There is not enough space for the file on the server.") from None
            if isinstance(e,(ValueError,AttributeError)):
                raise HTTPException(422,"This is not what the page sends.") from None
            raise
        job.start(str(said.get("key","")))
        return {"state":"works"}

    @app.post(BACK+"/state")
    def state(c: Ticket):
        # Only the ticket counts here: the session of whoever began goes away with the tables of the empty installation.
        holds(c.ticket)
        return job.state


# With an access provider


class First:
    """Whether somebody has chosen already. Once true it stays true."""
    def __init__(self):
        self.lock, self.used = threading.Lock(), not settings.kept()

    def waits(self):
        if self.used:
            return False
        from core import clock
        with self.lock, clock.plain() as db:
            self.used = bring_back.in_use(db)
        return not self.used


first = First()


def to_name(db, user):
    """Whether this administrator still has to say which person they are, after a restore with another sign-in."""
    from core.people import links, recognised
    row = links(db,user.tenant).get(user.subject)
    if not row and recognised(db,user.tenant,user.subject):
        return False
    return (not row or row["state"] == "waiting") and bool(db.execute("SELECT 1 FROM integration_event WHERE tenant=%s AND app_id='setup' AND settings->>'what'=%s LIMIT 1",(user.tenant,bring_back.OWN_SIGN_IN)).fetchone())


def register_first_page(app, identity, connect):
    """Gives the function that says what the first address shows, or None for the application itself."""
    import os

    def page(user):
        if first.waits():
            if manager(user):
                return ways("Name this place and connect the first tool.")
            return door.paper("Rooksaga is not set up yet","Your sign-in works. An administrator decides first how this installation begins. Come back later.",'<a href="/">Try again</a>')
        if settings.kept() and manager(user):
            with connect() as db:
                if to_name(db,user):
                    return RedirectResponse(WHO,303)
        return None

    # A local account has pages of its own for this, see local_accounts.py.
    if os.getenv("AUTH_PLUGIN","basic") == "local":
        return page

    def administrator(user=Depends(identity)):
        if not first.waits():
            raise HTTPException(404)
        if not manager(user):
            raise HTTPException(403,"Administrator required")
        return user

    restoring(app,administrator)

    def name_it(text, status=200, value="Home"):
        return door.sheet("Start fresh",text,FRESH,[("place","What do you call this place?","text",value,"off")],"Start",status)

    @app.get(SETUP)
    def show(user=Depends(administrator)):
        return RedirectResponse("/",303)

    @app.get(FRESH)
    def begin(user=Depends(administrator)):
        return name_it("It becomes your first location. You can change it later.")

    @app.post(FRESH)
    async def begins(request: Request, user=Depends(administrator)):
        return await run_in_threadpool(start,user,(await form(request)).get("place","").strip())

    def start(user, place):
        if not 1 <= len(place) <= 80:
            return name_it("Enter a name with 1 to 80 characters.",422,place)
        with connect() as db:
            name_place(db,user,place)
        return RedirectResponse("/",303)

    def unnamed(user=Depends(identity)):
        with connect() as db:
            if not manager(user) or first.waits() or not to_name(db,user):
                raise HTTPException(404)
        return user

    @app.get(WHO)
    def who(user=Depends(unnamed)):
        from core.articles import directory
        from core.people import links, similar
        with connect() as db:
            entries = directory(db,user.tenant)
            known = links(db,user.tenant)
        people = {k:e["name"] for k,e in entries.items() if e["kind"] == "user" and e["active"]}
        # The same number at the same provider is the best hint, then a name that fits.
        number = user.subject.partition("#")[2]
        same = [str(r["person"]) for a,r in known.items() if number and r["state"] == "linked" and a.partition("#")[2] == number]
        likely = next((k for k in same+similar(user.display_name,entries) if k in people),None)
        rows = "".join(f'<option value="{escape(k,True)}"{" selected" if k == likely else ""}>{escape(name)}</option>' for k,name in sorted(people.items(),key=lambda p:p[1].casefold()))
        empty = "" if likely else '<option value="" selected disabled>Choose</option>'
        return door.paper("Which of these people are you?",f"The backup is back, and you signed in as {user.display_name}. Say once who you are, so that your tasks and your history belong to you.",
            f'<form method="post" action="{WHO}"><p><label>I am<br><select name="person" required>{empty}{rows}<option value="{NOT_LISTED}">Nobody in this list</option></select></label></p><button>Open Rooksaga</button></form>')

    @app.post(WHO)
    async def is_person(request: Request, user=Depends(unnamed)):
        return await run_in_threadpool(link,user,(await form(request)).get("person",""))

    def link(user, person):
        from core.articles import Entry, directory, edit_entry
        from core.people import links, lock, shown, write
        with connect() as db:
            lock(db,user.tenant)
            if not to_name(db,user):
                return RedirectResponse("/",303)
            entry = directory(db,user.tenant).get(person)
            if person == NOT_LISTED:
                person = edit_entry(db,user,Entry(kind="user",name=shown(user.display_name)))["id"]
            elif not entry or entry["kind"] != "user" or not entry["active"]:
                raise HTTPException(422,"Choose a person.")
            write(db,user.tenant,user.subject,shown(user.display_name),"linked",person,user.subject)
        return RedirectResponse("/",303)

    return page
