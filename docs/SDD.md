# actiontrack — Software Design Document

Status: approved for implementation · Python 3.11+ · Last updated 2026-12-01

## 1. Problem

Team meeting notes accumulate as markdown files. Action items buried in them get lost, and follow-up
emails are written late or never. `actiontrack` is a small CLI that reads the notes, tracks action items
in a local database, and drafts (never sends) follow-up emails for human review.

## 2. Goals and non-goals

**Goals**

- Ingest a folder of notes, extract checkbox action items, resolve relative due dates to real dates.
- Idempotent ingest; duplicate items repeated across meetings collapse into one record.
- List / filter / complete items; overdue is computed, not stored.
- Draft one follow-up email per owner as a **Gmail draft** via an MCP connector, with safe fallbacks.
- Never crash on messy input; always tell the user what was skipped and why.
- Deterministic and fully testable (clock injectable, Gmail behind an interface).

**Non-goals**

- Sending email, in any form. There is no send code path (see §10).
- Editing notes. `notes/` is read-only input; ingest never writes to it.
- Natural-language understanding beyond the documented date/owner grammar (no LLM in the loop).
- Multi-user sync, a web UI, calendar integration, recurring-task modelling.
- Resolving email addresses from names (an optional people file is supported, nothing is guessed).

## 3. Observed note formats

Derived from reading all 36 files in `notes/` (not guessed). Variations the parser must handle:

| # | Variation | Example file(s) | Handling |
|---|-----------|-----------------|----------|
| F1 | Header lines `Date:` / `Attendees:` under a `# Meeting: Title` heading | most files | primary format |
| F2 | YAML-ish front matter (`---` … `---`) with `title`, `date`, `attendees: [A, B]` | `2026-09-16-standup`, `2026-09-30-standup` | parsed by a tiny built-in reader (no PyYAML) |
| F3 | Date as ISO `2026-09-09`, as `9 September 2026`, or `Monday, 14 September 2026` | `09-09-qa-standup`, `09-14-onboarding…` | `dates.parse_absolute` |
| F4 | Unparseable date: `sometime last week` | `2026-10-03-sales-pipeline` | skipped: *unparseable date* |
| F5 | No `Attendees:` line | `2026-09-23-standup` | skipped: *missing attendees* (per brief) |
| F6 | No header at all | `untitled.md` | skipped: *missing date* |
| F7 | Empty (0 bytes) | `2026-09-09-notes-final-v2.md` | skipped: *empty file* |
| F8 | Binary / non-UTF-8 (PNG header) with `.md` name | `scratch.md` | skipped: *not valid UTF-8* |
| F9 | Non-markdown extension containing checkbox lines | `2026-09-19-offsite-draft.txt` | skipped: *not a .md file* |
| F10 | CRLF line endings | `2026-10-02-finance-sync` | normalised to `\n` before parsing |
| F11 | Bullet markers `-`, `*`, `+`; `[x]` and `[X]` | `finance-sync`, `q4-offsite` | all accepted |
| F12 | Nested (indented) checkboxes | `q4-offsite` (Karan under Meera) | accepted, indentation ignored |
| F13 | Checkbox lines that are **not** real actions: inside `>` blockquote, inside ``` fenced code, inside `<!-- -->` comment | `incident-review`, `security-review` | ignored |
| F14 | Items outside an "Action items" heading, in long free-form prose | `q4-offsite` | any checkbox line anywhere (outside F13 contexts) counts |
| F15 | Non-checkbox action markers: `ACTION: Karan to …` line and a markdown table `\| Owner \| Action \| Due \|` | `q4-offsite` | supported as extensions (§6.5) |
| F16 | Owner forms: `Priya to`, `Priya N. to`, `@anita:`, `Anita & Rahul to`, `Lena (with Priya) to`, `Everyone to`, `Team to`, `Someone to`, `TBD to`, and items with no owner | `design-review`, `q4-offsite`, `acme-renewal-prep` | §7 |
| F17 | Due forms: `by Friday`, `by Wed`, `by tomorrow`, `by EOD`, `by EOD tomorrow`, `by 10 Sep`, `by Oct 3rd`, `by 2026-09-08`, `by Wed 16 Sep`, `by end of next week`, `by end of month`, `by next Tuesday`, `by mid-October`, `due 15 October`, `from 9 Oct`, `on 2026-10-14`, none | many | §6 |
| F18 | Em dash / trailing commentary inside an item (`… to Acme — by Friday`) | `09-08-quote-portal-weekly` | punctuation stripped from the task |
| F19 | Same item repeated across meetings with wording drift (`the revised quote` vs `revised quote`, `Priya N.`), and later `[x]` completion lines | quote-portal weeklies, billing syncs | §8 |
| F20 | Two people sharing a first name in one meeting (Priya Nair / Priya Shah, Rahul Mehta / Rahul Verma) | `billing-*`, `q4-offsite`, `10-07-standup` | §7 |
| F21 | A stray `notes` directory or other non-file entries | — | ignored (directories are never parsed) |

## 4. Architecture

Pure-function core, thin I/O shell. No module below `cli.py` prints or reads the clock implicitly.

```
actiontrack/
  __init__.py
  models.py      dataclasses: Meeting, RawItem, Item, SkippedFile, IngestSummary, Draft
  dates.py       parse_absolute(), resolve_due(phrase, meeting_date) — hand-written, deterministic
  parser.py      parse_note(path|text) -> Meeting (raises SkipNote(reason)); extract RawItems
  owners.py      resolve_owner(token, attendees) -> OwnerResolution; match_owner_query(query, names)
  dedup.py       normalize_task(), same_item() fuzzy match
  store.py       SQLite access (schema, upsert, query, mark_done)
  ingest.py      ingest_folder(store, folder) -> IngestSummary
  composer.py    build_followup(owner, items, today) -> Draft  (template, ordering)
  drafts.py      DraftClient (Protocol), McpDraftClient, FakeDraftClient, EmlFallbackClient
  cli.py         Typer app; the only module that touches stdout / env / clock
tests/           mirrors modules; tests/fixtures/ holds tiny notes per edge case
```

Data flow: `folder → parser → RawItems → owners → dedup+store → list/done/followup → composer → DraftClient`.

## 5. Data model (SQLite)

Default path `~/.actiontrack/actiontrack.db`; override with `--db` or `ACTIONTRACK_DB` (flag wins).
Parent directory is created on demand. `PRAGMA foreign_keys=ON`; schema version in `PRAGMA user_version`.

```sql
CREATE TABLE items (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  owner            TEXT NOT NULL,       -- full name | 'unassigned' | 'ambiguous' | raw name (non-attendee)
  owner_candidates TEXT,                -- JSON list, only when owner = 'ambiguous'
  owner_key        TEXT NOT NULL,       -- dedup key: lowercased owner, or 'ambiguous:<token>'
  task             TEXT NOT NULL,       -- canonical text (due phrase removed)
  norm_key         TEXT NOT NULL,       -- normalised task used for matching
  due_date         TEXT,                -- ISO date or NULL
  source_file      TEXT NOT NULL,       -- canonical (earliest) source file name
  meeting_date     TEXT NOT NULL,       -- ISO date of the canonical meeting
  status           TEXT NOT NULL CHECK (status IN ('open','done')),
  done_at          TEXT,
  created_at       TEXT NOT NULL
);
CREATE TABLE sources (                  -- every occurrence ever seen
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  item_id      INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  source_file  TEXT NOT NULL,
  meeting_date TEXT NOT NULL,
  line_hash    TEXT NOT NULL,           -- sha1 of the raw (whitespace-normalised) line
  raw_text     TEXT NOT NULL,
  UNIQUE (source_file, line_hash)       -- idempotency guard
);
CREATE INDEX idx_items_owner ON items(owner);
```

`overdue` is **never stored**: `status='open' AND due_date IS NOT NULL AND due_date < today`.
Item ids are integers, stable across re-ingest.

## 6. Parsing and date-resolution rules

### 6.1 Note parsing (`parser.py`)

1. Skip if the file is not `*.md` (reason *not a .md file*), is empty/whitespace-only (*empty file*),
   or fails strict UTF-8 decoding (*not valid UTF-8*). A UTF-8 BOM is tolerated. CRLF → LF.
2. Metadata: if the first non-blank line is `---`, read until the closing `---`; no closing marker →
   skip (*broken front matter*). Otherwise scan the header lines for `Date:` and `Attendees:`
   (case-insensitive keys) before the first `##` section.
3. `date` missing → skip (*missing date*); not parseable by `parse_absolute` → skip (*unparseable date '…'*).
4. `attendees` missing/empty → skip (*missing attendees*). Names split on `,`/`;`, or a `[a, b]` list.
5. Body scan, line by line, tracking state: fenced code blocks (```), HTML comments (`<!-- -->`,
   possibly multi-line). Lines starting with `>` are blockquotes. All three are ignored for items.
6. A checkbox line matches `^\s*[-*+]\s+\[( |x|X)\]\s+(.*)$`. `x`/`X` → done.

### 6.2 Splitting an item line into owner / task / due

`<owner-part> to|will|: <task...> [<due-phrase>]`

- Leading `@name:` → owner token `name`.
- Otherwise owner-part is the text before the first ` to ` / ` will ` (≤ 6 words, otherwise no owner).
- `(with X)` parentheticals are dropped. `A & B` / `A and B` / `A, B` → one item **per owner**.
- Group/placeholder owners `everyone, everybody, team, someone, tbd, anyone, all, nobody` → `unassigned`.
- Due phrase: the right-most match of `(by|due|before|until|on|from)\s+<date-expr>` (also bare
  `due <expr>` and `<expr>` after `results due`). The phrase is removed from the task text.
  If the phrase does not resolve, the task keeps its text and due stays empty (never guessed).

### 6.3 Date resolution (`dates.py`)

`resolve_due(phrase, meeting_date) -> date | None`. Pure, no clock. Case-insensitive, `1st/2nd/3rd/4th` suffixes ok.

| Phrase | Result |
|---|---|
| ISO `2026-09-08`, `2026/09/08` | that date |
| `10 Sep`, `10 September`, `Sep 10`, `Oct 3rd`, `September 9, 2026`, `9 September 2026` | that date; missing year = meeting year, **rolled to next year if > 90 days before the meeting** |
| `Wed 16 Sep` | explicit date wins; weekday ignored |
| `today`, `EOD`, `end of day`, `COB` | meeting date |
| `tomorrow`, `EOD tomorrow` | meeting date + 1 |
| `<weekday>` / `Fri` / `Friday` | next occurrence **strictly after** the meeting date (said on Friday ⇒ next Friday). Tue 2026-03-03 + "Friday" = 2026-03-06 |
| `next <weekday>` | that weekday in the following Mon–Sun week |
| `this <weekday>` | that weekday in the current Mon–Sun week (may equal the meeting date; never earlier — else `None`) |
| `next week` | meeting date + 7 |
| `end of week` / `end of this week` / `EOW` | Friday of the current week (if the meeting is Sat/Sun, the following Friday) |
| `end of next week` | Friday of the following week |
| `end of month` / `EOM` / `end of this month` | last day of the meeting's month |
| `end of next month` | last day of the next month |
| `mid-October`, `mid October`, `mid-month` | the 15th of that (or the meeting's) month |
| `next month` | same day next month, clamped to month length |
| trailing bare `tomorrow`, `today`, `tonight`, `EOD`, `next week`, `end of week/month` with **no** `by`/`on` marker | resolved the same way (`call Acme tomorrow`); a bare weekday (`meet Acme Friday`) is *not* treated as a deadline |
| anything else | `None` |

`parse_absolute(text)` accepts only the absolute rows (used for the meeting date) and returns `None` otherwise.
Numeric `10/09/2026` is rejected as ambiguous (day/month order unknown).

### 6.4 Done items

`[x]` → status `done`. Done is sticky: a later `[ ]` occurrence of the same item never reopens it.

### 6.5 Extensions beyond checkboxes

`ACTION: <text>` lines are parsed exactly like checkbox lines (open). Pipe tables whose header
contains `Owner` and `Action` (optionally `Due`) yield one open item per row, owner/due from cells.

## 7. Owner resolution (`owners.py`)

Input: owner token (`Priya`, `Priya N.`, `anita`, `Priya Shah`) and the meeting's attendee full names.

1. Normalise token (strip `@`, trailing `.`, case-fold). Placeholder tokens → `unassigned`; empty → `unassigned`.
2. Candidates = attendees whose first name equals the token's first word. If the token has more words,
   each extra word must be a prefix of the attendee's remaining name parts (`N.` ⇒ `Nair`; `Nair` ⇒ `Nair`).
3. Exactly 1 candidate → that attendee's **full name**.
   \> 1 → `owner='ambiguous'`, `owner_candidates=[…]` (no guess).
   0 → the raw name, title-cased, kept as-is (the person was not listed as attending; flagged `not an attendee`).
4. `list` renders ambiguous owners as `⚠ ambiguous: Priya Nair | Priya Shah` and unassigned as `unassigned`.

`followup <query>` matches against the distinct resolved owner names: exact full name (case-insensitive) wins;
otherwise a case-insensitive prefix of the full name (`priya n` ⇒ Priya Nair; `nair` is **not** a prefix ⇒ no
match). More than one match ⇒ error listing the candidates, exit code 1, no draft. The candidate set is the distinct
resolved owner names in the database (an owner who only appears as an *ambiguous* candidate is not in it; the
command prints a note when open ambiguous items may also belong to the chosen person). `unassigned` ⇒
clear message that unassigned items cannot be followed up and how to fix (edit the note, re-ingest).

## 8. Deduplication (`dedup.py`)

Two occurrences are the *same item* iff `owner_key` equal **and** their normalised task text is similar.

`normalize_task(text)`: Unicode NFKC, lowercase, drop the owner/due text (already removed), replace punctuation
with spaces, drop stopwords (`the a an to for of and with`), collapse whitespace, strip.

`same_item(a, b)`: `a == b` **or** `difflib.SequenceMatcher(None, a, b).ratio() >= 0.85`.
The threshold is a named constant (`SIMILARITY_THRESHOLD`) with tests on both sides (merges
`send revised quote acme` ↔ `send the revised quote to Acme`; keeps `fix the pagination bug` and
`fix top three critical bugs` apart).

Merge policy on ingest of an occurrence O against existing item I:

- Always record O in `sources` (unique on file + line hash; an already-recorded line is a no-op ⇒ idempotent).
- Canonical text/source/meeting date = the occurrence with the **earliest meeting date** (ties: first seen).
- If I has no due date and O has one ⇒ I takes O's due date. A different due date never overwrites.
- If O is done ⇒ I becomes done (sticky).

Files are ingested in `(meeting_date, filename)` order so "earliest" is deterministic. A merge counts toward
*duplicates merged* in the summary. Matching is O(items-per-owner) per occurrence — fine at this scale.

## 9. CLI spec

Global: `--db PATH` (env `ACTIONTRACK_DB`). Exit codes: 0 ok, 1 user error (unknown id, unknown/ambiguous owner,
unassigned, bad folder, unwritable DB), 2 usage error (bad option/date, missing owner and `--all`).

```
actiontrack ingest <folder>
actiontrack list [--owner NAME] [--status open|done|overdue] [--due-before YYYY-MM-DD] [--today YYYY-MM-DD]
actiontrack done <id>
actiontrack followup <owner> [--dry-run] [--to EMAIL] [--today …] [--drafts-dir drafts]
actiontrack followup --all   [--dry-run] [--today …]
```

- `ingest` summary: files parsed; skipped files with reason; items added; duplicates merged (+ already-known lines).
  A missing folder is a clean error, not a traceback.
- `list`: Rich table `ID | Owner | Task | Due | Status | Meeting | Seen`, overdue shown in red, ambiguous/unassigned
  owners in yellow with ⚠. `--status open` means *stored* status open, so it **includes** overdue items (overdue is
  the subset past due); `done` and `overdue` are as named. `--owner` uses the same matcher as `followup` (exact
  full name, else prefix) and also surfaces ambiguous items whose candidates match; `--due-before D` means due date
  **strictly before** D and excludes undated items. Sorted by due date (empty last), then id.
  Footer line counts open/overdue/done. `--today` defaults to the real date.
- `done <id>`: `Item 12 marked done`; unknown id ⇒ `No item with id 99` exit 1; already done is a no-op message.
- `followup`: see §10. `--all` drafts one email per owner with open items; afterwards reports counts of
  unassigned and ambiguous-owner items that were *not* followed up.

Example: `actiontrack list --status overdue --today 2026-10-20`.

## 10. Gmail draft flow and the never-send guarantee

```
followup → select owner items (overdue first) → composer.build_followup → Draft
        → --dry-run?  print only, no client constructed
        → client = McpDraftClient if configured else EmlFallbackClient
        → client.create_draft(draft) → DraftResult(where, id/url)
```

`DraftClient` is a `Protocol` with one method: `create_draft(draft: Draft) -> DraftResult`.

- `McpDraftClient`: connects to the configured Gmail MCP server (stdio command via `ACTIONTRACK_GMAIL_MCP_COMMAND`,
  or streamable HTTP via `ACTIONTRACK_GMAIL_MCP_URL`; built on the `mcp` 2.x `Client`), lists tools, and calls
  **only** the create-draft tool
  (default name `create_draft`, override `ACTIONTRACK_GMAIL_DRAFT_TOOL`). Arguments follow the connector schema:
  `to[]`, `subject`, `body` (plain text, no markdown).
- `FakeDraftClient`: in-memory list of drafts + a log of tool names called (tests).
- `EmlFallbackClient`: used when no MCP server is configured or the MCP call fails; prints the draft, writes
  `drafts/<owner>-<date>.eml` (with `X-Unsent: 1`), and prints a clear message explaining why. Never raises.

**Never-send guarantee (defence in depth)**

1. No function in the package references a send endpoint; the only tool name the MCP client can call is the
   draft tool, validated against an allow-list of exactly one name.
2. The guard (`validate_draft_tool_name`) raises `NeverSendError` unless the configured tool name contains both
   `create` and `draft` and does not contain `send` (any case): `send_message`, `send_draft`, `delete_draft`,
   `reply` are all refused, including via `ACTIONTRACK_GMAIL_DRAFT_TOOL`. It runs at construction and again right
   before each call.
3. The fallback writes a file; it never opens an SMTP connection (`smtplib` is not imported).
4. Tests: (a) static scan of every `actiontrack/*.py` for `smtplib`, `send_message`, `.send(`, `messages.send`,
   `drafts.send`; (b) the MCP client is exercised both against a recording fake and against a **real stdio MCP server** that also
   exposes a decoy `send_message` tool: its call log must contain only `create_draft`, and a `send_message` override is refused; (c) fallback test proves no network/SMTP module is imported.

Email template and tone: see `.claude/skills/draft-followup-email/SKILL.md`. Subject
`Action items follow-up: N open (M overdue)`; greeting by first name; overdue section first (oldest due first),
then open with due dates, then open without due dates; each line carries the task, due date and source meeting;
each line looks like `[#12] task (due 2026-10-02; from 2026-09-30 meeting)`; closes by inviting a reply for anything already done or blocked, and notes it is a draft for review.

## 11. Error handling

| Situation | Behaviour |
|---|---|
| Folder missing / not a directory | message + exit 1 |
| Any bad note | recorded in summary as skipped with reason; ingest continues; exit 0 |
| Unexpected exception while parsing one file | caught per file, reported as `internal parse error: <type>`; never aborts the run |
| Unknown / non-integer id | clear message, exit 1 |
| DB path unwritable | message + exit 1 |
| MCP not configured / unreachable / tool missing | fallback to `.eml` + printed draft + explanation |
| Unassigned or ambiguous owner at followup | explicit message, nothing drafted for them, non-zero exit for single-owner calls |
| Owner has no open items | `No open items for X` exit 0 |

## 12. Testing strategy

pytest, no network, no real clock (`--today` and an injected `today`). Layers:

1. `test_dates.py` — every row of §6.3 incl. year rollover, month-end, leap year, the Tue/Friday example.
2. `test_parser.py` — one fixture per format variation F1–F20, malformed skip reasons, CRLF, blockquote/code/comment exclusion.
3. `test_owners.py`, `test_dedup.py` — ambiguity, initials, groups, threshold both sides, canonical/due-fill rules.
4. `test_store_ingest.py` — idempotent re-ingest (counts and row hash unchanged), duplicates merged, summary.
5. `test_cli.py` — Typer `CliRunner`: list filters, done, unknown id, ingest summary, followup dry-run / fake client / fallback.
6. `test_never_send.py` — the guarantees in §10.
7. `test_real_notes.py` — ingests the real `notes/` and asserts headline counts, and that `notes/` is byte-identical afterwards.

`ruff check` and `ruff format --check` must be clean.

## 13. Known limitations

- Only checkbox lines, `ACTION:` lines and Owner/Action tables are recognised; prose like "Sam will send…" is not.
- Edited notes: changed lines become new occurrences; stale ones are not retracted.
- Done is sticky; recurring tasks that reopen are indistinguishable from repeats.
- `from <date>` is treated as a due date (effective-by); `for Saturday 10 Oct` is not.
- Non-attendee owners are stored under their raw name; typos create separate owners.
- Fuzzy matching is lexical: paraphrases with different words won't merge; very short tasks may over-merge.
- Numeric dates (`10/09/2026`) are rejected rather than guessed.
- No recipient lookup: use `--to` or an optional JSON people file (`ACTIONTRACK_PEOPLE`, `{"Priya Nair": "…"}`).
- Gmail connector tool shape is assumed from the Gmail MCP `create_draft` schema; other servers may need an adapter.
