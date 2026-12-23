"""Offline OIDC contract test. Uses synthetic accounts and a local test issuer."""
import os
import time
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock, patch

import httpx
import jwt
from authlib.integrations.starlette_client import StarletteOAuth2App
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

issuer = "https://login.example.org/application/o/gallery/"
origin = "https://gallery.example.org"
os.environ.update(AUTH_PLUGIN="oidc", OIDC_ISSUER=issuer, OIDC_ORIGIN=origin,
                  OIDC_GROUP="observers", OIDC_READER_GROUP="visitors", OIDC_ADMIN_GROUP="board",
                  OIDC_AGENT_GROUP="robots", APP_STORE_TENANT="club", OIDC_TENANT="club",
                  OIDC_CLIENT_ID="gallery", OIDC_CLIENT_SECRET="fixture")
os.environ.pop("ACCOUNTS", None)
from fastapi import FastAPI
from api import app, connect
from auth import install_auth
from sessions import COOKIE, digest

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
public.update(kid="demo", use="sig", alg="RS256")
meta = dict(issuer=issuer, authorization_endpoint=issuer+"authorize",
            token_endpoint=issuer+"token", jwks_uri=issuer+"keys",
            end_session_endpoint=issuer+"end-session/",
            id_token_signing_alg_values_supported=["RS256"])
claims = {}


async def respond(self, request, **kwargs):
    url = str(request.url)
    if url == issuer+".well-known/openid-configuration":
        data = meta
    elif url == issuer+"keys":
        data = {"keys": [public]}
    elif url == issuer+"token":
        assert "code_verifier" in parse_qs(request.content.decode())
        data = dict(access_token="example", token_type="Bearer",
                    id_token=jwt.encode(claims, key, algorithm="RS256", headers={"kid":"demo"}))
    else:
        raise AssertionError("Unexpected provider endpoint")
    return httpx.Response(200, json=data, request=request)


with patch.object(httpx.AsyncClient, "send", respond), TestClient(
        app, base_url=origin, follow_redirects=False) as client:
    def sign_in(**overrides):
        login = client.get("/auth/login")
        params = parse_qs(urlsplit(login.headers["location"]).query)
        assert params["redirect_uri"] == [origin+"/auth/callback"]
        assert params["code_challenge_method"] == ["S256"]
        now = int(time.time())
        claims.clear()
        claims.update(iss=issuer, sub="123", aud="gallery", preferred_username="Sky",
                      groups=["observers"], nonce=params["nonce"][0], iat=now, exp=now+300)
        claims.update(overrides)
        return client.get("/auth/callback", params={"state":params["state"][0], "code":"test"})

    assert client.get("/").status_code == 303
    assert client.get("/auth/me", headers={"X-Authentik-Username":"sky"},
                      auth=("guide","guide"*6)).status_code == 401
    assert client.get("/auth/callback?code=missing&state=unknown").status_code == 401
    # A person gets a page that says what to do. A program gets the same answer as before.
    page = client.get("/auth/callback?code=missing&state=unknown",headers={"Accept":"text/html"})
    assert page.status_code == 401 and "Signing in did not work" in page.text and "<script" not in page.text and "/look.css" not in page.text
    assert client.get("/auth/callback?code=missing&state=unknown").json()["detail"].startswith("Sign-in failed")
    assert sign_in(groups=[]).status_code == 403
    assert sign_in(aud="other").status_code == 401
    assert sign_in(nonce="other").status_code == 401
    assert sign_in().status_code == 303
    me = client.get("/auth/me").json()
    assert time.time() < me.pop("until") <= time.time() + 900
    person = me.pop("person")
    assert person["state"] == "linked" and person["name"] == "Sky", person
    assert me == dict(mode="oidc", name="Sky", subject=issuer+"#123", role="reviewer", people=False)
    catalog = client.get("/apps").json()
    providers = {a["id"]: a["enabled"] for a in catalog["apps"] if a.get("managed")}
    assert providers == {"basic": False, "oidc": True}
    assert not catalog["manager"]
    headers = {"X-Rooksaga":"1"}
    assert client.post("/collections", headers=headers, json=dict(
        source="Sky club", batch="demo", rows=[dict(service_id="7",name="Gallery")])).is_success
    oid = client.get("/observations").json()[0]["id"]
    client.post(f"/observations/{oid}/reviews", headers=headers, json=dict(
        answer="Ask the club", proposal="Club", confirmed=True)).raise_for_status()
    assert client.get("/observations").json()[0]["reviews"][-1]["reviewer"] == issuer+"#123"
    assert client.post("/auth/logout").status_code == 403
    stolen = client.cookies.get("__Host-rooksaga-session")
    assert len(stolen) >= 40
    assert client.post("/auth/logout", headers=headers).json() == dict(
        signed_out=True, provider=issuer+"end-session/?client_id=gallery")
    assert client.get("/auth/me").status_code == 401
    # A copy of the cookie from before the sign-out is worthless.
    client.cookies.set("__Host-rooksaga-session", stolen, domain="gallery.example.org", path="/")
    assert client.get("/auth/me").status_code == 401
    client.cookies.clear()
    # Without a safe address at the provider the application still signs out.
    for reply in (dict(return_value={}), dict(return_value={"end_session_endpoint":"http://login.example.org/"}),
                  dict(side_effect=httpx.ConnectError("down"))):
        assert sign_in().status_code == 303
        with patch.object(StarletteOAuth2App, "load_server_metadata", AsyncMock(**reply)):
            assert client.post("/auth/logout", headers=headers).json() == dict(signed_out=True, provider=None)
        assert client.get("/auth/me").status_code == 401

    # Groups decide. The highest role applies, but the agent group always restricts.
    for groups, expected in [(["visitors"], "reader"), (["visitors","observers"], "reviewer"),
                             (["board","visitors"], "administrator"), (["board","robots"], "agent")]:
        assert sign_in(groups=groups).status_code == 303
        assert client.get("/auth/me").json()["role"] == expected
        writes = client.post("/collections", headers=headers, json=dict(
            source="Sky club", batch=expected, rows=[dict(service_id="7",name="Gallery")]))
        assert writes.status_code == (200 if expected in ("reviewer","administrator") else 403)
        assert client.get("/auth/me").json()["person"] == (None if expected == "agent" else person)
        if expected != "agent":
            assert client.get("/apps").json()["manager"] is (expected == "administrator")
        else:
            assert client.get("/graph").status_code == 403
    for groups in (None, "board", {"board":True}, ["board",7], [], ["Board"], ["other"]):
        assert sign_in(groups=groups).status_code == 403, groups
        assert client.get("/auth/me").status_code == 401
    # A session ends with the ID token or after 15 minutes, whichever is first. Then the groups count again.
    for lifetime, seconds in ((300, 301), (3600, 901)):
        now = int(time.time())
        assert sign_in(groups=["board"], exp=now+lifetime).status_code == 303
        with patch("oidc_plugin.time.time", return_value=now+seconds-10):
            assert client.get("/auth/me").json()["role"] == "administrator"
        with patch("oidc_plugin.time.time", return_value=now+seconds+1):
            assert client.get("/auth/me").status_code == 401
        assert sign_in(groups=["visitors"]).status_code == 303
        assert client.get("/auth/me").json()["role"] == "reader"
    # The own page names the provider that is connected, and ends the own other sessions only.
    assert sign_in(groups=["visitors"]).status_code == 303
    first = client.cookies.get(COOKIE)
    client.cookies.clear()
    assert sign_in(groups=["visitors"], sub="300", preferred_username="Rain").status_code == 303
    client.cookies.clear()
    assert sign_in(groups=["visitors"]).status_code == 303
    page = client.get("/me").json()
    assert page["provider"] == "login.example.org" and page["account"] == "Sky" and page["from_sign_in"] and page["access"] == []
    assert [s["you"] for s in page["sessions"]] == [True] + [False]*(len(page["sessions"])-1) and len(page["sessions"]) >= 2
    assert first not in str(page) and digest(first) not in str(page)
    assert client.post("/me/sessions/end").status_code == 403
    assert client.post("/me/sessions/end", headers=headers, json={}).json()["ended"] >= 1
    assert [s["you"] for s in client.get("/me").json()["sessions"]] == [True]
    with connect() as db:
        assert db.execute("SELECT 1 FROM login_session WHERE subject=%s", (issuer+"#300",)).fetchone()
        db.execute("DELETE FROM login_session WHERE subject=%s", (issuer+"#300",))
    # Sessions live in the database. A restart keeps them, changed settings do not.
    def restarted():
        fresh = FastAPI()
        install_auth(fresh, connect)
        with TestClient(fresh, base_url=origin, follow_redirects=False) as other:
            other.cookies.set(COOKIE, client.cookies.get(COOKIE), domain="gallery.example.org", path="/")
            return other.get("/auth/me")

    assert sign_in(groups=["board"]).status_code == 303
    assert restarted().json()["role"] == "administrator"
    with patch.dict(os.environ, OIDC_ADMIN_GROUP="committee"):
        assert restarted().status_code == 401
    browser = client.cookies.get(COOKIE)
    with connect() as db:
        rows = db.execute("SELECT * FROM login_session WHERE key_hash=%s", (digest(browser),)).fetchall()
        assert len(rows) == 1 and browser not in str(rows)
        # The same person in another organization must not be touched below.
        db.execute("""INSERT INTO login_session(key_hash,tenant,subject,display_name,role,settings,expires_at)
                      VALUES (%s,'garden',%s,'Sky','reader','x',now()+interval '5 minutes')
                      ON CONFLICT DO NOTHING""", ("0"*64, issuer+"#200"))
    # What the database holds is not a key.
    with TestClient(app, base_url=origin, follow_redirects=False) as thief:
        for value in (digest(browser), "x"*5000, ""):
            thief.cookies.set(COOKIE, value, domain="gallery.example.org", path="/")
            assert thief.get("/auth/me").status_code == 401
    # Renewing replaces the session. Starting to sign in does not end it.
    assert client.get("/auth/login").status_code == 302 and client.get("/auth/me").is_success
    renewed = sign_in(groups=["board"])
    assert renewed.status_code == 303, renewed.text
    assert client.cookies.get(COOKIE) != browser
    with connect() as db:
        assert not db.execute("SELECT 1 FROM login_session WHERE key_hash=%s", (digest(browser),)).fetchone()

    # An administrator sees who is signed in and can end it.
    chair = client.cookies.get(COOKIE)
    client.cookies.clear()
    assert sign_in(groups=["visitors"], sub="200", preferred_username="Rain").status_code == 303
    visitor = client.cookies.get(COOKIE)
    assert client.get("/auth/sessions").status_code == 403
    assert client.post("/auth/sessions/end", headers=headers, json=dict(subject=issuer+"#123")).status_code == 403
    def as_person(cookie):
        client.cookies.clear()
        client.cookies.set(COOKIE, cookie, domain="gallery.example.org", path="/")
    as_person(chair)
    listed = {p["subject"]: p for p in client.get("/auth/sessions").json()}
    assert listed[issuer+"#123"]["you"] and not listed[issuer+"#200"]["you"] and listed[issuer+"#200"]["sessions"] == 1
    assert client.post("/auth/sessions/end", headers=headers, json=dict(subject=issuer+"#200")).json() == dict(ended=1)
    assert client.get("/auth/me").is_success
    as_person(visitor)
    assert client.get("/auth/me").status_code == 401
    with connect() as db:
        assert db.execute("SELECT 1 FROM login_session WHERE tenant='garden'").fetchone()
        assert db.execute("SELECT actor FROM integration_event WHERE app_id='sessions' ORDER BY id DESC").fetchone()["actor"] == issuer+"#123"
        db.execute("DELETE FROM login_session WHERE tenant='garden'")
    client.cookies.clear()
    # The account named in the server settings can always return, without any group.
    with patch.dict(os.environ, APP_STORE_ADMIN="oidc:"+issuer+"#123"):
        assert sign_in(groups=[]).status_code == 303
        assert client.get("/apps").json()["manager"]
        assert sign_in(groups=[], sub="124").status_code == 403

from oidc_plugin import role_groups
clean = {"OIDC_"+k: "" for k in ("GROUP","READER_GROUP","REVIEWER_GROUP","ADMIN_GROUP","AGENT_GROUP")}
with patch.dict(os.environ, dict(clean, OIDC_GROUP="observers")):
    assert role_groups() == {"reviewer":"observers"}
for wrong in ({}, dict(OIDC_GROUP="a", OIDC_REVIEWER_GROUP="b"), dict(OIDC_READER_GROUP="a", OIDC_ADMIN_GROUP="a")):
    with patch.dict(os.environ, dict(clean, **wrong)):
        try:
            role_groups()
        except RuntimeError:
            continue
        raise AssertionError(wrong)
print("PASS provider groups grant roles")
