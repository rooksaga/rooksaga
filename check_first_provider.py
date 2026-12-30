"""An invented garden club chooses its access provider on the first page, and another one changes to it later. Offline test issuer.
Nothing counts before a sign-in there worked, and no private value comes back."""
import io
import json
import os
import re
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

private, tenant = tempfile.TemporaryDirectory(), uuid4().hex
for name in [n for n in os.environ if n.startswith("OIDC_") or n in ("ACCOUNTS","AUTH_PLUGIN","APP_STORE_ADMIN")]:
    del os.environ[name]
os.environ.update(NODE64_PRIVATE_DIR=private.name,APP_STORE_TENANT=tenant,ROOKSAGA_SETTINGS="kept")
from fastapi import FastAPI
from fastapi.testclient import TestClient

log = io.StringIO()
with redirect_stdout(log):
    from api import app, connect
import bring_back
import first_page
import first_provider
import people
import settings
from auth import install_auth

ISSUER, SAFE, H = "https://login.example.org/application/o/club/", "https://club.example.org", {"X-Rooksaga":"1"}
SECRET, OTHER, PASSWORD = "s3cret-of-the-club", "another-s3cret", "seven quiet beehives"
key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(),as_dict=True) | dict(kid="club",use="sig",alg="RS256")
meta = dict(issuer=ISSUER,authorization_endpoint=ISSUER+"authorize",token_endpoint=ISSUER+"token",jwks_uri=ISSUER+"keys",id_token_signing_alg_values_supported=["RS256"])
provider = dict(claims=None,down=False)


async def respond(self, request, **kwargs):
    url = str(request.url)
    if provider["down"] or not url.startswith(ISSUER.rstrip("/")):
        raise httpx.ConnectError("offline",request=request)
    if url.endswith("openid-configuration"):
        return httpx.Response(200,json=meta,request=request)
    if url == ISSUER+"keys":
        return httpx.Response(200,json={"keys":[public]},request=request)
    import base64
    # The client signs its question on the way out, and this stands in for that way.
    request = next(kwargs["auth"].auth_flow(request))
    sent = base64.b64decode(request.headers["authorization"].split()[1]).decode()
    if sent != "club:"+SECRET:
        return httpx.Response(401,json={"error":"invalid_client"},request=request)
    signed = jwt.encode(provider["claims"],key,algorithm="RS256",headers={"kid":"club"})
    return httpx.Response(200,request=request,json=dict(access_token="acc3ss",token_type="Bearer",id_token=signed))


answers, left = [], []


def browser(of=app, at=SAFE):
    return TestClient(of,base_url=at,follow_redirects=False,headers={"origin":at})


def rows(sql, *values):
    with connect() as db:
        return db.execute(sql,values).fetchall()


def kept():
    return settings.before()


def comes_back(b, address, groups, sub="7", name="Sky Miller"):
    """What the provider does after a sign-in there."""
    q = parse_qs(urlsplit(address).query); assert q["redirect_uri"] == [SAFE+"/auth/callback"] and address.startswith(ISSUER+"authorize")
    now = int(time.time())
    provider["claims"] = {k:v for k,v in dict(iss=ISSUER,sub=sub,aud="club",preferred_username=name,groups=groups,nonce=q["nonce"][0],iat=now,exp=now+300).items() if v is not None}
    return b.get("/auth/callback",params=dict(state=q["state"][0],code="c0de"))


values = dict(issuer=ISSUER,client_id="club",client_secret=SECRET,admin_group="board")
code = re.search(r"code: (\S{14})\n",log.getvalue())[1]
again = patch.object(first_provider,"again",lambda:left.append(1))
with patch.object(httpx.AsyncClient,"send",respond), again:
    one = browser()

    def enter(b=one, status=200, **changed):
        r = b.post("/setup/provider",data=values | changed); assert r.status_code == status, (r.status_code,re.sub("<style>.*</style>","",r.text,flags=re.S)[-900:])
        answers.append(r.text)
        return r.text
    # The third way stands beside the other two. Without encryption there is no form, only the reason.
    ways = one.get("/setup").text; assert ways.count('class="way"') == 3 and 'href="/setup/provider"' in ways
    plain = browser(at="http://192.0.2.7:8080"); assert "<form" not in plain.get("/setup/provider").text and "https" in plain.get("/setup/provider").text and "<form" not in plain.post("/setup/provider",data=values | dict(code=code)).text
    page = one.get("/setup/provider").text; assert SAFE+"/auth/callback" in page and 'name="code"' in page and code not in page
    # A proxy in front names the address that the person sees.
    behind = TestClient(app,base_url="http://192.0.2.7:8080",headers={"x-forwarded-proto":"https","x-forwarded-host":"club.example.org"}); assert SAFE+"/auth/callback" in behind.get("/setup/provider").text
    # Only the code from the log opens it, and another website cannot send the form.
    said = enter(status=403,code="AAAA-BBBB-CCCC"); assert "not right" in said, re.sub("<style>.*</style>|<svg.*</svg>","",said,flags=re.S)[-1500:]
    r = one.post("/setup/provider",data=values | dict(code=code),headers={"sec-fetch-site":"cross-site"}); assert r.status_code == 403, r.status_code
    # Each mistake has its own message. The secret never comes back, and the code is asked only once.
    for change, words in ((dict(issuer="http://login.example.org/"),"Expected HTTPS for the address of the provider"),(dict(issuer="https://nowhere.example.org/"),"cannot be reached"),(dict(admin_group=" "),"Enter the group"),(dict(client_id=""),"Missing the client ID")):
        said = enter(status=422,**{"code":code} | change); assert words in said and SECRET not in said and "OIDC_" not in said, (change,re.sub("<style>.*</style>","",said,flags=re.S)[-900:])
        assert 'name="code"' not in said
    provider["down"] = True; assert "cannot be reached" in enter(status=422); provider["down"] = False
    # A secret from before does not go to another client. The address may lack its last sign, or be the one of the settings.
    assert "Missing the client secret" in enter(status=422,client_id="other",client_secret="")
    for address in (ISSUER.rstrip("/"),ISSUER+".well-known/openid-configuration"):
        assert "Sign in at login.example.org" in enter(issuer=address)

    def goes(**changed):
        return re.search(r'<a href="([^"]+authorize[^"]+)"',enter(**changed))[1].replace("&amp;","&")
    # A wrong secret shows only after the sign-in. So do a missing group and a list that never came. Nothing is switched.
    for change, groups, words in ((dict(client_secret=OTHER),["board"],"did not accept the client ID or the client secret"),({},["bees","<b>"],"not in the group board. The provider names these groups: bees, &lt;b&gt;"),({},[],"names no group"),({},None,"sent no groups")):
        back = comes_back(one,goes(**change),groups); assert back.status_code == 303 and back.headers["location"] == "/setup/provider"
        said = one.get("/setup/provider").text; answers.append(said); assert words in said and "<form" in said, (words,re.sub("<style>.*</style>","",said,flags=re.S)[250:1100])
        assert not kept() and not left and not rows("SELECT 1 FROM local_account WHERE tenant=%s",tenant) and one.get("/setup").status_code == 200
    # Another browser cannot finish it, and an address does not work twice.
    address = goes(); two = browser(); assert comes_back(two,address,["board"]).status_code == 400 and not kept()
    assert comes_back(one,address,["board"]).status_code == 303 and comes_back(one,address,["board"]).status_code == 400
    # It worked: kept, no account with a password, and the program starts again.
    done = one.get("/setup/provider").text; answers.append(done); assert "It works" in done and "Sky Miller" in done and '<script src="/setup.js">' in done and len(left) == 1
    now = kept(); assert now["AUTH_PLUGIN"] == "oidc" and (now["OIDC_ISSUER"],now["OIDC_ORIGIN"],now["OIDC_CLIENT_SECRET"],now["OIDC_ADMIN_GROUP"]) == (ISSUER,SAFE,SECRET,"board") and now["APP_STORE_TENANT"] == tenant
    assert not rows("SELECT 1 FROM local_account WHERE tenant=%s",tenant) and SECRET not in log.getvalue() and SECRET.encode() not in b"".join(p.read_bytes() for p in Path(private.name).iterdir() if os.path.exists("/var/lib/rooksaga-key/main"))
    # That alone is no use of the installation, so the way to a backup is still open.
    class Empty:
        execute = lambda self,*a:self
        fetchall = lambda self:[]
    assert not bring_back.in_use(Empty()); (extra := Path(private.name)/"key-of-an-app").write_text("x"); assert bring_back.in_use(Empty()); extra.unlink()
    assert settings.chosen()["AUTH_PLUGIN"] == "oidc" and set(settings.chosen()) <= {"AUTH_PLUGIN",*(k for k in now if k.startswith("OIDC_"))}

    # The next start: people sign in there, whoever is in the group administers, and the setup with the code is gone.
    env = dict(os.environ)
    for name in ("AUTH_PLUGIN","APP_STORE_ADMIN",*(n for n in env if n.startswith("OIDC_"))): os.environ.pop(name,None)
    settings.GIVEN.clear(); settings.fill(); assert os.environ["AUTH_PLUGIN"] == "oidc" and os.environ["OIDC_TENANT"] == tenant
    from first_page import register_first_page
    said = io.StringIO()
    with redirect_stdout(said):
        later = FastAPI(); identity = install_auth(later,connect); page = register_first_page(later,identity,connect)
    assert "code" not in said.getvalue()
    b = browser(later); assert b.get("/setup/provider").status_code == b.get("/nothing").status_code == 404 and b.get("/setup").status_code == 401
    b.headers.pop("origin")
    assert comes_back(b,b.get("/auth/login").headers["location"],["board"]).headers["location"] == "/"
    with patch.object(bring_back,"in_use",lambda db:False):
        first_page.first.used = False
        me = b.get("/auth/me").json(); assert (me["role"],me["person"],me["mode"]) == ("administrator",None,"oidc") and "place" in b.get("/setup/new").text
    first_page.first.used = True
    other = browser(later); other.headers.pop("origin"); assert comes_back(other,other.get("/auth/login").headers["location"],["bees"],sub="8").status_code == 403
    os.environ.clear(); os.environ.update(env)
    # What stands in .env counts first. Then the page does not offer what it cannot do.
    with patch.object(settings,"GIVEN",{"AUTH_PLUGIN"}):
        fixed = FastAPI()
        with redirect_stdout(io.StringIO()): install_auth(fixed,connect)
        assert browser(fixed).get("/setup/provider").status_code == 404 and browser(fixed).get("/setup").text.count('class="way"') == 2
    with patch.object(settings,"GIVEN",{"OIDC_CLIENT_ID"}), patch.dict(os.environ,OIDC_CLIENT_ID="garden"):
        assert "OIDC_CLIENT_ID stands in .env" in enter(b=(three := browser()),status=422,code=code) and three.cookies

    # Later: somebody began with a password. Nothing of the provider counts until the test worked with the right group.
    (Path(private.name)/settings.NAME).unlink(); left.clear()
    r = one.post("/setup",data=dict(code=code,place="Garden club",name="Sky",password=PASSWORD,again=PASSWORD)); assert r.status_code == 303
    assert one.get("/setup/provider").status_code == one.post("/setup/provider",data=values).status_code == 404, "with an account the setup is gone"
    me = one.get("/auth/me").json()["person"]; post = lambda path,body={},b=one:b.post(path,json=body,headers=H)
    whole = {n:"" for n in ("reader_group","reviewer_group","editor_group","agent_group")} | values | dict(origin=SAFE)
    assert post("/auth/check/switch").status_code == 409 and post("/auth/check/settings",whole).is_success
    test = lambda groups,sub="7":comes_back(one,post("/auth/check/sign-in").json()["url"],groups,sub).headers["location"] == "/#sign-in-check" and one.get("/auth/check").json()
    assert not test(["bees"])["can_switch"] and post("/auth/check/switch").status_code == 409 and not kept()
    assert test(["board"])["can_switch"] and post("/auth/check/settings",whole | dict(admin_group="bees")).is_success and post("/auth/check/switch").status_code == 409, "a test counts only for these settings"
    assert post("/auth/check/settings",whole).is_success and test(["board"])["can_switch"]
    assert TestClient(app,base_url=SAFE).post("/auth/check/switch",json={},headers=H).status_code == 401 and one.post("/auth/check/switch",json={}).status_code == 403
    # If the server cannot keep it, everything stays as it was.
    with patch.object(settings,"keep",side_effect=OSError("full")):
        r = post("/auth/check/switch"); assert r.status_code == 503 and "nothing changed" in r.json()["detail"] and one.get("/auth/me").is_success and not left
    r = post("/auth/check/switch"); assert r.is_success and len(left) == 1 and kept()["AUTH_PLUGIN"] == "oidc" and "OIDC_CLIENT_SECRET" not in kept(), r.text
    assert not rows("SELECT 1 FROM local_account WHERE tenant=%s",tenant) and one.get("/auth/me").status_code == 401
    with connect() as db:
        link = people.links(db,tenant)[ISSUER+"#7"]; assert (link["state"],str(link["person"])) == ("linked",me["id"]), "the same person as before"
assert all(s not in "".join(answers)+log.getvalue() for s in (SECRET,OTHER,PASSWORD,"acc3ss"))
print("PASS an access provider counts only after a sign-in that worked, on the first page and later")
