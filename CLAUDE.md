# CLAUDE.md

Guidance for Claude Code sessions working in this repo.

## Overview

`actiontrack` is a Python 3.11+ CLI that ingests markdown meeting notes, tracks checkbox action items in SQLite,
and drafts (never sends) follow-up emails as Gmail drafts through an MCP connector.
Full design: [`docs/SDD.md`](docs/SDD.md). Decisions made without asking: [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md).

## Hard rules

1. **NEVER send email.** No code path may call a send endpoint (`send_message`, SMTP, `drafts.send`, ...).
   Only the create-draft tool is allowed. `tests/test_never_send.py` enforces this; do not weaken it.
2. **NEVER modify anything in `notes/`.** It is read-only test input. New parser fixtures go in `tests/fixtures/`.
3. **Always add tests for parser/date/owner/dedup changes**, including a fixture for the new format.
4. Keep `ruff check` and `ruff format --check` clean and `pytest` green before committing.
5. Conventional commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`).

## Setup / run / test

```bash
python3.12 -m venv .venv && source .venv/bin/activate   # any Python >= 3.11
pip install -e ".[dev]"                                  # `mcp` may need: pip install --only-binary :all: mcp
actiontrack ingest notes/                                # uses ~/.actiontrack/actiontrack.db unless --db / ACTIONTRACK_DB
actiontrack list --status overdue --today 2026-10-20
pytest -q
ruff check . && ruff format --check .
```

Use `--db /tmp/x.db` (or `ACTIONTRACK_DB`) when experimenting so the real DB is untouched.

## Code layout

`actiontrack/`: `models.py`, `dates.py` (hand-written date resolver), `parser.py`, `owners.py`, `dedup.py`,
`store.py` (SQLite), `ingest.py`, `composer.py` (email text), `drafts.py` (DraftClient + implementations),
`cli.py` (Typer; only module doing I/O to stdout/env/clock). `tests/` mirrors the modules; fixtures in `tests/fixtures/`.

## Conventions

- Pure functions in the core; inject `today` / paths; no hidden clock reads below `cli.py`.
- Type hints everywhere, dataclasses for records, `from __future__ import annotations`.
- Malformed input never raises out of ingest: raise `SkipNote(reason)` in the parser and report it.
- Dates are `datetime.date`, stored as ISO strings. Overdue is computed, never stored.
- Don't add dependencies without need: runtime deps are typer, rich, mcp only.

## Skills (`.claude/skills/`)

- `parse-meeting-notes` — note structure, extending the parser, adding fixture + test.
- `draft-followup-email` — template, tone, overdue-first ordering, never-send rule, Gmail MCP draft tool.
- `triage-action-items` — ingest/list/done workflow and standup summary.
