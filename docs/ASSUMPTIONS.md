# Assumptions

Decisions made without asking, per the brief ("make a sensible call, write it down, keep going").
Newer entries are appended as the build progresses.

## Environment / inputs

1. **`notes/` was not in the empty repo at first.** Candidates found on the machine:
   `~/Downloads/notes` (36 files, original mtimes, messy names such as `scratch.md`, `untitled.md`, a `.txt`)
   and `~/actiontrack/notes` (34 files produced by a generator script from an earlier attempt).
   A `notes (1).zip` later appeared in the repo root and matched `~/Downloads/notes` byte-for-byte in size/listing.
   **Decision:** the Downloads set is the canonical `notes/`. It is committed unmodified and treated as read-only.
   The zip is git-ignored (`*.zip`).
2. **Python 3.11+ was not installed** (system Python is 3.9). Installed Python 3.12 in user space via `uv`
   and used `.venv/`. `requires-python = ">=3.11"`.
3. **`gh` is not installed and no GitHub login exists on this machine**, although the brief says it is. See the
   final report for how the publish step was handled.
4. `mcp` (the Python SDK) must be installed from wheels on this machine (`--only-binary :all:`) because its
   `cryptography` dependency fails to build from source.

## Parsing and data

5. **Missing attendees ⇒ skip** (the brief lists it under malformed notes). Consequence on the real notes:
   `2026-09-23-standup.md` is skipped even though its two items are well-formed. Relaxing this is a one-line
   change in `parser.parse_note_text` if you would rather ingest it with unresolved owners.
6. **`ACTION:` lines and `| Owner | Action | Due |` tables are parsed** although the brief only mentions checkboxes,
   because the real `2026-09-30-q4-offsite.md` contains both as genuine action items.
7. **Checkbox lines are ignored inside blockquotes, fenced code and HTML comments** (real notes use all three to
   carry things that are explicitly *not* agreed actions). Checkboxes anywhere else in a note count, not only under
   an "Action items" heading.
8. **Group owners** (`Everyone`, `Team`, `Someone`, `TBD`, ...) ⇒ `unassigned`. **Multi-owner lines**
   (`Anita & Rahul to ...`) ⇒ one item per owner. `Lena (with Priya) to ...` ⇒ owner Lena only.
9. **A weekday means the next occurrence strictly after the meeting date** ("by Friday" said on a Friday = the
   following Friday). `next <weekday>` = that day in the next Mon–Sun week. `next week` = +7 days.
   `from 9 Oct` is treated as a due date; `for Saturday 10 Oct` is not. `mid-October` = the 15th.
   Yearless dates use the meeting year, rolling to next year when more than 90 days in the past.
10. **A bare trailing `tomorrow`/`today`/`EOD`/`next week`/`end of week|month`** (no `by`) counts as a due date
    (the real notes say "…offsite summary tomorrow"). A bare weekday does not.
11. **Owner not on the attendee list** is stored under their raw name (not guessed, not dropped).
12. **Dedup threshold 0.85** (difflib ratio on normalised text, same resolved owner required). Done is sticky;
    the earliest meeting's wording/source is canonical; a later due date only fills an empty one. Because
    "first wireframes" and "updated wireframes" differ lexically, those two stay separate items.
13. **`list --status open` includes overdue items** (overdue is the subset of open that is past due).
    `--due-before D` is strictly before D and excludes undated items.
14. **Integer item ids** (stable across re-ingest) rather than UUIDs, so `done 12` is easy to type.
15. **No recipient lookup.** The notes contain no email addresses, so drafts have no `To` unless `--to` or a
    JSON people file (`ACTIONTRACK_PEOPLE`, `{"Full Name": "email"}`) is given. Nothing is guessed from names.
16. **Gmail MCP configuration** is by environment variables (`ACTIONTRACK_GMAIL_MCP_COMMAND` for a stdio server or
    `ACTIONTRACK_GMAIL_MCP_URL` for HTTP; optional `ACTIONTRACK_GMAIL_DRAFT_TOOL`, default `create_draft`), using the
    argument shape of the Gmail connector's `create_draft` tool (`to[]`, `subject`, `body`). A configured but
    failing server also falls back to an `.eml` file (not only an unconfigured one).
17. **`ruff` also formats Markdown in recent versions**, which would have rewritten `notes/`; `notes`, `docs`,
    `.claude` and `*.md` are excluded in `pyproject.toml`. Verified `notes/` is byte-identical to the originals.
