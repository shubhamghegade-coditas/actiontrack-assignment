from datetime import date

from actiontrack.composer import build_followup, split_items
from actiontrack.models import Item

TODAY = date(2026, 10, 20)


def item(i, task, due, status="open", meeting=date(2026, 10, 1)):
    return Item(i, "Priya Nair", [], task, due, f"{meeting}-x.md", meeting, status, [])


ITEMS = [
    item(1, "Open no due", None),
    item(2, "Open later", date(2026, 11, 5)),
    item(3, "Overdue newer", date(2026, 10, 15)),
    item(4, "Overdue older", date(2026, 10, 2)),
    item(5, "Open soon", date(2026, 10, 25)),
    item(6, "Done thing", date(2026, 10, 1), status="done"),
    item(7, "Due today", TODAY),
]


def test_split_orders_overdue_first_and_excludes_done():
    overdue, rest = split_items(ITEMS, TODAY)
    assert [i.id for i in overdue] == [4, 3]  # oldest due first
    assert [i.id for i in rest] == [7, 5, 2, 1]  # dated by due, undated last; due today not overdue


def test_email_overdue_section_comes_before_open():
    d = build_followup("Priya Nair", ITEMS, TODAY, to=["priya@example.com"])
    assert d.to == ["priya@example.com"]
    assert d.subject == "Action items follow-up: 6 open (2 overdue)"
    body = d.body
    assert body.startswith("Hi Priya,")
    assert body.index("Overdue (2)") < body.index("Open (4)")
    assert body.index("Overdue older") < body.index("Overdue newer") < body.index("Open (4)")
    assert "[#4] Overdue older (was due 2026-10-02, 18 days overdue" in body
    assert "[#1] Open no due (no due date" in body
    assert "Done thing" not in body
    assert "reply" in body


def test_email_is_plain_text_without_markdown():
    body = build_followup("Priya Nair", ITEMS, TODAY).body
    assert "**" not in body and "#" not in body.replace("[#", "")


def test_only_open_items_omits_empty_overdue_section():
    d = build_followup("Sam Okafor", [item(1, "Later", date(2026, 12, 1))], TODAY)
    assert "Overdue" not in d.body and d.subject.endswith("1 open (0 overdue)")


def test_singular_day_label():
    d = build_followup("Sam", [item(1, "X", date(2026, 10, 19))], TODAY)
    assert "1 day overdue" in d.body
