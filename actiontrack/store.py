"""SQLite persistence. All SQL lives here."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

from .models import AMBIGUOUS, Item

SCHEMA_VERSION = 1
SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  owner            TEXT NOT NULL,
  owner_candidates TEXT,
  owner_key        TEXT NOT NULL,
  task             TEXT NOT NULL,
  norm_key         TEXT NOT NULL,
  due_date         TEXT,
  source_file      TEXT NOT NULL,
  meeting_date     TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('open','done')),
  done_at          TEXT,
  created_at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  item_id      INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  source_file  TEXT NOT NULL,
  meeting_date TEXT NOT NULL,
  line_hash    TEXT NOT NULL,
  raw_text     TEXT NOT NULL,
  UNIQUE (source_file, line_hash)
);
CREATE INDEX IF NOT EXISTS idx_items_owner ON items(owner);
CREATE INDEX IF NOT EXISTS idx_items_owner_key ON items(owner_key);
"""


class StoreError(Exception):
    """Database could not be opened or written (user-facing message)."""


class Store:
    def __init__(self, path: Path | str, clock: Callable[[], datetime] = datetime.now):
        self.path = Path(path)
        self._clock = clock
        try:
            if str(path) != ":memory:":
                self.path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(path))
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.executescript(SCHEMA)
            self.conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.conn.commit()
        except (OSError, sqlite3.Error) as exc:
            raise StoreError(f"Cannot open database at {path}: {exc}") from exc

    def close(self) -> None:
        self.conn.close()

    def _now(self) -> str:
        return self._clock().isoformat(timespec="seconds")

    # ------------------------------------------------------------ writes

    def has_source(self, source_file: str, line_hash: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sources WHERE source_file=? AND line_hash=?", (source_file, line_hash)
        ).fetchone()
        return row is not None

    def add_item(
        self,
        *,
        owner: str,
        candidates: list[str],
        owner_key: str,
        task: str,
        norm_key: str,
        due: date | None,
        source_file: str,
        meeting_date: date,
        done: bool,
    ) -> int:
        now = self._now()
        cur = self.conn.execute(
            "INSERT INTO items (owner, owner_candidates, owner_key, task, norm_key, due_date,"
            " source_file, meeting_date, status, done_at, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                owner,
                json.dumps(candidates) if owner == AMBIGUOUS else None,
                owner_key,
                task,
                norm_key,
                due.isoformat() if due else None,
                source_file,
                meeting_date.isoformat(),
                "done" if done else "open",
                now if done else None,
                now,
            ),
        )
        return int(cur.lastrowid or 0)

    def add_source(
        self, item_id: int, source_file: str, meeting_date: date, line_hash: str, raw: str
    ) -> None:
        self.conn.execute(
            "INSERT INTO sources (item_id, source_file, meeting_date, line_hash, raw_text)"
            " VALUES (?,?,?,?,?)",
            (item_id, source_file, meeting_date.isoformat(), line_hash, raw),
        )

    def update_canonical(
        self, item_id: int, *, task: str, norm_key: str, source_file: str, meeting_date: date
    ) -> None:
        self.conn.execute(
            "UPDATE items SET task=?, norm_key=?, source_file=?, meeting_date=? WHERE id=?",
            (task, norm_key, source_file, meeting_date.isoformat(), item_id),
        )

    def set_due(self, item_id: int, due: date) -> None:
        self.conn.execute("UPDATE items SET due_date=? WHERE id=?", (due.isoformat(), item_id))

    def mark_done(self, item_id: int) -> str:
        """Mark done. Returns 'done' (newly), 'already' or 'missing'."""
        row = self.conn.execute("SELECT status FROM items WHERE id=?", (item_id,)).fetchone()
        if row is None:
            return "missing"
        if row["status"] == "done":
            return "already"
        self.conn.execute(
            "UPDATE items SET status='done', done_at=? WHERE id=?", (self._now(), item_id)
        )
        self.conn.commit()
        return "done"

    def commit(self) -> None:
        self.conn.commit()

    # ------------------------------------------------------------ reads

    def candidates(self, owner_key: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT id, norm_key, due_date, meeting_date, status FROM items WHERE owner_key=?"
            " ORDER BY id",
            (owner_key,),
        ).fetchall()

    def _to_item(self, row: sqlite3.Row, sources: list[str]) -> Item:
        return Item(
            id=row["id"],
            owner=row["owner"],
            owner_candidates=json.loads(row["owner_candidates"] or "[]"),
            task=row["task"],
            due_date=date.fromisoformat(row["due_date"]) if row["due_date"] else None,
            source_file=row["source_file"],
            meeting_date=date.fromisoformat(row["meeting_date"]),
            status=row["status"],
            sources=sources,
        )

    def all_items(self) -> list[Item]:
        src: dict[int, list[str]] = {}
        for r in self.conn.execute(
            "SELECT item_id, source_file FROM sources ORDER BY meeting_date, source_file, id"
        ):
            files = src.setdefault(r["item_id"], [])
            if r["source_file"] not in files:
                files.append(r["source_file"])
        rows = self.conn.execute("SELECT * FROM items ORDER BY id").fetchall()
        return [self._to_item(r, src.get(r["id"], [])) for r in rows]

    def get_item(self, item_id: int) -> Item | None:
        return next((i for i in self.all_items() if i.id == item_id), None)
