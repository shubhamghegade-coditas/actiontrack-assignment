"""Runs the real tool against the committed notes/ and checks notes/ is left byte-identical."""

import hashlib

import pytest

from actiontrack.ingest import ingest_folder
from actiontrack.store import Store

from .conftest import REAL_NOTES

pytestmark = pytest.mark.skipif(not REAL_NOTES.is_dir(), reason="notes/ not present")


def digest():
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(REAL_NOTES.iterdir())
    }


def test_real_notes_ingest_and_notes_untouched():
    before = digest()
    store = Store(":memory:")
    s = ingest_folder(store, REAL_NOTES)
    assert len(s.parsed) == 30
    assert dict(s.skipped) == {
        "2026-09-09-notes-final-v2.md": "empty file",
        "2026-09-19-offsite-draft.txt": "not a .md file",
        "2026-09-23-standup.md": "missing attendees",
        "2026-10-03-sales-pipeline.md": "unparseable date 'sometime last week'",
        "scratch.md": "not valid UTF-8",
        "untitled.md": "missing date",
    }
    assert (s.items_added, s.duplicates_merged) == (91, 23)
    again = ingest_folder(store, REAL_NOTES)
    assert (again.items_added, again.duplicates_merged) == (0, 0)
    assert len(store.all_items()) == 91
    assert digest() == before


def test_real_notes_known_items():
    store = Store(":memory:")
    ingest_folder(store, REAL_NOTES)
    items = store.all_items()
    quote = next(i for i in items if i.owner == "Priya Nair" and "revised quote" in i.task)
    assert quote.due_date.isoformat() == "2026-09-04" and quote.status == "done"
    assert len(quote.sources) == 3
    ambiguous = [i for i in items if i.owner == "ambiguous"]
    assert any("hiring plan" in i.task for i in ambiguous)
    tasks = " ".join(i.task for i in items)
    assert "refund affected" in tasks.lower()  # the real action item is kept
    assert "buy hardware tokens" not in tasks.lower()  # commented out
    assert "remediate finding" not in tasks.lower()  # fenced template
    assert sum("Refund affected customers" in i.task for i in items) == 1  # quoted copy ignored
    assert any(i.owner == "unassigned" for i in items)
