"""Hand-written, deterministic date resolution.

Pure: no clock access; the meeting date is the only anchor.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

_MONTHS = {
    name: i
    for i, names in enumerate(
        [
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ],
        start=1,
    )
    for name in names
}
_WEEKDAYS = {
    name: i
    for i, names in enumerate(
        [
            ("monday", "mon"),
            ("tuesday", "tue", "tues"),
            ("wednesday", "wed"),
            ("thursday", "thu", "thur", "thurs"),
            ("friday", "fri"),
            ("saturday", "sat"),
            ("sunday", "sun"),
        ]
    )
    for name in names
}
_WD = "|".join(sorted(_WEEKDAYS, key=len, reverse=True))
ROLLOVER_DAYS = 90  # a yearless date this far before the meeting is assumed to mean next year

_ORD = r"(?:st|nd|rd|th)?"
_RE_ISO = re.compile(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$")
_RE_DMY = re.compile(rf"^(\d{{1,2}}){_ORD}\s+(?:of\s+)?([a-z]+)\.?,?(?:\s+(\d{{4}}))?$")
_RE_MDY = re.compile(rf"^([a-z]+)\.?\s+(\d{{1,2}}){_ORD}(?:,?\s+(\d{{4}}))?$")
_RE_WD_PREFIX = re.compile(rf"^(?:{_WD}),?\s+(?=\d|[a-z]+\.?\s+\d)")
_RE_WEEKDAY = re.compile(rf"^(?:(next|this)\s+)?({_WD})$")
_RE_END_OF = re.compile(r"^(?:end of|eo)\s*(?:the\s+)?(this\s+|next\s+)?(week|month|w|m)$")
_RE_MID = re.compile(r"^mid[- ]?([a-z]+)$")


def _clean(text: str) -> str:
    text = text.strip().lower().replace("–", "-").replace("—", "-")
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,;:!")


def _make(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def _add_months(d: date, n: int) -> date:
    idx = d.year * 12 + (d.month - 1) + n
    y, m = divmod(idx, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _calendar_date(text: str, anchor: date | None) -> date | None:
    """ISO / written dates. With anchor=None a year is mandatory (absolute parsing)."""
    if m := _RE_ISO.match(text):
        return _make(int(m[1]), int(m[2]), int(m[3]))
    text = _RE_WD_PREFIX.sub("", text)
    if m := _RE_DMY.match(text):
        day, mon, year = int(m[1]), _MONTHS.get(m[2]), m[3]
    elif m := _RE_MDY.match(text):
        mon, day, year = _MONTHS.get(m[1]), int(m[2]), m[3]
    else:
        return None
    if mon is None:
        return None
    if year:
        return _make(int(year), mon, day)
    if anchor is None:
        return None
    cand = _make(anchor.year, mon, day)
    if cand is None:
        return None
    if (anchor - cand).days > ROLLOVER_DAYS:
        cand = _make(anchor.year + 1, mon, day)
    return cand


def parse_absolute(text: str) -> date | None:
    """Parse a fully specified date (used for the meeting date). Returns None if not absolute."""
    return _calendar_date(_clean(text), None)


def resolve_due(phrase: str, meeting: date) -> date | None:
    """Resolve a due-date phrase relative to the meeting date; None when not understood."""
    text = _clean(phrase)
    if not text:
        return None
    text = re.sub(r"^the\s+", "", text)
    if d := _calendar_date(text, meeting):
        return d
    if text in {"today", "eod", "end of day", "cob", "close of business", "tonight"}:
        return meeting
    if text in {"tomorrow", "eod tomorrow", "end of day tomorrow", "cob tomorrow"}:
        return meeting + timedelta(days=1)
    if text == "next week":
        return meeting + timedelta(days=7)
    if text == "next month":
        return _add_months(meeting, 1)
    monday = meeting - timedelta(days=meeting.weekday())
    if m := _RE_WEEKDAY.match(text):
        wd = _WEEKDAYS[m[2]]
        if m[1] == "next":
            return monday + timedelta(days=7 + wd)
        if m[1] == "this":
            d = monday + timedelta(days=wd)
            return d if d >= meeting else None
        return meeting + timedelta(days=(wd - meeting.weekday()) % 7 or 7)
    if m := _RE_END_OF.match(text):
        which = (m[1] or "").strip()
        if m[2] in ("week", "w"):
            friday = monday + timedelta(days=4 + (7 if which == "next" else 0))
            return friday + timedelta(days=7) if friday < meeting else friday
        base = _add_months(meeting.replace(day=1), 1 if which == "next" else 0)
        return _month_end(base.year, base.month)
    if m := _RE_MID.match(text):
        name = m[1]
        if name == "month":
            return meeting.replace(day=15)
        mon = _MONTHS.get(name)
        if mon is None:
            return None
        cand = date(meeting.year, mon, 15)
        return date(meeting.year + 1, mon, 15) if (meeting - cand).days > ROLLOVER_DAYS else cand
    return None
