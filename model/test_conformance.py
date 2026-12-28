# SPDX-License-Identifier: Apache-2.0
import json
import unittest
from pathlib import Path
try:
    from .validate import CATALOG, BASE, validate
except ImportError:
    from validate import CATALOG, BASE, validate


class Exchange(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((BASE / "examples/astronomy.json").read_text())

    def test_examples(self):
        validate(self.data)
        self.data["classes"] = [{"id":"x-camera","name":"Camera","parent":"host"}]
        self.data["items"][0]["class"] = "x-camera"
        validate(self.data)

    def test_attributes(self):
        units = CATALOG["units"]
        for name, row in CATALOG["attributes"].items():
            self.assertRegex(name, "^[a-z][a-z0-9_]*$")
            self.assertTrue(row["label"] and row["meaning"], name)
            self.assertIn(row["kind"], ("identity", "configuration", "state", "description"), name)
            if "unit" in row:
                self.assertIn(row["unit"], units, name)
                self.assertEqual(row["type"], "integer", name)
            self.assertEqual("base" in row, row.get("unit") == "byte", name)
            self.assertFalse(set(row.get("aliases", [])) & set(CATALOG["attributes"]), name)
            if "replaced_by" in row:
                new = CATALOG["attributes"][row["replaced_by"]]
                self.assertNotIn("replaced_by", new, name)
                self.assertEqual((row["type"], row.get("unit")), (new["type"], new.get("unit")), name)
        for name, row in CATALOG["attributes"].items():
            for word in ("identifies", "leads_to"):
                self.assertIn(row.get(word, "place"), ("mac", "number", "place"), name)
                self.assertTrue(word not in row or row["type"] == "string" and row["kind"] != "state", name)
            link = row.get("connects")
            if link:
                there = [link["to"]] if isinstance(link["to"], str) else link["to"]
                self.assertIn(link["as"], CATALOG["relationships"], name)
                self.assertTrue(there and {*there, link.get("within", there[0]), link.get("shows", there[0])} <= set(CATALOG["attributes"]), name)
                self.assertLessEqual(set(link), {"as", "to", "within", "starts_there", "shows", "ask", "port_after", "inside", "of", "joined", "before", "service"}, name)
            self.assertIn(row.get("form", "mac"), ("mac", "place", "range", "hours"), name)
            self.assertTrue("form" not in row or row["type"] == "string", name)
            self.assertTrue(not {"least", "most"} & set(row) or row["type"] == "integer", name)
        glance = [row["glance"] for row in CATALOG["attributes"].values() if "glance" in row]
        self.assertEqual(sorted(glance), list(range(1, len(glance) + 1)))
        labels = [row["label"].casefold() for row in CATALOG["attributes"].values()]
        self.assertEqual(len(labels), len(set(labels)))

    def test_attributes_read_as_others(self):
        for name, row in CATALOG["classes"].items():
            for was, now in row.get("reads", {}).items():
                one, two = (CATALOG["attributes"][k] for k in (was, now))
                self.assertEqual(one["type"], two["type"], name)
                self.assertNotIn(now, row["reads"], name)

    def test_states(self):
        for name in ("states", "uses"):
            rows = CATALOG[name]
            self.assertTrue(all(row["label"] and row["meaning"] for row in rows.values()))
            self.assertEqual(len({row["label"].casefold() for row in rows.values()}), len(rows))
        self.assertEqual(list(CATALOG["states"]), ["planned", "active", "phasing-out", "dormant", "archived", "retired"])
        # What lasts and what the clock says are two levels, and no word stands in both.
        self.assertEqual(list(CATALOG["now"]), ["running", "resting", "on-demand", "maintenance"])
        self.assertFalse(set(CATALOG["now"]) & set(CATALOG["states"]))

    def test_questions(self):
        """Every question says what it changes, what counts as an answer and what never does, and when to ask again."""
        rows = json.loads((Path(__file__).with_name("questions.json")).read_text(encoding="utf-8"))["questions"]
        for key,row in rows.items():
            self.assertTrue(all(row[k] for k in ("label","ask","changes","evidence","never")), key)
            self.assertTrue("{name}" in row["ask"] and row["ask"].endswith("?"), key)
            self.assertEqual(row["kind"] == "choice", "choices" in row, key)
            self.assertNotIn("unknown", row.get("choices", {}), key)
            self.assertTrue(6 <= row["review_months"] <= 36, key)
        self.assertLessEqual(len(rows), 6, "People answer few questions gladly, and many not at all.")
        self.assertIn("repaired it once", rows["help"]["never"])

    def test_versions(self):
        self.data["items"][0]["attributes"]["memory_bytes"] = "8 GB"
        self.data["version"] = "0.1.0"
        validate(self.data)
        self.data["version"] = "0.2.0"
        with self.assertRaises(ValueError):
            validate(self.data)
        self.data["items"][0]["attributes"]["memory_bytes"] = 8589934592
        validate(self.data)

    def test_invalid(self):
        for change in (
            lambda x: x.update(version="next"),
            lambda x: x["items"].append(x["items"][0]),
            lambda x: x["locations"][0].update(parent="dome"),
            lambda x: x["items"][1].update(location="lost"),
            lambda x: x["items"][0]["attributes"].update(port=True),
            lambda x: x["relationships"][0].update(to="missing"),
            lambda x: x["relationships"].append(x["relationships"][0]),
            lambda x: x["items"][0].update(purpose=" "),
            lambda x: x["items"][0].update(extra="rejected"),
        ):
            data = json.loads(json.dumps(self.data))
            change(data)
            with self.assertRaises(ValueError):
                validate(data)
