"""Standard library only: no model call can skip metering, and what a response counts as."""
import ast
import re
import unittest
from decimal import Decimal
from pathlib import Path

from apps import openrouter

ROOT = Path(__file__).parent
ADAPTER = Path("apps/openrouter/__init__.py")


def unmetered(name, source):
    """Ways a file could reach a model without metering."""
    found = []
    if Path(name) != ADAPTER and re.search(r"chat/completions|openrouter\.ai/api|/api/v1/(responses|messages)", source):
        found.append("own model endpoint")
    if name.endswith(".py"):
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call):
                continue
            called = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if called == "generate" and "meter" not in [k.arg for k in node.keywords]:
                found.append("generate without meter")
            if (called == "request" and Path(name) != ADAPTER and node.args
                    and getattr(node.args[0], "value", "") == "POST"
                    and getattr(getattr(node.func, "value", None), "id", "") == "openrouter"):
                found.append("direct provider POST")
    return found


class MeteringTests(unittest.TestCase):
    def test_every_model_call_is_metered(self):
        files = [p for pattern in ("*.py", "core/*.py", "apps/**/*.py", "*.js", "features/*/*.py", "features/*/*.js", "apps/*/*.js", "*.html", "*.sh") for p in ROOT.glob(pattern)
                 if not p.name.startswith(("check_", "test"))]
        self.assertIn(ROOT / "core/articles.py", files)
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            self.assertEqual(unmetered(name, path.read_text(encoding="utf-8")), [], name)

    def test_the_guard_notices_a_bypass(self):
        self.assertTrue(unmetered("sky.py", "openrouter.generate(settings, prompt)"))
        self.assertTrue(unmetered("sky.py", "openrouter.request('POST', path)"))
        self.assertTrue(unmetered("sky.py", "url = 'chat/completions'"))

    def test_a_call_without_a_meter_is_refused(self):
        with self.assertRaises(TypeError):
            openrouter.generate({"model": "club/moon"}, "Sky")


class AccountingTests(unittest.TestCase):
    def test_reported_cost_stays_exact(self):
        event = openrouter.accounting(dict(id="gen-1", model="club/moon", usage=dict(
            prompt_tokens=12, completion_tokens=0, cost=Decimal("0.000012345678901234567"))))
        self.assertEqual(str(event["charge"]), "0.000012345678901234567")
        self.assertEqual((event["currency"], event["charge_state"]), ("USD", "confirmed"))
        self.assertEqual((event["input_tokens"], event["output_tokens"]), (12, 0))

    def test_missing_or_odd_values_are_unknown_not_zero(self):
        for data in (None, {}, {"usage": None}, {"usage": {"cost": None}}, {"usage": {"cost": 0.1}},
                     {"usage": {"cost": -1}}, {"usage": {"cost": True}},
                     {"usage": {"cost": Decimal("NaN")}}, {"usage": {"cost": Decimal("1e40")}}):
            event = openrouter.accounting(data)
            self.assertEqual((event["charge"], event["currency"], event["charge_state"]),
                             (None, None, "unknown"), data)
            self.assertIsNone(event["input_tokens"])

    def test_only_allowed_fields_are_kept(self):
        event = openrouter.accounting(dict(id="Telescope notes, private", model="two words",
                                           choices=["secret"], usage=dict(prompt_tokens="12")))
        self.assertIsNone(event["provider_request_id"])
        self.assertIsNone(event["input_tokens"])
        self.assertNotIn("model", event)
        self.assertNotIn("choices", event)

    def test_own_provider_key_needs_both_parts(self):
        usage = dict(cost=Decimal("0.1"), is_byok=True,
                     cost_details=dict(upstream_inference_cost=Decimal("0.2")))
        self.assertEqual(openrouter.accounting({"usage": usage})["charge"], Decimal("0.3"))
        usage["cost_details"] = {}
        self.assertIsNone(openrouter.accounting({"usage": usage})["charge"])

    def test_budget_refusals(self):
        def body(source):
            return {"error": {"metadata": {"limit_source": source}}}

        self.assertTrue(openrouter.budget_refused(402, {}))
        self.assertTrue(openrouter.budget_refused(403, body("openrouter_key_limit")))
        self.assertFalse(openrouter.budget_refused(403, {}))
        self.assertFalse(openrouter.budget_refused(429, body("openrouter_key_limit")))


if __name__ == "__main__":
    unittest.main()
