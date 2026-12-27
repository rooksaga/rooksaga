"""What a person sees when signing in does not work. Programs still get the same answer as JSON.

Nobody is signed in here, so the page carries its few styles itself and loads nothing."""
import re
from html import escape
from pathlib import Path

from fastapi import HTTPException
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import HTMLResponse

LOGO = re.search(r'<div class="brand">(<svg.*?</svg>)', (Path(__file__).parent / "dashboard.html").read_text(), re.S)[1]
SAYS = {
    401: ("Signing in did not work", "This can happen when the sign-in page stood open for a long time. Start again.", "Sign in again"),
    403: ("You cannot open Rooksaga yet", "Your sign-in worked, but your account is in no group that may open Rooksaga. Ask the person who runs it to add you, then try again.", "Try again"),
    503: ("The sign-in service does not answer", "Rooksaga is running, but the service that checks who you are cannot be reached. Try again in a minute.", "Try again"),
}
NOBODY = ("Nobody can sign in, because this installation has no sign-in yet. The person who runs the server "
          "can open emergency access with the command: bash emergency.sh. RESTORE.md has the steps.")
PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>@title@ · Rooksaga</title>
<style>
:root{color-scheme:light dark}body{margin:0;padding:12vh 24px 40px;background:light-dark(#fff,#1c1a2e);color:light-dark(#1c1a2e,#f4f0f6);font:16px/1.55 system-ui,sans-serif}
main{max-width:480px;margin:auto}svg{width:56px;height:54px}.rook{fill:light-dark(#1c1a2e,#f3b3a6)}.bill{fill:light-dark(#b7aecb,#fff)}
h1{margin:24px 0 10px;font-size:30px;line-height:1.2;letter-spacing:-.02em}p{margin:0 0 26px;color:light-dark(#5a5570,#bdb5cd)}
input,select{box-sizing:border-box;width:100%;min-height:44px;margin-top:6px;padding:8px 14px;border:1.5px solid light-dark(#8b84a5,#6d6590);border-radius:10px;background:transparent;color:inherit;font:inherit}label{font-weight:600}button{border:0;cursor:pointer;font:inherit}
a,button{display:inline-block;padding:10px 18px;border-radius:10px;background:light-dark(#00666b,#6fdccf);color:light-dark(#fff,#1c1a2e);font-weight:600;text-decoration:none}.way{display:block;margin:0 0 14px;padding:16px 18px;border:1.5px solid light-dark(#8b84a5,#6d6590);background:transparent;color:inherit;font-weight:400}#said{margin-top:18px}.quiet{padding:10px 0;background:none;color:inherit;font-weight:400;text-decoration:underline}.way strong{display:block;font-size:18px}.way:hover{border-color:light-dark(#00666b,#6fdccf)}
a:focus-visible,button:focus-visible{outline:3px solid light-dark(#0f8f86,#f4f0f6);outline-offset:3px}
</style>
</head>
<body><main>@logo@<h1>@title@</h1><p>@text@</p><a href="/auth/login">@again@</a></main></body>
</html>
"""


def door(status):
    title, text, again = SAYS[status]
    page = PAGE
    for name, value in dict(title=title,text=text,again=again,logo=LOGO).items():
        page = page.replace(f"@{name}@",value)
    return page


def paper(title, text, inside, status=200):
    """A page for somebody who is not signed in. `inside` is ready HTML."""
    page = PAGE.replace('<a href="/auth/login">@again@</a>',inside)
    # What a person typed comes last, so it can never stand for one of the marks.
    head, rest = page.split("@logo@")
    head, rest = head.replace("@title@",escape(title)), rest.replace("<h1>@title@</h1><p>@text@</p>",f"<h1>{escape(title)}</h1><p>{escape(text)}</p>",1)
    return HTMLResponse(head+LOGO+rest,status,headers={"Cache-Control":"no-store"})


def choice(title, text, ways):
    """Ways to go on, all of the same size. Each is its address, its name and what it means."""
    return paper(title,text,"".join(f'<a class="way" href="{to}"><strong>{escape(name)}</strong>{escape(says)}</a>' for to,name,says in ways))


def sheet(title, text, action, fields, press, status=200, below=""):
    """A page with a form. A field is its name, label, kind, value and what the browser may fill in."""
    rows = "".join(f'<p><label>{escape(label)}<br><input name="{name}" type="{kind}" value="{escape(value,True)}" autocomplete="{fill}" maxlength="200" required></label></p>'
                   for name,label,kind,value,fill in fields)
    form = f'<form method="post" action="{action}">{rows}<button>{escape(press)}</button></form>'
    return paper(title,text,form+(f"<p><br>{escape(below)}</p>" if below else ""),status)


def register_door(app):
    @app.exception_handler(HTTPException)
    async def problem(request, exc):
        # Only the addresses a browser opens to sign in. The status stays what it was.
        if (request.method == "GET" and request.url.path in ("/","/auth/login") and exc.detail == NOBODY and "text/html" in request.headers.get("accept","")):
            return paper("Nobody can sign in yet",exc.detail,'<a href="/emergency">Emergency access</a>',exc.status_code)
        if (request.method == "GET" and request.url.path in ("/auth/login","/auth/callback") and exc.status_code in SAYS
                and "text/html" in request.headers.get("accept","")):
            return HTMLResponse(door(exc.status_code),exc.status_code,headers=exc.headers)
        return await http_exception_handler(request,exc)
