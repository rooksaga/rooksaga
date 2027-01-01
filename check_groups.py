"""People of an invented astronomy club get their role from groups. Only a group for access gives one."""
import os
import time
from uuid import uuid4
from urllib.parse import parse_qs, urlsplit
from unittest.mock import AsyncMock, patch

import httpx
import jwt
from authlib.integrations.starlette_client import StarletteOAuth2App
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

tenant = uuid4().hex
issuer = "https://login.example.org/application/o/gallery/"
origin = "https://gallery.example.org"
os.environ.update(AUTH_PLUGIN="oidc", OIDC_ISSUER=issuer, OIDC_ORIGIN=origin,
                  OIDC_GROUP="observers", OIDC_READER_GROUP="visitors", OIDC_ADMIN_GROUP="board",
                  OIDC_AGENT_GROUP="robots", APP_STORE_ADMIN="oidc:nobody", APP_STORE_TENANT=tenant, OIDC_TENANT=tenant,
                  OIDC_CLIENT_ID="gallery", OIDC_CLIENT_SECRET="fixture")
os.environ.pop("ACCOUNTS", None)
from api import app, connect
from core.groups import READY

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

    def enter(name, *groups):
        client.cookies.clear()
        r = sign_in(sub=name, preferred_username=name, groups=list(groups))
        return client.get("/auth/me").json() if r.status_code == 303 else r.status_code

    def post(path, body, code=200):
        r = client.post(path, headers={"X-Rooksaga":"1"}, json=body)
        assert r.status_code == code, (path, r.status_code, r.text)
        return r.json()

    def group(code=200, **values):
        return post("/directory", dict(dict(kind="group", active=True, members=[]), **values), code)

    def access(name, role, external, code=200, **more):
        return group(code, name=name, purposes=["access"], role=role, external=external, **more)

    def entries():
        return client.get("/knowledge/articles").json()["directory"]

    # Before any group exists the four fields of the sign-in app decide alone.
    assert enter("vega", "stargazers") == 403
    chair = enter("chair", "board")
    assert chair["role"] == "administrator" and "through" not in chair

    # The ready-made groups are empty, give nothing, and are saved with their first change.
    first = {k:e for k,e in entries().items() if not e["revision"]}
    assert set(first) == set(READY) and all(not e["members"] and not e["role"] and e["purposes"] for e in first.values())
    support = next(k for k,e in first.items() if e["purposes"] == ["support"])
    person = post("/directory", dict(kind="user", name="Altair"))["id"]
    group(id=support, revision=0, name="Dome helpers", purposes=["support","knowledge"], level=2, members=[person])
    group(409, id=support, revision=0, name="Again", purposes=["support"])
    saved = entries()[support]
    assert saved["name"] == "Dome helpers" and saved["level"] == 2 and saved["purposes"] == ["support","knowledge"]
    assert "First-level support" not in {e["name"] for e in entries().values()}

    # A role needs a group for access, and that group is for nothing else.
    for bad in (dict(purposes=["access","support"], role="reader", external="a"), dict(purposes=["access"], role="reader"),
                dict(purposes=["access"], external="a"), dict(purposes=["access"], role="reader", external="a", members=[person]),
                dict(purposes=["team"], role="administrator"), dict(purposes=["team"], external="a"), dict(purposes=["team"], level=1),
                dict(purposes=["owner"]), dict(purposes=["team","team"]), dict(purposes=["access"], role="agent", external="a"),
                dict(purposes=["access"], role="reader", external="board"), dict(purposes=["access"], role="reader", external="robots")):
        group(422, name="Wrong", **bad)
    post("/directory", dict(kind="user", name="Wrong", purposes=["team"]), 422)
    readers = access("Stargazers", "reader", "stargazers")["id"]
    writers = access("Editors", "reviewer", "editors")["id"]
    access("Editors again", "reader", "editors", 422)
    # Provider groups for agents and for people never overlap.
    post("/agents/groups", dict(name="Night agents", profile="consult", external="editors"), 422)
    post("/agents/groups", dict(name="Night agents", profile="consult", external="night-robots"))
    access("Night people", "administrator", "night-robots", 422)

    # The groups give roles at the next sign-in. The highest counts, together with the sign-in app.
    vega = enter("vega", "stargazers", "unknown")
    assert vega["role"] == "reader" and vega["through"] == ["Stargazers"]
    assert "external" not in entries()[readers] and client.get("/people/access").status_code == 403
    post("/directory", dict(kind="group", name="Mine", purposes=["access"], role="administrator", external="stargazers"), 403)
    both = enter("vega", "stargazers", "editors")
    assert both["role"] == "reviewer" and both["through"] == ["Editors"]
    # A reviewer cannot give roles either, also not by changing a group.
    group(403, id=readers, revision=1, name="Stargazers", purposes=["access"], role="administrator", external="stargazers")
    assert enter("vega", "visitors", "editors")["role"] == "reviewer" and enter("vega", "board", "stargazers")["role"] == "administrator"
    for nothing in ([], ["Stargazers"], ["unknown"]):
        assert enter("vega", *nothing) == 403
    # A group for agents always wins, also when it exists only here.
    for names in (["editors","robots"], ["board","night-robots"]):
        assert enter("mixed", *names)["role"] == "agent"
        assert client.get("/inventory").status_code == 403
    # Being a member of a support group gives no role, and neither does a person record.
    assert enter("altair") == 403

    # The administrator sees why, and the record changes only when something changed.
    assert enter("vega", "stargazers")["role"] == "reader" == enter("vega", "stargazers")["role"]
    enter("chair", "board")
    seen = client.get("/people/access").json()
    row = next(a for a in seen["accounts"] if a["name"] == "vega")
    assert row["role"] == "reader" and row["base"] is None and row["groups"] == [readers]
    assert seen["settings"]["administrator"] == "board" and not any(a["name"] == "mixed" for a in seen["accounts"])
    from core.groups import latest_roles
    with connect() as db:
        count = lambda: db.execute("SELECT count(*) AS n FROM account_role WHERE tenant=%s", (tenant,)).fetchone()["n"]
        before = count()
    enter("vega", "stargazers"); enter("chair", "board")
    with connect() as db:
        assert db.execute("SELECT count(*) AS n FROM account_role WHERE tenant=%s", (tenant,)).fetchone()["n"] == before
        assert "unknown" not in str(list(latest_roles(db, tenant).values()))

    # Renaming keeps the right. An older client that knows no purposes changes none.
    group(id=readers, revision=1, name="Moon watchers")
    assert entries()[readers]["external"] == "stargazers"
    assert enter("vega", "stargazers")["through"] == ["Moon watchers"]
    enter("chair", "board")
    # Another role or a closed group counts at the next sign-in.
    group(id=readers, revision=2, name="Moon watchers", purposes=["access"], role="reviewer", external="stargazers")
    assert enter("vega", "stargazers")["role"] == "reviewer"
    enter("chair", "board")
    group(id=readers, revision=3, name="Moon watchers", purposes=["access"], role="reviewer", external="stargazers", active=False)
    assert enter("vega", "stargazers") == 403

    # Nobody closes the group that makes them administrator. The sign-in app keeps the way in.
    enter("chair", "board")
    trustees = access("Trustees", "administrator", "trustees")["id"]
    assert enter("nova", "trustees")["role"] == "administrator"
    for change in (dict(active=False), dict(role="reader"), dict(external="others")):
        group(409, **(dict(id=trustees, revision=1, name="Trustees", purposes=["access"], role="administrator", external="trustees") | change))
    group(id=trustees, revision=1, name="Club trustees", purposes=["access"], role="administrator", external="trustees")
    enter("chair", "board")
    group(id=trustees, revision=2, name="Club trustees", purposes=["access"], role="administrator", external="trustees", active=False)
    assert enter("nova", "trustees") == 403

    # Only a group for knowledge can be a steward, and it keeps that purpose while it is one.
    enter("chair", "board")
    ref = post("/inventory", dict(revision=client.get("/inventory").json()["revision"], kind="item", name="Gallery",
                                  category="Technical service", reason="Shows star photos"))["ref"]
    team = group(name="Night crew", purposes=["team"], members=[person])["id"]
    scope = dict(service=ref, revision=0)
    post("/knowledge/scopes", dict(scope, steward=team), 422)
    post("/knowledge/scopes", dict(scope, steward=writers), 422)
    post("/knowledge/scopes", dict(scope, steward=support))
    group(409, id=support, revision=1, name="Dome helpers", purposes=["support"], members=[person])
    group(422, id=support, revision=1, name="Dome helpers", purposes=[], members=[person])
    group(id=support, revision=1, name="Dome helpers", purposes=["knowledge"], members=[person])

print("PASS groups for access give roles, the others say what they are for")
