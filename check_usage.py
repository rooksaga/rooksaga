"""Usage records with a fictional astronomy club. Every provider answer is made up."""
import json
import logging
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

private = tempfile.TemporaryDirectory()
os.environ["NODE64_PRIVATE_DIR"] = private.name
import httpx
from fastapi.testclient import TestClient

tenant, token = uuid4().hex, uuid4().hex
roles = dict(chair="administrator", guide="reviewer", visitor="reader")
accounts = {name: dict(tenant=tenant, token=token, role=role) for name, role in roles.items()}
accounts["elsewhere"] = dict(tenant="other-" + tenant, token=token, role="administrator")
os.environ.update(AUTH_PLUGIN="basic", APP_STORE_ADMIN="basic:editor", APP_STORE_TENANT=tenant,
                  ACCOUNTS=json.dumps(accounts), OPENROUTER_API_KEY="fixture-secret",
                  NODE64_URL="https://observatory.invalid")
from api import app, connect
import usage

client = TestClient(app)
client.auth = ("chair", token)
headers = {"X-Rooksaga": "1"}


def post(path, body, code=200):
    response = client.post(path, headers=headers, json=body)
    assert response.status_code == code, (path, response.status_code, response.text)
    assert "fixture-secret" not in response.text
    return response.json()


def view(**filters):
    response = client.get("/usage", params=filters)
    assert response.status_code == 200, response.text
    return response.json()


def rows():
    with connect() as db:
        return db.execute("SELECT * FROM model_usage WHERE tenant=%s ORDER BY id", (tenant,)).fetchall()


def revision(app_id):
    return next(a for a in client.get("/apps").json()["apps"] if a["id"] == app_id)["revision"]


def command(app_id, action, settings=None, code=200):
    return post(f"/apps/{app_id}/{action}", dict(revision=revision(app_id), settings=settings or {}), code)


command("openrouter", "install")
command("openrouter", "configure", {"model": "club/moon"})
command("openrouter", "enable")

# The fake provider. Each entry is one answer, used once.
queue, calls = [], []


def answer(status=200, number=None, cost="0.000012345678901234567", text="Who helps?", body=None):
    if body is None:
        body = {"id": number or "gen-" + uuid4().hex, "model": "club/moon",
                "choices": [{"message": {"content": text}}]}
        if cost is not None:
            body["usage"] = {"prompt_tokens": 11, "completion_tokens": 7, "cost": "COST"}
    # Written by hand so the amount reaches the parser with every digit.
    queue.append((status, json.dumps(body).replace('"COST"', cost or "null")))


def provider(_, request):
    assert request.url.host == "openrouter.ai" and request.url.path == "/api/v1/chat/completions"
    calls.append(request)
    item = queue.pop(0)
    if item == "timeout":
        raise httpx.ReadTimeout("fixture-secret", request=request)
    return httpx.Response(item[0], content=item[1].encode(), request=request,
                          headers={"content-type": "application/json"})


transport = patch.object(httpx.HTTPTransport, "handle_request", provider)
transport.start()

answer(number="gen-first")
sample = command("openrouter", "sample")
assert sample["message"] == "Who helps?"
assert sample["cost"] == "Cost of this request: 0.000012345678901234567 USD, reported by the provider."
row, = rows()
assert row["charge"] == Decimal("0.000012345678901234567") and row["currency"] == "USD"
assert (row["actor"], row["feature"], row["integration"], row["provider"], row["model"]) == (
    "chair", "sample", "openrouter", "openrouter", "club/moon")
assert (row["status"], row["input_tokens"], row["output_tokens"], row["charge_state"]) == (
    "succeeded", 11, 7, "confirmed")

# The same accounting event again is one row. A retry by the user is its own row.
answer(number="gen-first")
command("openrouter", "sample")
assert len(rows()) == 1
answer()
command("openrouter", "sample")
assert len(rows()) == 2

# Missing usage, a timeout, a failure and an error inside a 200 are unknown, never zero.
answer(cost=None)
assert command("openrouter", "sample")["cost"] == "Cost of this request: unknown."
queue.append("timeout")
assert "unknown" in command("openrouter", "sample", code=502)["detail"]
answer(500, body={"error": {"code": 500, "message": "fixture-secret"}})
command("openrouter", "sample", code=502)
answer(body={"error": {"code": 502, "message": "fixture-secret"}})
command("openrouter", "sample", code=502)
assert [r["status"] for r in rows()[2:]] == ["succeeded", "timed_out", "failed", "failed"]
for row in rows()[2:]:
    assert (row["charge"], row["currency"], row["input_tokens"], row["charge_state"]) == (None, None, None, "unknown")

# A billed answer with no text still counts.
answer(text="", cost="0.5")
assert "0.5 USD" in command("openrouter", "sample", code=502)["detail"]
assert rows()[-1]["status"] == "failed" and rows()[-1]["charge"] == Decimal("0.5")

# A spent budget: clear message, one request, no retry.
for status, source in ((402, "openrouter_credits"), (403, "openrouter_key_limit")):
    before = len(calls)
    answer(status, body={"error": {"code": status, "message": "fixture-secret",
                                   "metadata": {"limit_source": source}}})
    refused = command("openrouter", "sample", code=402)
    assert "budget is used up" in refused["detail"] and len(calls) == before + 1
    assert rows()[-1]["status"] == "budget_refused" and rows()[-1]["charge"] is None

# The other model features, each with its own record.
service = post("/inventory", dict(revision=0, kind="item", name="Telescope time",
                                  category="Technical service", reason="Observe stars"))["ref"]
answer(text="What needs power?", cost="0.25")
assisted = post("/inventory/service/" + service, {})
assert assisted["suggestion"] == "What needs power?" and "0.25 USD" in assisted["cost"]
assert (rows()[-1]["feature"], rows()[-1]["integration"]) == ("service_questions", None)

# A question about a role is recorded too, for the app it is about.
import components
real_current = components.current
with patch("components.current", side_effect=lambda db, t, k: dict(enabled=True) if k == "ansible" else real_current(db, t, k)), \
        patch("components.ansible.ready", return_value=True), patch("components.ansible.config", return_value={}), \
        patch("components.roles.read", return_value=("c", dict(club_addons=["map"]), [])):
    offered = client.get("/components/lists?role=club").json()["model"]
    answer(text="club_addons", cost="0.125")
    asked = post("/components/ask", dict(role="club", prompt=offered["prompt"], revision=offered["revision"]))
assert asked["list"] == "club_addons" and "0.125 USD" in asked["cost"]
assert (rows()[-1]["feature"], rows()[-1]["integration"]) == ("component_list", "ansible")

# What an article is about. The request is shown first, then one call is recorded.
draft = dict(title="Clear night", markdown="Look up and enjoy the sky.")
offered = post("/knowledge/links/ask", draft)
answer(text='{"about":[]}', cost="0.0625")
asked = post("/knowledge/links/ask", dict(draft, confirmed=True, prompt=offered["prompt"], revision=offered["revision"]))
assert asked["rows"] == [] and "0.0625 USD" in asked["cost"]
assert (rows()[-1]["feature"], rows()[-1]["integration"]) == ("article_links", None)

post("/collections", dict(source="Star club", batch="1", rows=[dict(service_id="1", name="Dome camera")]))
target = client.get("/observations").json()[0]["id"]
decision = post(f"/observations/{target}/reviews",
                dict(answer="Ask the sky club", proposal="Sky club", confirmed=True))["id"]
preview = post("/knowledge/proposal", dict(decision_id=decision))
before = len(calls)
answer(text="## Dome", cost="0.125")
draft = post("/knowledge/proposal", dict(decision_id=decision, confirmed=True,
                                         revision=preview["revision"], prompt=preview["prompt"]))
assert draft["markdown"] == "## Dome" and "0.125 USD" in draft["cost"] and len(calls) == before + 1
assert rows()[-1]["feature"] == "article_draft"

member = post("/directory", dict(name="Comet", kind="user"))["id"]
article = post("/knowledge/articles", dict(revision=0, status="published", title="Dome",
                                           markdown="Close the dome", steward=member))["article"]
preview = post("/knowledge/analysis", dict(articles=[article]))
answer(text="Who closes it?", cost="1")
analysis = post("/knowledge/analysis", dict(articles=[article], confirmed=True,
                                            revision=preview["revision"], prompt=preview["prompt"]))
assert analysis["suggestion"] == "Who closes it?" and "1 USD" in analysis["cost"]
assert rows()[-1]["feature"] == "article_analysis"

stored = str(rows())
for content in ("fixture-secret", "Who helps?", "Dome", "Ask the sky club", "fictional astronomy"):
    assert content not in stored, content


# A failed write is visible and logged without content. The paid answer still arrives.
class Capture(logging.Handler):
    messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


logging.getLogger("rooksaga.usage").addHandler(Capture())
count = len(rows())
answer()
with patch.object(usage, "INSERT", "SELECT 1/0"):
    result = command("openrouter", "sample")
assert result["message"] == "Who helps?" and "could not be saved" in result["cost"]
assert len(rows()) == count and len(Capture.messages) == 1
assert "not recorded" in Capture.messages[0] and "Who helps?" not in Capture.messages[0]
assert "fixture-secret" not in Capture.messages[0]

# Discovery uses no model.
command("node64", "install")
command("node64", "enable")
count, before = len(rows()), len(calls)
with patch("inventory.discover", return_value=([], {})):
    post("/inventory/discover", {})
assert len(rows()) == count and len(calls) == before and not queue

# Totals are exact and amounts stay apart.
data = view()
known = sum(r["charge"] for r in rows() if r["charge"] is not None)
assert data["totals"]["calls"] == len(rows())
assert data["totals"]["unknown_calls"] == sum(r["charge"] is None for r in rows())
assert data["totals"]["input_tokens"] == sum(r["input_tokens"] or 0 for r in rows())
assert data["money"] == [dict(currency="USD", charge_state="confirmed", amount=format(known, "f"),
                              calls=sum(r["charge"] is not None for r in rows()))]
assert data["start"].endswith("-01")
assert view(feature="article_draft")["totals"]["calls"] == 1
assert view(integration="openrouter")["totals"]["calls"] == sum(r["feature"] == "sample" for r in rows())
assert view(model="club/sun")["totals"] == dict(calls=0, input_tokens=None, output_tokens=None,
                                                calls_without_tokens=0, unknown_calls=0)
# Explaining a log is checked in check_loki, asking back in check_talk, what follows in check_follow, unknown software in check_purpose, all with the model replaced.
assert set(data["choices"]["feature"]) == set(usage.FEATURES)-{"log_explained","interview","answer_used","purpose"}


def insert(at, number=None, request=None, revision=1, currency="USD", charge="1", state="confirmed",
           version=None, owner=tenant, model="club/past"):
    request = request or uuid4()
    with connect() as db:
        db.execute("""INSERT INTO model_usage(tenant,request_id,revision,occurred_at,actor,feature,provider,
            model,provider_request_id,status,currency,charge,charge_state,price_version)
            VALUES (%s,%s,%s,%s,'chair','sample','openrouter',%s,%s,'succeeded',%s,%s,%s,%s)""",
            (owner, request, revision, at, model, number,
             currency if charge else None, charge, state, version))
    return request


# Months are cut at midnight UTC.
def moment(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


insert(moment(2031, 1, 31, 23, 59, 59, 999999), charge="2")
late = insert(moment(2031, 2, 1), number="gen-late", charge=None, state="unknown")
insert(moment(2031, 2, 28, 23, 59, 59), currency="EUR", charge="0.10")
insert(moment(2031, 2, 10), charge="0.20", state="estimated", version="club-prices-1")
insert(moment(2031, 3, 1), charge="4")
february = dict(start="2031-02-01", end="2031-02-28")
data = view(**february)
assert data["totals"]["calls"] == 3 and data["totals"]["unknown_calls"] == 1
assert [(m["currency"], m["charge_state"], m["amount"]) for m in data["money"]] == [
    ("EUR", "confirmed", "0.10"), ("USD", "estimated", "0.20")]
assert view(end="2031-01-31")["money"][0]["amount"] == "2"

# A later correction replaces the call. It is never counted twice.
insert(moment(2031, 2, 1), number="gen-late", request=late, revision=2, charge="0.3")
data = view(**february)
assert data["totals"]["calls"] == 3 and data["totals"]["unknown_calls"] == 0
assert ("USD", "confirmed", "0.3") in [(m["currency"], m["charge_state"], m["amount"]) for m in data["money"]]
assert client.get("/usage?start=2031-03-01&end=2031-02-01").status_code == 422


# Events arriving at the same time.
class User:
    subject = "chair"


User.tenant = tenant


def record(number):
    meter = usage.Meter(connect, User, "sample")
    meter(dict(provider="openrouter", model="club/race", status="succeeded", provider_request_id=number,
               input_tokens=1, output_tokens=1, currency="USD", charge=Decimal("0.1"),
               charge_state="confirmed"))
    assert "could not" not in meter.note


with ThreadPoolExecutor(8) as pool:
    list(pool.map(record, ["gen-race"] * 8))
assert view(model="club/race")["totals"]["calls"] == 1
with ThreadPoolExecutor(8) as pool:
    list(pool.map(record, ["gen-race-%d" % n for n in range(8)]))
assert view(model="club/race")["money"][0]["amount"] == "0.9"

# Only the administrator of this organization sees it.
for name, code in (("visitor", 403), ("guide", 403), ("elsewhere", 403), (None, 401)):
    client.auth = (name, token) if name else None
    assert client.get("/usage").status_code == code, name
# Another organization as the managed one sees none of these records.
with patch.dict(os.environ, APP_STORE_TENANT="other-" + tenant):
    client.auth = ("elsewhere", token)
    assert view()["totals"]["calls"] == 0 and view(**february)["recent"] == []
    assert view()["choices"]["model"] == []
transport.stop()
print("PASS usage records, totals, permissions and budget refusal")
