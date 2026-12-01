---
name: triage-action-items
description: Use when the user wants to review what action items are open or overdue, prepare a standup summary, or mark items done with actiontrack — running ingest, list and done and summarising the results.
---

# Triage action items

## Steps

1. Refresh the data: `actiontrack ingest notes/` (idempotent — safe to re-run). Read the summary: note any skipped
   files and why (missing date/attendees, bad encoding…); mention them to the user, don't hide them.
2. Overdue: `actiontrack list --status overdue`. Open: `actiontrack list --status open`.
   Per person: `actiontrack list --owner "Priya Nair" --status open`.
   Deadline window: `actiontrack list --due-before 2026-12-15`.
   Use `--today YYYY-MM-DD` for reproducible output.
3. Complete things the user confirms are finished: `actiontrack done <id>` (unknown id → clear error).
4. Flag data-quality problems: rows owned by `unassigned` (need an owner) or `⚠ ambiguous` (two people share a first
   name — ask who) and open items with no due date.

## Standup summary format

```
Overdue (N): Owner — task (due, Nd late) [#id] ...
Due soon (next 7 days): ...
Unowned / ambiguous: ...
No due date: count
Skipped notes: count + reasons
```

Lead with overdue, group by owner, keep it to what someone can read aloud in under a minute. To nudge owners, use
the `draft-followup-email` skill (drafts only — never send).
