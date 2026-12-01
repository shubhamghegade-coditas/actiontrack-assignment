"""Build the follow-up email text. Pure: no I/O, no clock."""

from __future__ import annotations

from datetime import date

from .models import Draft, Item


def split_items(items: list[Item], today: date) -> tuple[list[Item], list[Item]]:
    """Return (overdue, open). Overdue: oldest due first. Open: dated first, then undated."""
    open_items = [i for i in items if i.status == "open"]
    overdue = sorted(
        (i for i in open_items if i.is_overdue(today)), key=lambda i: (i.due_date, i.id)
    )
    rest = [i for i in open_items if not i.is_overdue(today)]
    rest.sort(key=lambda i: (i.due_date is None, i.due_date or date.max, i.meeting_date, i.id))
    return overdue, rest


def _line(item: Item) -> str:
    due = f"due {item.due_date.isoformat()}" if item.due_date else "no due date"
    return f"  - [#{item.id}] {item.task} ({due}; from {item.meeting_date.isoformat()} meeting)"


def _overdue_line(item: Item, today: date) -> str:
    days = (today - item.due_date).days
    late = f"{days} day{'s' if days != 1 else ''} overdue"
    due = item.due_date.isoformat()
    return (
        f"  - [#{item.id}] {item.task} (was due {due}, {late}; "
        f"from {item.meeting_date.isoformat()} meeting)"
    )


def build_followup(
    owner: str, items: list[Item], today: date, to: list[str] | None = None
) -> Draft:
    """Draft one email for ``owner`` covering their open and overdue items (overdue first)."""
    overdue, rest = split_items(items, today)
    total = len(overdue) + len(rest)
    subject = f"Action items follow-up: {total} open ({len(overdue)} overdue)"
    first = owner.split()[0] if owner.split() else owner
    lines = [
        f"Hi {first},",
        "",
        "Quick follow-up on the action items from our recent meetings. Here is where things stand:",
        "",
    ]
    if overdue:
        lines += [f"Overdue ({len(overdue)})"] + [_overdue_line(i, today) for i in overdue] + [""]
    if rest:
        lines += [f"Open ({len(rest)})"] + [_line(i) for i in rest] + [""]
    lines += [
        "If anything is already done, blocked, or needs a new date, "
        "just reply and I'll update the tracker.",
        "",
        "Thanks!",
    ]
    return Draft(owner=owner, to=list(to or []), subject=subject, body="\n".join(lines))
