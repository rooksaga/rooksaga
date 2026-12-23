"""Local v0.2 reference store. No network or third-party dependencies."""
import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS observation(
    seq INTEGER PRIMARY KEY,
    source TEXT NOT NULL, external_id TEXT NOT NULL, payload TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(source,external_id,payload)
);
CREATE TABLE IF NOT EXISTS review(
    seq INTEGER PRIMARY KEY,
    observation_id INTEGER NOT NULL REFERENCES observation(seq),
    question TEXT NOT NULL, answer TEXT NOT NULL, proposed TEXT NOT NULL,
    reviewer TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('confirm','reject')),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


def required(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty text")
    return value


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    def ingest(self, rows):
        """Atomically accept flat JSON observations. Return stable evidence IDs."""
        ids = []
        with self.db:
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError("Expected an object")
                source = required(row.get("source"))
                key = required(row.get("service_id", row.get("serviceId")))
                if any(row[k] != key for k in ("service_id", "serviceId") if k in row):
                    raise ValueError("Conflicting service IDs")
                if not any(k in row for k in ("host", "hostname", "name", "dependency",
                                               "depends_on", "documentation")):
                    raise ValueError("Missing observation")
                for k, v in row.items():
                    required(k)
                    required(v)
                args = (source, key, json.dumps(row, sort_keys=True))
                self.db.execute(
                    "INSERT INTO observation(source,external_id,payload) VALUES(?,?,?) "
                    "ON CONFLICT(source,external_id,payload) DO NOTHING", args)
                ids.append(self.db.execute(
                    "SELECT seq FROM observation WHERE source=? AND external_id=? AND payload=?",
                    args).fetchone()[0])
        return ids

    def evidence(self, source, key):
        data = self.db.execute(
            "SELECT seq,payload FROM observation WHERE source=? AND external_id=? ORDER BY seq",
            (source, key))
        return [(seq, json.loads(payload)) for seq, payload in data]

    def review(self, observation_id, question, answer, proposed, reviewer, decision):
        fields = [required(v) for v in (question, answer, proposed, reviewer, decision)]
        with self.db:
            self.db.execute(
                "INSERT INTO review(observation_id,question,answer,proposed,reviewer,decision) "
                "VALUES(?,?,?,?,?,?)", [observation_id, *fields])

    def reviews(self, observation_id):
        return self.db.execute(
            "SELECT question,answer,proposed,reviewer,decision FROM review "
            "WHERE observation_id=? ORDER BY seq", (observation_id,)).fetchall()
