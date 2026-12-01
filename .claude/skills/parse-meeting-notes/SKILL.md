---
name: parse-meeting-notes
description: Use when working on how actiontrack reads meeting-note markdown files — understanding note structure, extending the parser or date/owner rules for a new note format, or adding a parser fixture and test. Trigger on parser bugs, "this note isn't parsed", new header/date/owner/checkbox formats.
---

# Parsing meeting notes

Authoritative description: `docs/SDD.md` §3 (observed formats), §6 (rules), §7 (owners). Code: `actiontrack/parser.py`,
`dates.py`, `owners.py`.

## Note structure

- Metadata is either header lines (`Date: …`, `Attendees: A, B`, usually under `# Meeting: Title`) or `---` front
  matter (`date:`, `attendees: [A, B]`).
- Action items are checkbox lines `- [ ] Owner to task by <due>` (`-`, `*`, `+`; `[x]`/`[X]` = done), also
  `ACTION:` lines and Owner/Action tables.
- Ignored: blockquotes (`>`), fenced code, HTML comments.
- A note is **skipped** (never crashes ingest) when: not `.md`, empty, not UTF-8, broken front matter, missing or
  unparseable date, missing attendees. Skips are raised as `SkipNote("reason")` and shown in the ingest summary.

## Extending for a new format

1. Look at real examples first (`notes/` — read-only!). Add the variation to the SDD §3 table.
2. Write the failing test + fixture first (below).
3. Change the smallest layer: metadata → `parser._read_metadata` (`_read_header` / `_read_front_matter`); item line → `parser.split_item`;
   date phrase → `dates.resolve_due` (keep it pure; `meeting_date` is the only anchor); owner → `owners.py`.
4. Never guess: if a date/owner can't be resolved, leave due empty / owner `unassigned`.
5. Run `pytest -q` and `ruff check .`.

## Adding a fixture and test

- Put a tiny note in `tests/fixtures/<case>.md` (never in `notes/`). Keep it minimal, one variation per file.
- Add a test in `tests/test_parser.py` (or `test_dates.py` for phrases) asserting the parsed items or the skip reason:

```python
def test_new_variation(fixture):
    meeting = parse_note_file(fixture("new_variation.md"))
    assert [(i.owner_tokens, i.task, i.due) for i in meeting.items] == [
        (("Sam",), "Ship it", date(2026, 3, 6))
    ]
```

- Date phrases: add a row to the parametrised table in `tests/test_dates.py` (include the weekday of the meeting date).
