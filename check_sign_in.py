"""Check the OpenID Connect setup while Basic stays active. Offline test issuer."""
import io
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from authlib.integrations.starlette_client import StarletteOAuth2App
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

issuer = "https://login.example.org/application/o/gallery/"
origin = "https://gallery.example.org"
token, secret, code = "t0ken-" * 6, "s3cret-fixture", "c0de-fixture"
private = tempfile.TemporaryDirectory()
os.environ.update(
    NODE64_PRIVATE_DIR=private.name,
    AUTH_PLUGIN="basic", APP_STORE_TENANT="club", APP_STORE_ADMIN="basic:guide",
    ACCOUNTS=json.dumps({n: dict(tenant="club", token=token, role=r) for n, r in
                         dict(guide="administrator", second="administrator", helper="reviewer").items()}),
    OIDC_ISSUER=issuer, OIDC_ORIGIN=origin, OIDC_CLIENT_ID="gallery", OIDC_CLIENT_SECRET=secret,
    OIDC_TENANT="club", OIDC_GROUP="", OIDC_READER_GROUP="visitors", OIDC_REVIEWER_GROUP="observers",
    OIDC_EDITOR_GROUP="", OIDC_ADMIN_GROUP="board", OIDC_AGENT_GROUP="")
from api import app

log = io.StringIO()
logging.basicConfig(stream=log, level=logging.DEBUG, force=True)
key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
public.update(kid="demo", use="sig", alg="RS256")
good = dict(issuer=issuer, authorization_endpoint=issuer+"authorize", token_endpoint=issuer+"token",
            jwks_uri=issuer+"keys", id_token_signing_alg_values_supported=["RS256"])
provider = {}
seen = []


def reset():
    provider.clear()
    provider.update(meta=good, status=200, keys=[public], down=None, token=None, signer=key)


async def respond(self, request, **kwargs):
    url = str(request.url)
    if provider["down"]:
        raise provider["down"]("offline", request=request)
    if url.endswith("openid-configuration"):
        return httpx.Response(provider["status"], json=provider["meta"], request=request)
    if url == issuer+"keys":
        return httpx.Response(200, json={"keys": provider["keys"]}, request=request)
    assert url == issuer+"token", url
    if provider["token"]:
        return httpx.Response(400, json={"error": provider["token"]}, request=request)
    signed = jwt.encode(provider["claims"], provider["signer"], algorithm="RS256", headers={"kid": "demo"})
    seen.append(signed)
    return httpx.Response(200, request=request, json=dict(access_token="acc3ss-fixture", token_type="Bearer", id_token=signed))


headers = {"X-Rooksaga": "1"}
answers = []
with patch.object(httpx.AsyncClient, "send", respond), TestClient(
        app, base_url=origin, follow_redirects=False) as client:
    client.auth = ("guide", token)

    def working():
        """The current login still works and stays the only one."""
        me = client.get("/auth/me")
        found = me.json()
        assert found.pop("person")["name"] == "guide"
        # The wrong passwords below are many at once, and an administrator is told (check_refused.py).
        found.pop("refused",None)
        assert found == dict(mode="basic", name="guide", subject="guide", role="administrator", until=None, people=True)
        assert client.get("/auth/me", auth=("guide", "wrong")).status_code == 401
        assert client.get("/auth/login").status_code == 404

    def check():
        response = client.post("/auth/check", headers=headers, json={})
        assert response.status_code == 200
        answers.append(response.text)
        working()
        return response.json()

    def start(status=200):
        response = client.post("/auth/check/sign-in", headers=headers, json={})
        assert response.status_code == status, response.text
        answers.append(response.text)
        return response

    def sign_in(**overrides):
        query = parse_qs(urlsplit(start().json()["url"]).query)
        assert query["redirect_uri"] == [origin+"/auth/callback"] and query["code_challenge_method"] == ["S256"]
        now = int(time.time())
        provider["claims"] = {k: v for k, v in dict(dict(
            iss=issuer, sub="123", aud="gallery", preferred_username="Sky", groups=["observers"],
            nonce=query["nonce"][0], iat=now, exp=now+300), **overrides).items() if v is not None}
        back = client.get("/auth/callback", params=dict(state=query["state"][0], code=code), auth=None)
        assert back.status_code == 303 and back.headers["location"] == "/#sign-in-check"
        answers.append(back.text + str(back.headers))
        # The same address never works twice.
        assert client.get("/auth/callback", params=dict(state=query["state"][0], code=code)).status_code == 400
        working()
        return client.get("/auth/check").json()["result"]

    reset()
    ready = check()
    assert ready["callback"] == origin+"/auth/callback" and ready["problems"] == []
    assert ready["provider"]["ok"] and ready["can_sign_in"] and ready["result"] is None

    # Each mistake has its own message.
    messages = []
    for change, words in [
        (dict(down=httpx.ConnectError), "cannot be reached"),
        (dict(down=httpx.ReadTimeout), "in time"),
        (dict(status=404), "HTTP 404"),
        (dict(status=502), "problem of its own"),
        (dict(meta=["text"]), "not readable"),
        (dict(meta=dict(good, issuer=issuer.rstrip("/"))), "issuer does not match"),
        (dict(meta=dict(good, token_endpoint="http://login.example.org/token")), "token_endpoint does not use HTTPS"),
        (dict(keys=[]), "no signing key"),
    ]:
        reset()
        provider.update(change)
        answer = check()
        assert not answer["provider"]["ok"] and not answer["can_sign_in"]
        assert words in answer["provider"]["message"], answer
        assert start(502).json()["detail"] == answer["provider"]["message"]
        messages.append(answer["provider"]["message"])
    assert len(set(messages)) == len(messages)
    reset()
    for name, value, words in [
        ("OIDC_ISSUER", "", "Missing OIDC_ISSUER"), ("OIDC_ISSUER", "http://login.example.org/", "HTTPS"),
        ("OIDC_ORIGIN", origin+"/club", "without a path"), ("OIDC_CLIENT_SECRET", "", "Missing OIDC_CLIENT_SECRET"),
        ("OIDC_READER_GROUP", "board", "different group"), ("OIDC_TENANT", "garden", "differ"),
    ]:
        with patch.dict(os.environ, {name: value}):
            answer = check()
            assert len(answer["problems"]) == 1 and words in answer["problems"][0], answer
            assert not answer["can_sign_in"]
            assert words in start(409).json()["detail"]
    print("PASS each wrong setting and provider fault has its own message")

    result = sign_in()
    assert result["ok"] and result["role"] == "reviewer" and result["groups"] == ["observers"]
    assert result["subject"] == issuer+"#123" and result["binding"] == "APP_STORE_ADMIN=oidc:"+issuer+"#123"
    assert not result["bound"]
    messages = [sign_in(groups=g)["message"] for g in (None, "board", ["other"])]
    assert ["sent no groups" in messages[0], "not a list" in messages[1], "none of the configured" in messages[2]] == [True]*3
    for overrides in (dict(aud="other"), dict(nonce="other"), dict(iss="https://other.example.org/"),
                      dict(exp=int(time.time())-900), dict(sub="")):
        failed = sign_in(**overrides)
        assert failed == dict(ok=False, message=failed["message"]) and "could not be verified" in failed["message"], failed
    provider["signer"] = other
    assert "could not be verified" in sign_in()["message"]
    reset()
    for error, words in dict(invalid_client="OIDC_CLIENT_SECRET", invalid_grant="redirect address").items():
        provider["token"] = error
        assert words in sign_in()["message"]
    reset()
    for error, words in {"access_denied": "(access_denied)", "<b>x</b>": "(unknown reason)"}.items():
        state = parse_qs(urlsplit(start().json()["url"]).query)["state"][0]
        assert client.get("/auth/callback", params=dict(state=state, error=error)).status_code == 303
        assert words in client.get("/auth/check").json()["result"]["message"]
    print("PASS a test sign-in explains what arrived")

    # Only the browser that started a test can finish it. Only its owner sees the result.
    state = parse_qs(urlsplit(start().json()["url"]).query)["state"][0]
    cookie = client.cookies.get("__Host-rooksaga-check")
    client.cookies.clear()
    assert client.get("/auth/callback", params=dict(state=state, code=code)).status_code == 400
    client.cookies.set("__Host-rooksaga-check", "guess")
    assert client.get("/auth/callback", params=dict(state=state, code=code)).status_code == 400
    client.cookies.clear()
    assert client.get("/auth/callback").status_code == 400
    assert client.post("/auth/check/sign-in", headers=dict(headers, Origin="http://127.0.0.1:8080"), json={}).status_code == 409
    # Expired attempts are gone.
    state = parse_qs(urlsplit(start().json()["url"]).query)["state"][0]
    with patch("core.sign_in_check.time.time", return_value=time.time()+601):
        assert client.get("/auth/callback", params=dict(state=state, code=code)).status_code == 400
    sign_in()
    assert client.get("/auth/check", auth=("second", token)).json()["result"] is None
    for method, path in (("GET", "/auth/check"), ("POST", "/auth/check"), ("POST", "/auth/check/sign-in")):
        assert client.request(method, path, headers=headers, auth=("helper", token)).status_code == 403
        assert client.request(method, path, headers=headers, auth=("guide", "wrong")).status_code == 401
    working()

    # Settings entered in the App Store are data. They replace the server's settings as a whole.
    saved_secret = "saved-s3cret-fixture"
    form = dict(origin=origin, issuer=issuer, client_id="gallery", client_secret=saved_secret, reader_group="",
                reviewer_group="", editor_group="", admin_group="board", agent_group="")

    def enter(status=200, body=None, **changes):
        response = client.post("/auth/check/settings", headers=headers, json=body or dict(form, **changes))
        assert response.status_code == status, response.text
        answers.append(response.text)
        working()
        return response.json()

    from core import vault

    def files():
        return list(Path(private.name).iterdir())

    assert client.get("/auth/check").json()["source"] == "server"
    for changes, words in [(dict(issuer="http://login.example.org/"), "HTTPS"), (dict(admin_group=""), "at least one group"),
                           (dict(reader_group="board"), "different group"), (dict(client_id="x\ny"), "OIDC_CLIENT_ID"),
                           (dict(client_id=7), "OIDC_CLIENT_ID"), (dict(origin=""), "Missing OIDC_ORIGIN"),
                           (dict(issuer=issuer+"new/", client_secret=""), "secret again"),
                           (dict(client_id="other", client_secret=""), "secret again")]:
        assert words in enter(422, **changes)["detail"], changes
    assert "form again" in enter(422, dict(form, tenant="garden"))["detail"]
    broken = client.post("/auth/check/settings", headers=headers, content=b'{"client_secret":"'+saved_secret.encode())
    assert broken.status_code == 422 and saved_secret not in broken.text
    assert files() == []

    answer = enter()
    assert answer["source"] == "app" and answer["has_secret"] and answer["problems"] == [] and answer["can_sign_in"]
    assert "client_secret" not in answer["settings"] and answer["settings"]["admin_group"] == "board"
    file, = files()
    assert file.stat().st_mode & 0o777 == 0o600 and json.loads(vault.read(file))["CLIENT_SECRET"] == saved_secret
    assert sign_in(groups=["board"])["role"] == "administrator"
    assert "none of the configured" in sign_in(groups=["observers"])["message"]
    # Another administrator changes the settings. The first one's green result must not stay.
    assert sign_in(groups=["board"])["ok"]
    changed = client.post("/auth/check/settings", headers=headers, json=dict(form, admin_group="committee"), auth=("second", token))
    assert changed.status_code == 200
    stale = client.get("/auth/check").json()
    assert stale["settings"]["admin_group"] == "committee" and not stale["result"]["ok"], stale["result"]
    assert "settings changed" in stale["result"]["message"] and "role" not in stale["result"]
    assert "none of the configured" in sign_in(groups=["board"])["message"]
    # The same while the sign-in is still on its way back from the provider.
    query = parse_qs(urlsplit(start().json()["url"]).query)
    now = int(time.time())
    provider["claims"] = dict(iss=issuer, sub="123", aud="gallery", groups=["committee"], nonce=query["nonce"][0], iat=now, exp=now+300)
    finish = StarletteOAuth2App.authorize_access_token
    async def overtaken(self, request, **kwargs):
        token_data = await finish(self, request, **kwargs)
        vault.write(file, json.dumps(dict(json.loads(vault.read(file)), ADMIN_GROUP="board")))
        return token_data
    with patch.object(StarletteOAuth2App, "authorize_access_token", overtaken):
        assert client.get("/auth/callback", params=dict(state=query["state"][0], code=code), auth=None).status_code == 303
    assert "settings changed" in client.get("/auth/check").json()["result"]["message"]
    enter()
    # A sign-in that was saved before the role Editor existed has no such group. It keeps working.
    vault.write(file, json.dumps({k:v for k,v in json.loads(vault.read(file)).items() if k != "EDITOR_GROUP"}))
    assert client.get("/auth/check").json()["settings"]["editor_group"] == "" and sign_in(groups=["board"])["role"] == "administrator"
    enter(client_secret="", reader_group="", editor_group="keepers")
    assert sign_in(groups=["keepers"])["role"] == "editor" and "different group" in enter(422, client_secret="", editor_group="board")["detail"]
    # An empty field keeps the secret.
    enter(client_secret="", reader_group="visitors")
    assert json.loads(vault.read(file))["CLIENT_SECRET"] == saved_secret
    # The real plugin starts from the same data, without any OIDC_ variable, and survives a new administrator.
    from core.oidc_plugin import configuration
    with patch.dict(os.environ, {k: "" for k in os.environ if k.startswith("OIDC_")} | dict(APP_STORE_ADMIN="oidc:x")):
        cfg = configuration()
        assert (cfg.client_secret, cfg.tenant, cfg.names) == (saved_secret, "club", dict(administrator="board", reader="visitors"))
    for path in ("settings", "forget"):
        assert client.post("/auth/check/"+path, headers=headers, json=form, auth=("helper", token)).status_code == 403
    good_file = vault.read(file)
    vault.write(file, "{")
    answer = check()
    assert "cannot be read" in answer["problems"][0] and not answer["can_sign_in"]
    vault.write(file, good_file)
    forgotten = client.post("/auth/check/forget", headers=headers, json={}).json()
    assert forgotten["source"] == "server" and files() == []
    working()
    print("PASS sign-in settings are data, and the secret never comes back")

# The test client plays the browser and logs its own addresses. Those lines are not the server's.
server = [line for line in log.getvalue().splitlines() if not line.startswith("INFO:httpx:") or origin not in line]
everything = "".join(answers) + "\n".join(server)
assert len(seen) > 5 and issuer in everything
for value in (saved_secret, secret, code, token, "acc3ss-fixture", *seen):
    assert value not in everything, "A private value leaked"
print("PASS current login unaffected, no private value in answers or logs")
