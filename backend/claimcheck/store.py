"""Keep checks in a single SQLite file."""

from __future__ import annotations

import json
import sqlite3
import uuid
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS checks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sensitivity TEXT NOT NULL,
    report TEXT NOT NULL,
    sources TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sentences (
    check_id TEXT NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
    id INTEGER NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (check_id, id)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self._path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, title: str, report: str, sources: list[str], sensitivity: str, sentences: list[dict]) -> str:
        check_id = uuid.uuid4().hex[:12]
        with self._connect() as db:
            db.execute(
                "INSERT INTO checks VALUES (?, ?, ?, ?, ?, ?)",
                (check_id, title, datetime.now(UTC).isoformat(), sensitivity, report, json.dumps(sources)),
            )
            db.executemany(
                "INSERT INTO sentences VALUES (?, ?, ?)", [(check_id, s["id"], json.dumps(s)) for s in sentences]
            )
        return check_id

    def get(self, check_id: str) -> dict | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM checks WHERE id = ?", (check_id,)).fetchone()
            if row is None:
                return None
            rows = db.execute("SELECT body FROM sentences WHERE check_id = ? ORDER BY id", (check_id,)).fetchall()
        return {**dict(row), "sources": json.loads(row["sources"]), "sentences": [json.loads(r["body"]) for r in rows]}

    def list(self, limit: int = 50) -> list[dict]:
        with self._connect() as db:
            checks = db.execute(
                "SELECT id, title, created_at, sources FROM checks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            verdicts: dict[str, Counter] = {c["id"]: Counter() for c in checks}
            for r in db.execute("SELECT check_id, json_extract(body, '$.verdict') AS verdict FROM sentences"):
                if r["check_id"] in verdicts:
                    verdicts[r["check_id"]][r["verdict"]] += 1
        return [{**dict(c), "sources": json.loads(c["sources"]), "counts": dict(verdicts[c["id"]])} for c in checks]

    def update_sentence(self, check_id: str, sentence_id: int, **changes: object) -> dict | None:
        """Merge changes inside the database so that two writers cannot erase each other's fields."""
        with self._connect() as db:
            cursor = db.execute(
                "UPDATE sentences SET body = json_patch(body, ?) WHERE check_id = ? AND id = ?",
                (json.dumps(changes), check_id, sentence_id),
            )
            if not cursor.rowcount:
                return None
            row = db.execute("SELECT body FROM sentences WHERE check_id = ? AND id = ?", (check_id, sentence_id))
            body = json.loads(row.fetchone()["body"])
        return {"opinion": None, "review": None, **body}

    def delete(self, check_id: str) -> bool:
        with self._connect() as db:
            return db.execute("DELETE FROM checks WHERE id = ?", (check_id,)).rowcount > 0
