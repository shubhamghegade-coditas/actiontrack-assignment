"""Ingest a folder of notes into the store (idempotent)."""

from __future__ import annotations

import hashlib
from datetime import date
from pathlib import Path

from .dedup import SIMILARITY_THRESHOLD, normalize_task, similarity
from .models import IngestSummary, Meeting, RawItem, SkipNote
from .owners import resolve_owner
from .parser import parse_note_file
from .store import Store


def _line_hash(item: RawItem, token: str | None) -> str:
    return hashlib.sha1(f"{item.raw}\0{token or ''}".encode()).hexdigest()


def ingest_folder(store: Store, folder: Path) -> IngestSummary:
    """Parse every file in ``folder`` and merge its action items into ``store``.

    Raises NotADirectoryError if ``folder`` is not a directory; never raises for bad notes.
    """
    folder = Path(folder)
    if not folder.is_dir():
        raise NotADirectoryError(str(folder))
    summary = IngestSummary()
    meetings: list[Meeting] = []
    for path in sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")):
        try:
            meetings.append(parse_note_file(path))
        except SkipNote as exc:
            summary.skipped.append((path.name, str(exc)))
        except Exception as exc:  # one bad file must never abort the run
            summary.skipped.append((path.name, f"internal parse error: {type(exc).__name__}"))
    meetings.sort(key=lambda m: (m.date, m.path))
    for meeting in meetings:
        summary.parsed.append(meeting.path)
        for raw in meeting.items:
            for token in raw.owner_tokens or (None,):
                _ingest_occurrence(store, meeting, raw, token, summary)
    store.commit()
    return summary


def _ingest_occurrence(
    store: Store, meeting: Meeting, raw: RawItem, token: str | None, summary: IngestSummary
) -> None:
    line_hash = _line_hash(raw, token)
    if store.has_source(meeting.path, line_hash):
        summary.already_known += 1
        return
    owner = resolve_owner(token, meeting.attendees)
    norm = normalize_task(raw.task)

    best_id, best_row, best_score = None, None, 0.0
    for row in store.candidates(owner.key):
        score = similarity(norm, row["norm_key"])
        if score >= SIMILARITY_THRESHOLD and score > best_score and norm:
            best_id, best_row, best_score = row["id"], row, score

    if best_id is None or best_row is None:
        item_id = store.add_item(
            owner=owner.owner,
            candidates=owner.candidates,
            owner_key=owner.key,
            task=raw.task,
            norm_key=norm,
            due=raw.due,
            source_file=meeting.path,
            meeting_date=meeting.date,
            done=raw.done,
        )
        store.add_source(item_id, meeting.path, meeting.date, line_hash, raw.raw)
        summary.items_added += 1
        return

    store.add_source(best_id, meeting.path, meeting.date, line_hash, raw.raw)
    if meeting.date < date.fromisoformat(best_row["meeting_date"]):
        store.update_canonical(
            best_id,
            task=raw.task,
            norm_key=norm,
            source_file=meeting.path,
            meeting_date=meeting.date,
        )
    if best_row["due_date"] is None and raw.due is not None:
        store.set_due(best_id, raw.due)
    if raw.done:
        store.mark_done(best_id)
    summary.duplicates_merged += 1
