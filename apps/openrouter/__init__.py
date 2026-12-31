"""Bundled text provider. Never send evidence or user credentials.

generate() is the only model call. It hands an accounting event to a meter after
every attempt. Response fields: https://openrouter.ai/docs/guides/administration/usage-accounting
"""
import json
from decimal import Decimal
from pathlib import Path
import os
import re

from apps.kit import ConnectError, vault

manifest = json.loads(Path(__file__).with_name("manifest.json").read_text(encoding="utf-8"))
# A 403 with one of these limit sources is a spent budget, like a 402.
# https://openrouter.ai/docs/api/reference/limits
BUDGETS = {"openrouter_key_limit", "openrouter_guardrail_budget", "openrouter_workspace_budget"}


class BudgetExhausted(Exception):
    message = ("The model provider says the budget is used up, so nothing was generated and nothing "
               "was retried. Ask whoever manages the provider account, or try again later.")


def key_path():
    import hashlib
    binding = ["openrouter", os.getenv("APP_STORE_TENANT"), os.getenv("APP_STORE_ADMIN")]
    name = hashlib.sha256(json.dumps(binding).encode()).hexdigest()
    return Path(os.getenv("NODE64_PRIVATE_DIR", "/var/lib/muninn-private")) / name


def save_key(value):
    vault.write(key_path(), value)


def credential():
    saved = vault.text(key_path())
    return (os.getenv("OPENROUTER_API_KEY", "") if saved is None else saved).strip()


def ready():
    return bool(credential())


def request(method, path, token=None, **kwargs):
    import httpx
    with httpx.Client(base_url="https://openrouter.ai/api/v1/", timeout=12,
                      trust_env=False, follow_redirects=False) as client:
        response = client.request(method, path, headers={
            "Authorization": "Bearer " + (token or credential())
        }, **kwargs)
        response.raise_for_status()
        return response.json(parse_float=Decimal)


def test_connection(settings):
    if not isinstance(request("GET", "key")["data"], dict):
        raise ValueError()
    return "Key accepted. No model request was made."


def connect(values):
    """Checks a submitted key with a request that costs nothing. It is saved without enabling generation."""
    import httpx
    token = (values or {}).get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]{8,1024}", token):
        raise ConnectError(422, "Enter an OpenRouter API key")
    try:
        if not isinstance(request("GET", "key", token=token)["data"], dict):
            raise ValueError()
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        raise ConnectError(502, "OpenRouter key could not be verified. No changes saved.") from None
    return "Key verified and saved. Review the model and enable when ready.", False, lambda: save_key(token)


def money(value):
    """An exact, sensible amount, or None. Never a float."""
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        return None
    value = Decimal(value)
    if not value.is_finite() or not 0 <= value < 10**9 or value.as_tuple().exponent < -30:
        return None
    return value


def balance():
    """What is left on the account, in whole cents, or None if the answer does not say. This is not the limit of the key."""
    data = request("GET", "credits")["data"]
    paid, used = money(data.get("total_credits")), money(data.get("total_usage"))
    return None if paid is None or used is None else int(max(paid - used, Decimal(0)) * 100)


def accounting(data):
    """Pick the few allowed fields from a response. Anything missing stays unknown, not zero.

    Cost is in credits, and one credit is one US dollar. With your own provider key the
    provider bills its part separately, so both parts are needed for the total.
    """
    data = data if isinstance(data, dict) else {}
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}

    def text(value):
        return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9._:/-]{1,200}", value) else None

    def count(value):
        return value if type(value) is int and 0 <= value < 2**62 else None

    charge = money(usage.get("cost"))
    if usage.get("is_byok") is True:
        details = usage.get("cost_details") if isinstance(usage.get("cost_details"), dict) else {}
        upstream = money(details.get("upstream_inference_cost"))
        charge = None if charge is None or upstream is None else money(charge + upstream)
    event = dict(provider_request_id=text(data.get("id")),
                 input_tokens=count(usage.get("prompt_tokens")),
                 output_tokens=count(usage.get("completion_tokens")),
                 charge=charge, currency=None if charge is None else "USD",
                 charge_state="unknown" if charge is None else "confirmed")
    if text(data.get("model")):
        event["model"] = data["model"]
    return event


def error_body(response):
    try:
        body = response.json(parse_float=Decimal)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def budget_refused(status, body):
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    details = error.get("metadata") if isinstance(error.get("metadata"), dict) else {}
    source = details.get("limit_source")
    return status == 402 or status == 403 and isinstance(source, str) and source in BUDGETS


def generate(settings, prompt, limit=100, *, meter):
    import httpx
    if not callable(meter):
        raise TypeError("Every model call must be metered")
    event = dict(accounting(None), provider="openrouter", model=settings["model"], status="failed")
    try:
        data = request("POST", "chat/completions", json={
            "model": settings["model"], "max_tokens": limit,
            "messages": [{"role": "user", "content": prompt}],
        })
        event.update(accounting(data))
        answer = data["choices"][0]["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError()
        event["status"] = "succeeded"
        return answer[:max(2000, limit * 8)]
    except httpx.TimeoutException:
        event["status"] = "timed_out"
        raise
    except httpx.HTTPStatusError as exc:
        body = error_body(exc.response)
        event.update(accounting(body))
        if budget_refused(exc.response.status_code, body):
            event["status"] = "budget_refused"
            raise BudgetExhausted() from None
        raise
    finally:
        meter(event)
