from datetime import date

import pytest

from actiontrack.models import SkipNote
from actiontrack.parser import parse_note_file, parse_note_text, split_item


def summary(meeting):
    return [(i.owner_tokens, i.task, i.due, i.done) for i in meeting.items]


def test_basic_header_format_and_brief_example(fixture):
    m = parse_note_file(fixture("basic.md"))  # Tue 2026-03-03
    assert m.date == date(2026, 3, 3)
    assert m.attendees == ["Priya Nair", "Rahul Mehta"]
    assert m.title == "Basic"
    assert summary(m) == [
        (("Priya",), "Send the revised quote", date(2026, 3, 6), False),
        (("Rahul",), "Set up staging", None, True),
        (("Rahul",), "Write docs", None, False),
    ]


def test_front_matter(fixture):
    m = parse_note_file(fixture("frontmatter.md"))
    assert m.date == date(2026, 9, 16)
    assert m.attendees == ["Anita Desai", "Lena Fischer", "Meera Iyer"]
    assert m.title == "Team standup"
    assert summary(m) == [(("Lena",), "Draft the outline", date(2026, 9, 21), False)]


def test_written_date_with_weekday(fixture):
    m = parse_note_file(fixture("written_date.md"))
    assert m.date == date(2026, 9, 14)
    assert m.items[0].due == date(2026, 9, 16)


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("frontmatter_broken.md", "broken front matter"),
        ("bad_date.md", "unparseable date 'sometime last week'"),
        ("no_date.md", "missing date"),
        ("headerless.md", "missing date"),
        ("no_attendees.md", "missing attendees"),
        ("empty.md", "empty file"),
        ("binary.md", "not valid UTF-8"),
        ("not_markdown.txt", "not a .md file"),
    ],
)
def test_malformed_notes_are_skipped_with_reason(fixture, name, reason):
    with pytest.raises(SkipNote) as exc:
        parse_note_file(fixture(name))
    assert str(exc.value).startswith(reason)


def test_missing_file_is_a_skip_not_a_crash(tmp_path):
    with pytest.raises(SkipNote):
        parse_note_file(tmp_path / "gone.md")


def test_whitespace_only_text_is_empty():
    with pytest.raises(SkipNote, match="empty"):
        parse_note_text("  \n\n ")


def test_crlf_and_bullet_variants(fixture):
    m = parse_note_file(fixture("crlf.md"))
    assert m.date == date(2026, 10, 2)
    assert m.attendees == ["Karan Joshi", "Sam Okafor"]
    assert summary(m) == [
        (("Karan",), "Approve spend", None, True),
        (("Sam",), "Cut costs — proposal", date(2026, 10, 9), False)
        if False
        else (("Sam",), "Cut costs — proposal", date(2026, 10, 9), False),
    ]


def test_bullets_nesting_checked_and_due_phrases(fixture):
    m = parse_note_file(fixture("bullets.md"))  # Monday 2026-10-05
    assert summary(m) == [
        (("Meera",), "Finalise targets", date(2026, 10, 3), False),  # past date, same year
        (("Karan",), "Validate targets", date(2026, 10, 5), False),
        (("Lena",), "Run the survey, results", date(2026, 10, 15), False),
        (("Sam",), "Propose the rota", date(2026, 10, 15), False),
        (("Karan",), "Sign off", None, True),
    ]


def test_blockquote_fence_and_comments_are_ignored(fixture):
    m = parse_note_file(fixture("noise.md"))
    assert summary(m) == [(("Sam",), "Enable MFA", date(2026, 10, 16), False)]


def test_owner_forms(fixture):
    m = parse_note_file(fixture("owners.md"))  # Friday 2026-09-18
    assert summary(m) == [
        (("anita",), "Audit colour contrast on the dashboard", date(2026, 9, 21), False),
        (("Anita", "Rahul"), "Agree on the component API", date(2026, 9, 23), False),
        (("Lena",), "Collect user feedback", date(2026, 9, 25), False),
        (("Everyone",), "Review the prototype before the next review", None, False),
        (("TBD",), "Write the changelog", None, False),
        (("Priya N.",), "Send revised quote", None, False),
        ((), "Update the CRM notes", None, False),
        ((), "Send slides to Acme", None, False),  # "Send slides" is not a name
    ]


def test_table_and_action_line_extensions(fixture):
    m = parse_note_file(fixture("table_action.md"))  # Wednesday 2026-09-30
    assert summary(m) == [
        (("Anita",), "Refresh the brand kit", date(2026, 10, 9), False),
        (("Karan",), "Circulate the offsite summary", date(2026, 10, 1), False),
    ]


def test_items_outside_action_heading_are_found():
    text = (
        "# Meeting: X\nDate: 2026-03-03\nAttendees: Sam Okafor\n\n"
        "long prose\n- [ ] Sam to ship it\nmore\n"
    )
    assert summary(parse_note_text(text)) == [(("Sam",), "Ship it", None, False)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Sam to work on the migration by Friday",
            (("Sam",), "Work on the migration", date(2026, 3, 6)),
        ),
        (
            "Sam to schedule cutover for Saturday 10 Oct",
            (("Sam",), "Schedule cutover for Saturday 10 Oct", None),
        ),
        (
            "Karan to freeze invoice edits from 9 Oct",
            (("Karan",), "Freeze invoice edits", date(2026, 10, 9)),
        ),
        ("Meera will call Acme tomorrow", (("Meera",), "Call Acme", date(2026, 3, 4))),
        ("Sam: chase the vendor by EOD", (("Sam",), "Chase the vendor", date(2026, 3, 3))),
        (
            "Priya to write the plan by end of next week",
            (("Priya",), "Write the plan", date(2026, 3, 13)),
        ),
        ("Priya to write the plan by whenever", (("Priya",), "Write the plan by whenever", None)),
    ],
)
def test_split_item(text, expected):
    assert split_item(text, date(2026, 3, 3)) == expected


def test_bare_trailing_phrase_only_for_unambiguous_words():
    assert split_item("Sam to call Acme tomorrow", date(2026, 3, 3))[1:] == (
        "Call Acme",
        date(2026, 3, 4),
    )
    # a bare weekday is too ambiguous to treat as a deadline
    assert split_item("Sam to meet Acme Friday", date(2026, 3, 3))[1:] == ("Meet Acme Friday", None)
