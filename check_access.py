"""Every route, for every role. Accounts belong to a fictional stargazing club."""
import json
import os
from unittest.mock import patch
from uuid import uuid4

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
roles = dict(owner=None, chair="administrator", guide="reviewer", visitor="reader", helper="agent",
             retired="agent", newcomer=None, mixed="reviewer", cabin="guest", keeper="editor")
accounts = {name: dict(tenant=tenant, token=token, **(dict(role=role) if role else {}))
            for name, role in roles.items()}
accounts["elsewhere"] = dict(tenant="other", token=token, role="administrator")
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:owner", APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts),
                  GRAPH_AGENTS=json.dumps({"camera": "basic:helper", "night": "basic:mixed"}))
os.environ.pop("KNOWLEDGE_AGENT", None)
from api import app
from core.auth import basic_plugin

client = TestClient(app)
# A computer that reports has no person: /report asks for the token of this one computer (check_own_report.py), and the program itself is a fixed text without a secret.
# A program that connects by the open standard has no person yet. These say where to sign in, or need a code that a signed-in person allowed (check_connect.py).
CONNECT = {"/.well-known/oauth-authorization-server", "/.well-known/oauth-authorization-server/mcp", "/assistants/authorize", "/assistants/register", "/assistants/token"}
OPEN = CONNECT | {"/health", "/ready", "/auth/me", "/auth/callback", "/.well-known/oauth-protected-resource/mcp", "/report", "/report/computer.sh", "/open/{what}",
                  # The way in when nobody can sign in. It takes only a code that a command on the server made (check_emergency.py).
                  "/emergency", "/emergency/end",
                  # How far a restore is. It ends every session, so only the ticket of whoever began it counts (check_first_page.py).
                  "/setup/backup/state"}
example = dict(item="none", question=uuid4(), record=uuid4(), proposal=uuid4(), feedback=uuid4(), article=uuid4(), image=uuid4(), target=1, token=1, ref="none", kind="item", key="openrouter", action="test", provider="proxmox", name="newsreader-italic.woff2")
routes = [(method, route.path) for route in app.routes if isinstance(route, APIRoute)
          for method in route.methods if route.path not in OPEN]
writes = [r for r in routes if r[0] not in ("GET", "HEAD") and not r[1].startswith("/me/") and r[1] not in ("/feedback", "/feedback/{feedback}/answer", "/knowledge/lessons/{key}", "/incidents", "/incidents/look", "/incidents/{key}/step", "/incidents/{key}/lesson")]
assert len(writes) >= 22, writes


def call(name, method, path, body=None):
    client.auth = (name, token) if name else None
    return client.request(method, path.format(**example), headers={"X-Rooksaga": "1"},
                          json=body if body is not None or method == "GET" else {})


def refused(name, method, path, words, code=403):
    response = call(name, method, path)
    assert response.status_code == code, (name, method, path, response.status_code)
    assert not words or words in response.json()["detail"], (name, path, response.text)


for method, path in routes:
    refused(None, method, path, "", 401)
    refused("newcomer", method, path, "no role yet")
    refused("retired", method, path, "not registered")
    refused("mixed", method, path, "needs the agent role")
for method, path in writes:
    refused("visitor", method, path, "Your role can read")
    refused("cabin", method, path, "open to you")
# What is a person's own works for a reader too, each step of connecting an assistant included. An empty request is refused for what it lacks.
own = {path for method, path in routes if method == "POST" and path.startswith("/me/")}
assert {"/me/assistants", "/me/assistants/asked", "/me/assistants/allow", "/me/assistants/keys", "/me/assistants/keys/{token}/show", "/me/assistants/keys/{token}/end"} <= own, own
for path in own:
    response = call("visitor", "POST", path)
    assert response.status_code not in (401, 403), (path, response.status_code, response.text)
print("PASS", len(routes), "routes refuse accounts without a role,", len(writes), "refuse readers")

# Removing a registration ends access. It never leaves an ordinary account behind.
with patch.dict(os.environ, GRAPH_AGENTS=""):
    for method, path in routes:
        refused("helper", method, path, "not registered")
with patch.dict(os.environ, GRAPH_AGENTS=json.dumps({"camera": "basic:helpr"})):
    for method, path in routes:
        refused("helper", method, path, "not registered")
allowed = {"/graph", "/knowledge/graph", "/knowledge/articles/{article}", "/knowledge/articles/{article}/suggest"}
for method, path in routes:
    if path not in allowed:
        refused("helper", method, path, "Outside agent permissions")
print("PASS removed and misspelled agents have no access")

for bad in ("owner", "Reviewer", "", ["reviewer"]):
    with patch.dict(os.environ, ACCOUNTS=json.dumps({"sky": dict(tenant="club", token=token, role=bad)})):
        try:
            basic_plugin(app)
        except RuntimeError:
            continue
        raise AssertionError(f"Accepted unknown role {bad!r}")
for name, role in dict(roles, owner="administrator").items():
    assert call(name, "GET", "/auth/me").json()["role"] == role

# Nothing describes the interface to a visitor without a sign-in.
for page in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
    assert TestClient(app).get(page).status_code == 404, page

# The rest needs the database.
rows = dict(source="Star club", batch="1", rows=[dict(service_id="7", name="Gallery")])
assert call("guide", "POST", "/collections", rows).json() == {"added": 1}
for name in ("owner", "chair", "guide", "visitor"):
    seen, = call(name, "GET", "/observations").json()
decision = dict(answer="Ask the club", proposal="Club", confirmed=True)
review = "/observations/%s/reviews" % seen["id"]
assert call("visitor", "POST", review, decision).status_code == 403
assert not call("visitor", "GET", "/observations").json()[0]["reviews"]
assert call("guide", "POST", review, decision).status_code == 200
# Reviewers do not manage. A group administrator does, but only in the configured organization.
for name, expected in dict(owner=True, chair=True, guide=False, visitor=False, elsewhere=False).items():
    assert call(name, "GET", "/apps").json()["manager"] is expected, name
person = dict(kind="user", name="Sky")
assert call("guide", "POST", "/directory", person).status_code == 403
assert call("elsewhere", "POST", "/directory", person).status_code == 403
assert call("chair", "POST", "/directory", person).status_code == 200
print("PASS roles grant what they should")
