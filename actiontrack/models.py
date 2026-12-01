"""Plain dataclasses shared across modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

UNASSIGNED = "unassigned"
AMBIGUOUS = "ambiguous"


class SkipNote(Exception):
    """Raised by the parser when a note cannot be used; the message is the user-facing reason."""


@dataclass(frozen=True)
class RawItem:
    """One action-item occurrence as found in a note, before owner resolution."""

    owner_tokens: tuple[str, ...]  # empty tuple => no owner
    task: str
    due: date | None
    done: bool
    raw: str  # original line (whitespace-normalised) used for idempotency hashing


@dataclass
class Meeting:
    path: str
    title: str
    date: date
    attendees: list[str]
    items: list[RawItem] = field(default_factory=list)


@dataclass
class Item:
    id: int
    owner: str
    owner_candidates: list[str]
    task: str
    due_date: date | None
    source_file: str
    meeting_date: date
    status: str  # 'open' | 'done'
    sources: list[str] = field(default_factory=list)

    def is_overdue(self, today: date) -> bool:
        return self.status == "open" and self.due_date is not None and self.due_date < today


@dataclass
class IngestSummary:
    parsed: list[str] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (file, reason)
    items_added: int = 0
    duplicates_merged: int = 0
    already_known: int = 0


@dataclass
class Draft:
    owner: str
    to: list[str]
    subject: str
    body: str
