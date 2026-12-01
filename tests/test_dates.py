from datetime import date

import pytest

from actiontrack.dates import parse_absolute, resolve_due

TUE = date(2026, 3, 3)  # Tuesday
FRI = date(2026, 3, 6)  # Friday
SAT = date(2026, 3, 7)


@pytest.mark.parametrize(
    ("phrase", "meeting", "expected"),
    [
        # the example from the brief
        ("Friday", TUE, date(2026, 3, 6)),
        ("by Friday".removeprefix("by "), TUE, date(2026, 3, 6)),
        # weekday strictly after meeting date
        ("Friday", FRI, date(2026, 3, 13)),
        ("Tuesday", TUE, date(2026, 3, 10)),
        ("Mon", TUE, date(2026, 3, 9)),
        ("Wed", TUE, date(2026, 3, 4)),
        ("thurs", TUE, date(2026, 3, 5)),
        ("next Tuesday", TUE, date(2026, 3, 10)),
        ("next Monday", TUE, date(2026, 3, 9)),
        ("next Friday", FRI, date(2026, 3, 13)),
        ("this Friday", TUE, date(2026, 3, 6)),
        ("this Monday", TUE, None),
        # relative days
        ("today", TUE, TUE),
        ("EOD", TUE, TUE),
        ("end of day", TUE, TUE),
        ("tomorrow", TUE, date(2026, 3, 4)),
        ("EOD tomorrow", TUE, date(2026, 3, 4)),
        ("next week", TUE, date(2026, 3, 10)),
        ("next month", date(2026, 1, 31), date(2026, 2, 28)),
        # end of week / month
        ("end of week", TUE, date(2026, 3, 6)),
        ("end of the week", TUE, date(2026, 3, 6)),
        ("end of week", SAT, date(2026, 3, 13)),
        ("end of next week", TUE, date(2026, 3, 13)),
        ("end of next week", SAT, date(2026, 3, 13)),  # following Mon-Sun week
        ("end of month", TUE, date(2026, 3, 31)),
        ("EOM", date(2024, 2, 10), date(2024, 2, 29)),  # leap year
        ("end of next month", date(2026, 12, 5), date(2027, 1, 31)),
        # mid month
        ("mid-October", date(2026, 9, 30), date(2026, 10, 15)),
        ("mid October", date(2026, 9, 30), date(2026, 10, 15)),
        ("mid-month", date(2026, 9, 3), date(2026, 9, 15)),
        ("mid-January", date(2026, 12, 1), date(2027, 1, 15)),
        # ISO and written dates
        ("2026-09-08", TUE, date(2026, 9, 8)),
        ("2026/09/08", TUE, date(2026, 9, 8)),
        ("10 Sep", date(2026, 9, 3), date(2026, 9, 10)),
        ("10 September", date(2026, 9, 3), date(2026, 9, 10)),
        ("Sep 10", date(2026, 9, 3), date(2026, 9, 10)),
        ("Oct 3rd", date(2026, 9, 30), date(2026, 10, 3)),
        ("2 Oct", date(2026, 9, 24), date(2026, 10, 2)),
        ("15 October", date(2026, 9, 30), date(2026, 10, 15)),
        ("Wed 16 Sep", date(2026, 9, 14), date(2026, 9, 16)),
        ("Saturday 10 Oct", date(2026, 9, 29), date(2026, 10, 10)),
        ("September 9, 2026", TUE, date(2026, 9, 9)),
        ("9 September 2026", TUE, date(2026, 9, 9)),
        # year rollover for yearless dates
        ("5 Jan", date(2026, 12, 20), date(2027, 1, 5)),
        ("5 Dec", date(2026, 12, 20), date(2026, 12, 5)),  # recent past stays this year
        # not understood / invalid
        ("whenever", TUE, None),
        ("", TUE, None),
        ("31 Feb", TUE, None),
        ("the migration", TUE, None),
        ("10/09/2026", TUE, None),
    ],
)
def test_resolve_due(phrase, meeting, expected):
    assert resolve_due(phrase, meeting) == expected


def test_trailing_punctuation_and_case():
    assert resolve_due("  FRIDAY. ", TUE) == date(2026, 3, 6)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-09-09", date(2026, 9, 9)),
        ("9 September 2026", date(2026, 9, 9)),
        ("Monday, 14 September 2026", date(2026, 9, 14)),
        ("September 14, 2026", date(2026, 9, 14)),
        ("sometime last week", None),
        ("14 September", None),  # year required for absolute dates
        ("Friday", None),
        ("", None),
    ],
)
def test_parse_absolute(text, expected):
    assert parse_absolute(text) == expected
