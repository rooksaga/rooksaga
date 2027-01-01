"""Sign in at an access provider from the first minute, or change to it later.

Rooksaga asks for five values and tries them before they count. A person has to come back from the provider and be in the group
of the administrators. Until then the values stay in the memory of the program, and nothing is different. After it they are kept,
and Rooksaga starts again with the new sign-in. Two situations use this:

  the first page   nobody has an account yet. The code from the log says that this server is theirs (local_accounts.py).
  later            somebody began with a password and tests the sign-in in the App Store (sign_in_check.py). They stay the same person.

Nobody is asked for a token that may change the access provider. With such a token a page that was just installed could give
anybody any right there."""
from html import escape
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from psycopg.types.json import Jsonb
from starlette.concurrency import run_in_threadpool

from core import bring_back, door, settings
from core.first_page import SETUP, encrypted, form

PROVIDER, CALLBACK = SETUP+"/provider", "/auth/callback"
# Long enough to look up a value at the provider.
LASTS = 30*60
TITLE = "Sign in with your access provider"
NOT_KEPT = "The server could not keep the settings, so nothing changed."
STEPS = "https://github.com/rooksaga/rooksaga/blob/develop/install/README.md#2-with-an-access-provider-that-you-have-already"
# The settings have other names on this page than in .env.
SAYS = {"OIDC_ORIGIN":"the address of Rooksaga","OIDC_ISSUER":"the address of the provider","OIDC_CLIENT_ID":"the client ID","OIDC_CLIENT_SECRET":"the client secret","OIDC_ADMIN_GROUP":"the group"}


def plain(text):
    for name, says in SAYS.items():
        text = text.replace(name,says)
    return re.sub(r"(^|[.!?] )([a-z])",lambda m:m[1]+m[2].upper(),text)


def allowed():
    """Only an installation that keeps its settings itself can change them. What stands in .env counts first."""
    return settings.kept() and "AUTH_PLUGIN" not in settings.GIVEN


def again():
    threading.Thread(target=bring_back.leave,daemon=True).start()


def stays(db, user, subject, name):
    """The account at the provider belongs to the person who tested it, so their tasks and their history stay theirs."""
    from core.people import links, lock, shown, write
    lock(db,user.tenant)
    known = links(db,user.tenant)
    mine, other = known.get(user.subject), known.get(subject)
    if mine and mine["state"] == "linked" and not (other and other["state"] == "linked"):
        write(db,user.tenant,subject,shown(name),"linked",mine["person"],user.subject)


def switch(connect, user, result):
    """From the account with a password to the sign-in that was just tested. The values are saved already."""
    from core.local_accounts import SESSION
    from core.callers import end_keys
    with connect() as db:
        stays(db,user,result["subject"],result["name"])
        end_keys(db,user.tenant,user.subject,user.subject)
        db.execute("DELETE FROM local_account WHERE tenant=%s",(user.tenant,))
        db.execute("DELETE FROM login_session WHERE tenant=%s AND settings=%s",(user.tenant,SESSION))
        noted(db,user.tenant,user.subject)
        # Last, so that nothing of the above is gone if it cannot be kept.
        settings.choose()
    again()


def noted(db, tenant, subject):
    db.execute("INSERT INTO integration_event(tenant,app_id,actor,action,installed,enabled,settings) VALUES (%s,'setup',%s,'change',true,true,%s)",(tenant,subject,Jsonb(dict(what="changed to the access provider"))))


class Drafts:
    """What somebody entered on the first page, by the key in their browser. A new start of the program forgets it."""
    def __init__(self):
        self.lock, self.all = threading.Lock(), {}

    def of(self, browser):
        with self.lock:
            for key in [k for k,d in self.all.items() if d["until"] <= time.monotonic()]:
                del self.all[key]
            return self.all.get(browser or "")

    def new(self):
        key = secrets.token_urlsafe(32)
        with self.lock:
            self.all[key] = {"browser":key,"values":{},"done":None,"says":""}
        return self.all[key]


def register_first_provider(app, connect, tenant, closed, opens, show):
    """`closed` refuses as soon as there is an account. `opens` checks the code from the log, and `show` writes it there."""
    from core.sign_in_check import COOKIE, provider_problem, own_name, problems, trials
    from core.oidc_plugin import FIELDS, configuration
    drafts = Drafts()
    back = f'<p><a class="quiet" href="{SETUP}">Go back</a></p>'

    def here(request):
        """The address under which this browser opened Rooksaga, or None without encryption. The browser itself says it with a form.
        Before that it is what the proxy passes on."""
        said = urlsplit(request.headers.get("origin",""))
        name = said.netloc if said.scheme == "https" else request.headers.get("x-forwarded-host","").split(",")[0].strip() or request.headers.get("host","")
        return "https://"+name if encrypted(request) and name else None

    def asks(request, draft, text, status=200):
        v, origin = draft["values"] if draft else {}, here(request)
        def field(name, label, value="", kind="text", hint="", fill="off", needed=True):
            return (f'<p><label>{escape(label)}<br><input name="{name}" type="{kind}" value="{escape(value,True)}" placeholder="{escape(hint,True)}" autocomplete="{fill}" maxlength="1000"'
                    +(" required" if needed else "")+"></label></p>")
        rows = [f'<p><label>Redirect address, to enter at the provider<br><input value="{escape(origin+CALLBACK,True)}" readonly></label></p>']
        if not draft:
            rows.append(field("code","Code from the log (docker compose logs app)"))
        rows += [field("issuer","Address of the provider, also called issuer",v.get("ISSUER",""),"url","https://login.example.org/application/o/rooksaga/"),
                 field("client_id","Client ID",v.get("CLIENT_ID","")),
                 field("client_secret","Client secret","","password","Empty keeps the one from before" if v.get("CLIENT_SECRET") else "","new-password",not v.get("CLIENT_SECRET")),
                 field("admin_group","Group whose members administer Rooksaga",v.get("ADMIN_GROUP",""),hint="rooksaga-admins")]
        return door.paper(TITLE,text,f"""<p><a class="quiet" href="{STEPS}">How to do that, step by step</a></p><form method="post" action="{PROVIDER}">{"".join(rows)}<button>Check these values</button></form>
<p><br>The next step is a sign-in there, as a test. Nothing counts before it worked. Rooksaga never asks for a key that can change your access provider.</p>{back}""",status)

    def refused(why):
        return door.paper(TITLE,why,back)

    def stops(request):
        """What makes this way impossible here, or None."""
        if not here(request):
            return refused("This needs an address with https, because the provider sends people back to it and the client secret must not be read on the way. Put a reverse proxy in front of Rooksaga, or use the file with Caddy from the guide. Then open this page there.")
        return None

    @app.get(PROVIDER)
    def show_provider(request: Request):
        closed()
        draft = drafts.of(request.cookies.get(COOKIE))
        if draft and draft["done"]:
            return door.paper("It works",draft["done"],'<p id="said" role="status">Rooksaga starts again. This page opens it in a moment.</p><script src="/setup.js"></script>')
        if stop := stops(request):
            return stop
        if draft:
            return asks(request,draft,draft["says"] or "Correct what is wrong and check it again.")
        show()
        return asks(request,None,"Make an application for Rooksaga at your access provider, with the redirect address below. Then enter here what the provider shows.")

    @app.post(PROVIDER)
    async def enter(request: Request):
        closed()
        f = await form(request)
        if stop := stops(request):
            return stop
        draft = drafts.of(request.cookies.get(COOKIE))
        if not draft:
            try:
                await run_in_threadpool(opens,f.get("code",""))
            except HTTPException as exc:
                return asks(request,None,exc.detail,exc.status_code)
            draft = drafts.new()
        draft["until"] = time.monotonic()+LASTS
        was, values = draft["values"], {n:"" for n in FIELDS}
        values |= {"ORIGIN":here(request),**{n:f.get(n.lower(),"").strip() for n in ("ISSUER","CLIENT_ID","CLIENT_SECRET","ADMIN_GROUP")}}
        values["ISSUER"] = await own_name(values["ISSUER"])
        # A secret from before must not go to another provider or client.
        if not values["CLIENT_SECRET"] and all(values[n] == was.get(n) for n in ("ISSUER","CLIENT_ID")):
            values["CLIENT_SECRET"] = was.get("CLIENT_SECRET","")
        draft["values"] = values
        whole = values | {"TENANT":tenant()}
        fixed = next((n for n in FIELDS if "OIDC_"+n in settings.GIVEN and settings.value("OIDC_"+n) != values[n]),None)
        wrong = (f"OIDC_{fixed} stands in .env with another value, and .env counts first. Change it there, or take the line away." if fixed else
                 "Enter the group whose members administer Rooksaga." if not values["ADMIN_GROUP"] else
                 plain(next(iter(problems(whole)),"")) or plain(await provider_problem(values["ISSUER"]) or ""))
        if wrong:
            answer = asks(request,draft,wrong,422)
        else:
            to = await trials(app).begin(request,configuration(whole),("setup",draft["browser"]),lambda result:finish(draft,result),draft["browser"],LASTS)
            answer = door.paper("Now sign in there",f"Your access provider answers. Sign in there once, with an account in the group {values['ADMIN_GROUP']}.",
                f"""<a href="{escape(to,True)}">Sign in at {escape(urlsplit(values["ISSUER"]).hostname)}</a>
<p><br>If the provider shows an error instead, the client ID or the redirect address {escape(values["ORIGIN"]+CALLBACK)} is not the same there. Then come back and correct it.</p><p><a class="quiet" href="{PROVIDER}">Change the values</a></p>""")
        answer.set_cookie(COOKIE,draft["browser"],max_age=LASTS,path="/",secure=True,httponly=True,samesite="lax")
        return answer

    def finish(draft, result):
        """The person is back from the provider. Gives the page that goes on."""
        closed()
        group, draft["says"] = draft["values"]["ADMIN_GROUP"], ""
        if result.get("role") != "administrator":
            draft["says"] = plain(result["message"])
            if result.get("groups") is not None:
                draft["says"] = f"The sign-in works, but this account is not in the group {group}. "+("The provider names these groups: "+", ".join(result["groups"][:12])+"." if result["groups"] else "The provider names no group.")
            return PROVIDER
        try:
            with connect() as db:
                noted(db,tenant(),result["subject"])
                settings.choose(draft["values"])
        except (OSError,ValueError):
            draft["says"] = NOT_KEPT
            return PROVIDER
        draft["done"] = f"You signed in as {result['name']}, and you are in the group {group}. So you administer Rooksaga, and there is no account with a password."
        again()
        return PROVIDER
