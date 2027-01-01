import sqlite3
import tempfile
import unittest
from pathlib import Path
from core.evidence import Store


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "demo.db"
        self.store = Store(self.path)
        self.addCleanup(lambda: self.store.close())
        self.row = dict(source="Star club", service_id="01", name="Night sky")

    def test_order_independent_retry(self):
        first = self.store.ingest([self.row])
        self.assertEqual(first, self.store.ingest([dict(reversed(list(self.row.items())))]))

    def test_separate_sources_preserve_disagreement(self):
        self.store.ingest([self.row, dict(self.row, source="Garden club"),
                           dict(self.row, name="Sky gallery")])
        self.assertEqual([r["name"] for _, r in self.store.evidence("Star club", "01")],
                         ["Night sky", "Sky gallery"])
        self.assertEqual(len(self.store.evidence("Garden club", "01")), 1)

    def test_invalid_batch_rolls_back(self):
        with self.assertRaises(ValueError):
            self.store.ingest([self.row, dict(self.row, serviceId="02")])
        self.assertFalse(self.store.evidence("Star club", "01"))

    def test_no_orphans_or_implicit_approval(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.review(1, "Who?", "Club", "Club", "Volunteer", "confirm")
        oid, = self.store.ingest([self.row])
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.review(oid, "Who?", "Club", "Club", "Volunteer", "automatic")

    def test_review_history_survives_restart(self):
        oid, = self.store.ingest([self.row])
        for team, decision in [("Visitors", "reject"), ("Volunteers", "confirm")]:
            self.store.review(oid, "Who helps?", "Ask the volunteers.", team, "Guide", decision)
        self.store.close()
        self.store = Store(self.path)
        self.assertEqual([r[-1] for r in self.store.reviews(oid)], ["reject", "confirm"])
        self.assertEqual(self.store.reviews(oid)[1][1], "Ask the volunteers.")
