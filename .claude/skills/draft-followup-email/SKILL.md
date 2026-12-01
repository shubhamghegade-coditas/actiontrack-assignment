---
name: draft-followup-email
description: Use when drafting or changing actiontrack follow-up emails to action-item owners — email template and tone, overdue-first ordering, creating a Gmail draft through the Gmail MCP create-draft tool for human review, or anything touching email creation. Always applies the never-send rule.
---

# Drafting follow-up emails

## The rule that overrides everything

**Never send.** Create a *draft* only, so a human reviews it in Gmail. Use the Gmail MCP **`create_draft`** tool and
nothing else. Do not call `send_message`, `reply`, `forward`, or any SMTP/send API, and never add code that does.
`tests/test_never_send.py` must keep passing.

## Template (`actiontrack/composer.py`)

```
Subject: Action items follow-up: 5 open (2 overdue)

Hi Priya,

Quick follow-up on the action items from our recent meetings. Here is where things stand:

Overdue (2)
  - [#3] Send the revised quote to Acme — was due 2026-09-04 (Quote portal kickoff, 2026-09-01)

Open (3)
  - [#9] Write the test plan — due 2026-10-02 (Billing migration sync, 2026-09-03)
  - [#12] Triage the bug list — no due date (QA sync, 2026-09-25)

If anything is already done, blocked, or needs a new date, just reply and I'll update the tracker.

Thanks!
```

Tone: short, friendly, factual, no blame. Plain text only (no Markdown) — the Gmail draft body is plain text.
Overdue first (oldest due date first), then open items by due date, then open items with no due date.
Always include item ids so replies can reference them. Skip owners who are `unassigned` or `ambiguous`.

## Workflow

1. `actiontrack followup "Priya Nair" --dry-run` (or `--all --dry-run`) — read the email.
2. Run without `--dry-run`. With a Gmail MCP server configured (`ACTIONTRACK_GMAIL_MCP_COMMAND` or `_URL`) the draft
   is created via `create_draft` (`to`, `subject`, `body`). Without it, the draft is printed and saved to `drafts/*.eml`.
3. Tell the user the drafts are waiting in Gmail Drafts for review. Do not claim anything was sent.

When working interactively in Claude Code with the Gmail connector available, call `create_draft` directly with
`to`, `subject`, `body`; leave `htmlBody` unset.
