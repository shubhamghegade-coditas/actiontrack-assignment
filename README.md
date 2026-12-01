# actiontrack

Meeting notes pile up as markdown, action items get lost, and follow-ups get written late or never.
`actiontrack` reads your notes, tracks the action items in a local SQLite database, and **drafts** (never sends)
follow-up emails for you to review in Gmail.

- Parses `- [ ] Priya to send the revised quote by Friday` style checkboxes (plus `ACTION:` lines and Owner/Action tables).
- Resolves due dates against the meeting date (`by Friday` in a note dated Tue 2026-03-03 becomes `2026-03-06`).
- Idempotent ingest; the same item repeated across meetings collapses into one record (fuzzy match).
- Handles messy input: bad dates, empty/binary files, broken front matter, two people named Priya...
- Follow-ups are Gmail **drafts** only. There is no send code path, and a test enforces it.

Design: [`docs/SDD.md`](docs/SDD.md) · Decisions made along the way: [`docs/ASSUMPTIONS.md`](docs/ASSUMPTIONS.md)

## Install

Requires Python 3.11+.

```bash
git clone <this repo> && cd actiontrack
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
actiontrack --help
```

If `pip` tries to compile `cryptography` (a dependency of `mcp`) and fails, install wheels only:
`pip install --only-binary :all: mcp` first.

The database lives at `~/.actiontrack/actiontrack.db`. Override with `--db PATH` or `ACTIONTRACK_DB`
(the flag wins). Use a scratch DB while experimenting: `export ACTIONTRACK_DB=/tmp/try.db`.

## Usage

### `actiontrack ingest <folder>`

Parses every note in the folder, never crashes on bad ones, and prints a summary. Safe to re-run.

```console
$ actiontrack ingest notes/
Ingest summary
  Files parsed:       30
  Files skipped:      6
    - 2026-09-09-notes-final-v2.md: empty file
    - 2026-09-19-offsite-draft.txt: not a .md file
    - 2026-09-23-standup.md: missing attendees
    - 2026-10-03-sales-pipeline.md: unparseable date 'sometime last week'
    - scratch.md: not valid UTF-8
    - untitled.md: missing date
  Items added:        91
  Duplicates merged:  23

$ actiontrack ingest notes/        # second run: nothing changes
Ingest summary
  Files parsed:       30
  Files skipped:      6
    - 2026-09-09-notes-final-v2.md: empty file
    - 2026-09-19-offsite-draft.txt: not a .md file
    - 2026-09-23-standup.md: missing attendees
    - 2026-10-03-sales-pipeline.md: unparseable date 'sometime last week'
    - scratch.md: not valid UTF-8
    - untitled.md: missing date
  Items added:        0
  Duplicates merged:  0
  Already known:      114 (unchanged since last ingest)
```

Skipped reasons: `not a .md file`, `empty file`, `not valid UTF-8`, `broken front matter`,
`missing date`, `unparseable date '...'`, `missing attendees`.

### `actiontrack list`

```bash
actiontrack list                                   # everything, sorted by due date (undated last)
actiontrack list --owner "Priya Nair"              # full name or unique prefix
actiontrack list --status open|done|overdue        # `open` includes overdue; overdue is computed
actiontrack list --due-before 2026-10-15           # strictly before; undated items excluded
actiontrack list --status overdue --today 2026-10-08   # deterministic "today"
```

Overdue = open **and** has a due date **before** today (computed, never stored; due today is not overdue).
Items with no due date are never overdue. Ambiguous and unassigned owners are flagged with a warning sign.
Real output from the sample notes:

```console
$ actiontrack list --status overdue --today 2026-10-08
┏━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━━┳━━━━━━┓
┃ ID ┃ Owner                                  ┃ Task                                  ┃ Due        ┃ Status  ┃ Meeting    ┃ Seen ┃
┡━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━━╇━━━━━━┩
│ 3  │ Anita Desai                            │ Share first wireframes                │ 2026-09-03 │ overdue │ 2026-09-01 │ 1    │
│ 5  │ Rahul Mehta                            │ Open the repo access request          │ 2026-09-03 │ overdue │ 2026-09-02 │ 1    │
│ 8  │ Rahul Verma                            │ Review the schema mapping doc         │ 2026-09-07 │ overdue │ 2026-09-03 │ 2    │
│ 11 │ Rahul Mehta                            │ Finish login screen                   │ 2026-09-09 │ overdue │ 2026-09-08 │ 1    │
│ 9  │ Priya Shah                             │ Draft the test plan for invoice       │ 2026-09-11 │ overdue │ 2026-09-03 │ 1    │
│    │                                        │ rounding                              │            │         │            │      │
│ 13 │ Karan Joshi                            │ Send the vendor invoice list          │ 2026-09-11 │ overdue │ 2026-09-09 │ 1    │
│ 15 │ Lena Fischer                           │ Pull Acme's usage report for the last │ 2026-09-11 │ overdue │ 2026-09-10 │ 1    │
│    │                                        │ 6 months                              │            │         │            │      │
│ 16 │ Karan Joshi                            │ Confirm discount ceiling with the CFO │ 2026-09-14 │ overdue │ 2026-09-10 │ 1    │
│ 23 │ Anita Desai                            │ Share updated wireframes              │ 2026-09-17 │ overdue │ 2026-09-15 │ 2    │
│ 26 │ Meera Iyer                             │ Update the pipeline sheet             │ 2026-09-18 │ overdue │ 2026-09-16 │ 1    │
│ 25 │ Lena Fischer                           │ Draft the case study outline          │ 2026-09-21 │ overdue │ 2026-09-16 │ 1    │
│ 27 │ ⚠ ambiguous: Priya Nair | Priya Shah   │ Sign off the cutover checklist        │ 2026-09-21 │ overdue │ 2026-09-17 │ 1    │
│ 29 │ Anita Desai                            │ Audit colour contrast on the          │ 2026-09-21 │ overdue │ 2026-09-18 │ 1    │
│    │                                        │ dashboard                             │            │         │            │      │
│ 28 │ Sam Okafor                             │ Run the dry-run migration on staging  │ 2026-09-22 │ overdue │ 2026-09-17 │ 1    │
│ 35 │ Sam Okafor                             │ Write the postmortem                  │ 2026-09-22 │ overdue │ 2026-09-21 │ 1    │
│ 24 │ Rahul Mehta                            │ Fix the pagination bug                │ 2026-09-23 │ overdue │ 2026-09-15 │ 2    │
│ 30 │ Anita Desai                            │ Agree on the component API            │ 2026-09-23 │ overdue │ 2026-09-18 │ 1    │
│ 31 │ Rahul Mehta                            │ Agree on the component API            │ 2026-09-23 │ overdue │ 2026-09-18 │ 1    │
│ 32 │ Lena Fischer                           │ Collect user feedback on the          │ 2026-09-25 │ overdue │ 2026-09-18 │ 1    │
│    │                                        │ prototype                             │            │         │            │      │
│ 36 │ Rahul Verma                            │ Add idempotency keys to the payment   │ 2026-09-25 │ overdue │ 2026-09-21 │ 1    │
│    │                                        │ call                                  │            │         │            │      │
│ 37 │ Priya Shah                             │ Add a regression test for double      │ 2026-09-25 │ overdue │ 2026-09-21 │ 1    │
│    │                                        │ charge                                │            │         │            │      │
│ 21 │ Rahul Verma                            │ Estimate the SSO work                 │ 2026-09-28 │ overdue │ 2026-09-14 │ 2    │
│ 40 │ Priya Shah                             │ Triage the open bug list              │ 2026-09-28 │ overdue │ 2026-09-25 │ 1    │
│ 22 │ Lena Fischer                           │ Collect 5 customer quotes for the     │ 2026-09-30 │ overdue │ 2026-09-14 │ 2    │
│    │                                        │ landing page                          │            │         │            │      │
│ 42 │ Karan Joshi                            │ Send Acme the revised pricing sheet   │ 2026-10-01 │ overdue │ 2026-09-28 │ 1    │
│ 45 │ Priya Shah                             │ Run the invoice rounding tests        │ 2026-10-01 │ overdue │ 2026-09-29 │ 1    │
│ 57 │ Karan Joshi                            │ Circulate the offsite summary         │ 2026-10-01 │ overdue │ 2026-09-30 │ 1    │
│ 41 │ Rahul Verma                            │ Fix the top three critical bugs       │ 2026-10-02 │ overdue │ 2026-09-25 │ 1    │
│ 44 │ Priya Nair                             │ Prepare the renewal one-pager         │ 2026-10-02 │ overdue │ 2026-09-28 │ 2    │
│ 54 │ ⚠ ambiguous: Rahul Mehta | Rahul Verma │ Prepare the architecture overview     │ 2026-10-02 │ overdue │ 2026-09-30 │ 1    │
│ 59 │ Priya Nair                             │ Share the Q4 roadmap draft            │ 2026-10-02 │ overdue │ 2026-09-30 │ 1    │
│ 49 │ Meera Iyer                             │ Finalise the Q4 sales targets         │ 2026-10-03 │ overdue │ 2026-09-30 │ 1    │
│ 50 │ Karan Joshi                            │ Validate targets against the budget   │ 2026-10-05 │ overdue │ 2026-09-30 │ 1    │
│ 61 │ Anita Desai                            │ Hand over final designs to dev        │ 2026-10-06 │ overdue │ 2026-10-01 │ 1    │
│ 55 │ ⚠ unassigned                           │ Submit their Q4 goals                 │ 2026-10-07 │ overdue │ 2026-09-30 │ 1    │
│ 64 │ Meera Iyer                             │ Share the Q4 pipeline forecast        │ 2026-10-07 │ overdue │ 2026-10-02 │ 1    │
└────┴────────────────────────────────────────┴───────────────────────────────────────┴────────────┴─────────┴────────────┴──────┘
36 items: 36 open (36 overdue), 0 done
⚠ 3 item(s) have no owner or an ambiguous owner and cannot be followed up.
```

### `actiontrack done <id>`

```console
$ actiontrack done 28
Item 28 marked done
$ actiontrack done 9999
No item with id 9999. Run `actiontrack list` to see valid ids.
```

### `actiontrack followup <owner>` / `--all`

Drafts one email per owner covering their open items, **overdue first**. `<owner>` is a full name or a unique
prefix; an ambiguous prefix is reported, not guessed.

```bash
actiontrack followup "Sam Okafor" --dry-run          # print the email; touch nothing
actiontrack followup "Sam Okafor" --to sam@example.com   # create the Gmail draft
actiontrack followup --all                           # one draft per owner with open items
actiontrack followup --all --dry-run
```

```console
$ actiontrack followup "Sam Okafor" --dry-run --today 2026-10-08
----- DRAFT for Sam Okafor (dry run: nothing created) -----
To: (no recipient set)
Subject: Action items follow-up: 11 open (2 overdue)

Hi Sam,

Quick follow-up on the action items from our recent meetings. Here is where things stand:

Overdue (2)
  - [#28] Run the dry-run migration on staging (was due 2026-09-22, 16 days overdue; from 2026-09-17 meeting)
  - [#35] Write the postmortem (was due 2026-09-22, 16 days overdue; from 2026-09-21 meeting)

Open (9)
  - [#63] Cut cloud costs by 10% — proposal (due 2026-10-09; from 2026-10-02 meeting)
  - [#75] Confirm rollback plan (due 2026-10-09; from 2026-10-08 meeting)
  - [#52] Propose the on-call rotation (due 2026-10-15; from 2026-09-30 meeting)
  - [#76] Enable MFA on all admin accounts (due 2026-10-16; from 2026-10-09 meeting)
  - [#83] Decommission the old billing DB (due 2026-10-30; from 2026-10-12 meeting)
  - [#6] Share the VPN guide (no due date; from 2026-09-02 meeting)
  - [#10] Snapshot the production DB before cutover (no due date; from 2026-09-03 meeting)
  - [#47] Schedule cutover for Saturday 10 Oct (no due date; from 2026-09-29 meeting)
  - [#70] Set up uptime monitoring (no due date; from 2026-10-06 meeting)

If anything is already done, blocked, or needs a new date, just reply and I'll update the tracker.

Thanks!
----------------------------------------

$ actiontrack followup Priya --dry-run
'Priya' is ambiguous: it matches Priya Nair and Priya Shah. Use the full name to choose one.
```

- **Unassigned items** (no owner, or `Everyone`/`TBD`) cannot be followed up. `followup unassigned` and
  `followup --all` say so explicitly and list the item ids, instead of failing silently. Ambiguous-owner items are
  reported the same way.
- Recipients: the notes contain no emails, so pass `--to` (single owner) or point `ACTIONTRACK_PEOPLE` at a JSON file
  such as `{"Sam Okafor": "sam@example.com"}`. Nothing is guessed from names.
- **Fallback:** if no Gmail MCP server is configured (or it fails), the draft is printed and saved as
  `drafts/<owner>-<date>.eml` (`--drafts-dir` to change) with a message explaining why. It never crashes.

## Connecting the Gmail MCP server

`followup` creates drafts through an MCP server that exposes a **create-draft tool**. Configure it with
environment variables:

| Variable | Meaning |
|---|---|
| `ACTIONTRACK_GMAIL_MCP_COMMAND` | Command that launches a Gmail MCP server over stdio, e.g. `"<command that starts your Gmail MCP server>"` |
| `ACTIONTRACK_GMAIL_MCP_URL` | Alternative: URL of a streamable-HTTP MCP server |
| `ACTIONTRACK_GMAIL_DRAFT_TOOL` | Tool name, default `create_draft` (must contain `create` and `draft`, never `send`) |

```bash
export ACTIONTRACK_GMAIL_MCP_COMMAND="<your gmail mcp server command>"
actiontrack followup --all
```

The client lists the server's tools, then calls only the draft tool with `to` (if known), `subject` and a plain-text
`body`, the same shape as the Gmail connector's `create_draft`. The server handles Gmail authentication itself
(for example, credentials it stored when you authorised it); this client does not do OAuth. Open Gmail
**Drafts** to review and send manually. The MCP path is exercised in the test-suite against a real local MCP
server over stdio, but it has not been run against a live Gmail account.

In Claude Code with the Gmail connector available you can also ask Claude to run `actiontrack followup --dry-run`
and create the drafts for you; see the `draft-followup-email` skill.

### The never-send guarantee

No module references a send endpoint; the MCP client can only call the single configured create-draft tool; a
tool name containing `send` is refused; the fallback writes a file and imports no SMTP code. `tests/test_never_send.py`
scans the source, drives the client against a real MCP server that also offers a decoy `send_message` tool (and
asserts it is never called), and checks `smtplib` is never imported.

## Date resolution

Hand-written and deterministic (no clock reads; anchored on the meeting date). Examples for a meeting on Tue 2026-03-03:

| Phrase | Resolves to |
|---|---|
| `by Friday` | 2026-03-06 |
| `by tomorrow`, `EOD`, `EOD tomorrow` | 2026-03-04, 2026-03-03, 2026-03-04 |
| `by next Tuesday` | 2026-03-10 |
| `by end of next week` | 2026-03-13 |
| `by end of month` | 2026-03-31 |
| `by 10 Mar`, `by Mar 10th`, `by 2026-03-10` | 2026-03-10 |
| `by mid-April` | 2026-04-15 |

Full rules, including year rollover and weekday semantics: SDD section 6.3.

## Development

```bash
pytest -q                     # all tests, no network
ruff check . && ruff format --check .
```

Layout: `actiontrack/` (`dates`, `parser`, `owners`, `dedup`, `store`, `ingest`, `composer`, `drafts`, `cli`),
`tests/` (fixtures in `tests/fixtures/`), `notes/` (read-only sample input, never edited), `.claude/skills/`
(project skills), `CLAUDE.md` (guidance for Claude Code sessions).

## Known limitations

See SDD section 13. Highlights: only checkbox/`ACTION:`/table items are recognised; edited notes are not retracted;
numeric dates like `10/09/2026` are rejected as ambiguous; a note without an attendee list is skipped.
