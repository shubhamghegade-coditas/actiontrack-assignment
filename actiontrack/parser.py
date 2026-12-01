"""Parse one meeting note into a Meeting. Anything unusable raises SkipNote(reason)."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .dates import parse_absolute, resolve_due
from .models import Meeting, RawItem, SkipNote
from .owners import PLACEHOLDERS

_CHECKBOX = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.*\S)\s*$")
_ACTION = re.compile(r"^\s*(?:[-*+]\s+)?ACTION\s*:\s*(.*\S)\s*$")
_HEADING2 = re.compile(r"^\s*##\s")
_KV = re.compile(r"^\s*(date|attendees)\s*:\s*(.*?)\s*$", re.IGNORECASE)
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_DUE_MARKER = re.compile(r"\b(?:by|due|before|until|on|from)\b\s+", re.IGNORECASE)
_BARE_TRAILING = re.compile(
    r"\s+(tomorrow|today|tonight|eod|end of day|next week|end of (?:the )?(?:week|month))$",
    re.IGNORECASE,
)
_OWNER_PATTERNS = (
    re.compile(r"^(.+?)\s+(?:to|will)\s+(.+)$", re.IGNORECASE),  # "Priya to ...", "Meera will ..."
    re.compile(r"^([^:]{1,40}):\s+(.+)$"),  # "Sam: ..."
)
_NAMEISH = re.compile(r"^(?:[A-Z][\w.'-]*|&|and|,)$")
_OWNER_SPLIT = re.compile(r"\s*(?:&|,|\band\b)\s*")


# ---------------------------------------------------------------- file level


def parse_note_file(path: Path) -> Meeting:
    """Read and parse a note from disk. Raises SkipNote for any unusable file."""
    if path.suffix.lower() != ".md":
        raise SkipNote("not a .md file")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise SkipNote(f"unreadable file ({exc.strerror or type(exc).__name__})") from exc
    if not raw.strip():
        raise SkipNote("empty file")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SkipNote("not valid UTF-8") from exc
    return parse_note_text(text, path.name)


def parse_note_text(text: str, name: str = "<text>") -> Meeting:
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise SkipNote("empty file")
    title, fields, body = _read_metadata(text)

    raw_date = fields.get("date", "")
    if not raw_date:
        raise SkipNote("missing date")
    meeting_date = parse_absolute(raw_date)
    if meeting_date is None:
        raise SkipNote(f"unparseable date '{raw_date}'")

    attendees = _split_names(fields.get("attendees", ""))
    if not attendees:
        raise SkipNote("missing attendees")

    items = _extract_items(body, meeting_date)
    return Meeting(path=name, title=title, date=meeting_date, attendees=attendees, items=items)


# ---------------------------------------------------------------- metadata


def _split_names(value: str) -> list[str]:
    value = value.strip().strip("[]")
    names = [n.strip().strip("'\"").strip() for n in re.split(r"[,;]", value)]
    return [n for n in names if n]


def _read_metadata(text: str) -> tuple[str, dict[str, str], str]:
    lines = text.split("\n")
    first = next((i for i, ln in enumerate(lines) if ln.strip()), None)
    if first is not None and lines[first].strip() == "---":
        return _read_front_matter(lines, first)
    return _read_header(lines)


def _read_front_matter(lines: list[str], start: int) -> tuple[str, dict[str, str], str]:
    end = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise SkipNote("broken front matter (no closing ---)")
    fields: dict[str, str] = {}
    title = ""
    current: str | None = None
    for ln in lines[start + 1 : end]:
        if m := re.match(r"^\s*([A-Za-z_]+)\s*:\s*(.*?)\s*$", ln):
            current = m[1].lower()
            fields[current] = m[2]
            if current == "title":
                title = m[2].strip("'\"")
        elif current and (m := re.match(r"^\s*-\s+(.+?)\s*$", ln)):  # YAML list item
            fields[current] = (fields[current] + ", " + m[1]).strip(", ")
        elif ln.strip() and not ln.lstrip().startswith("#"):
            raise SkipNote(f"broken front matter (cannot parse line '{ln.strip()[:30]}')")
    return title, fields, "\n".join(lines[end + 1 :])


def _read_header(lines: list[str]) -> tuple[str, dict[str, str], str]:
    """Header format: `# Title`, `Date:`, `Attendees:` lines before the first section/item/fence."""
    fields: dict[str, str] = {}
    title = ""
    body_start = 0
    for i, ln in enumerate(lines):
        stripped = ln.strip()
        if (
            _HEADING2.match(ln)
            or _CHECKBOX.match(ln)
            or stripped.startswith(("```", "~~~", ">", "|"))
        ):
            break
        if ln.startswith("# ") and not title:
            title = re.sub(r"^meeting\s*:\s*", "", ln[2:].strip(), flags=re.IGNORECASE)
            body_start = i + 1
        elif m := _KV.match(ln):
            fields.setdefault(m[1].lower(), m[2])
            body_start = i + 1
    return title, fields, "\n".join(lines[body_start:])


# ---------------------------------------------------------------- body


def _extract_items(body: str, meeting_date: date) -> list[RawItem]:
    body = _COMMENT.sub("", body)
    items: list[RawItem] = []
    in_fence = False
    table: dict[str, int] | None = None
    for line in body.split("\n"):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            in_fence = not in_fence
            table = None
            continue
        if in_fence or stripped.startswith(">"):
            continue
        if stripped.startswith("|"):
            table = _table_line(stripped, table, items, meeting_date)
            continue
        table = None
        if m := _CHECKBOX.match(line):
            done = m[1] in "xX"
            items.append(_make_item(m[2], done, meeting_date))
        elif m := _ACTION.match(line):
            items.append(_make_item(m[1], False, meeting_date))
    return [i for i in items if i.task]


def _table_line(
    line: str, header: dict[str, int] | None, items: list[RawItem], meeting_date: date
) -> dict[str, int] | None:
    cells = [c.strip() for c in line.strip("|").split("|")]
    if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) and any(cells):
        return header  # separator row
    lowered = [c.lower() for c in cells]
    if header is None:
        if "owner" in lowered and ("action" in lowered or "task" in lowered):
            idx = {"owner": lowered.index("owner")}
            idx["task"] = lowered.index("action") if "action" in lowered else lowered.index("task")
            if "due" in lowered:
                idx["due"] = lowered.index("due")
            return idx
        return None
    if len(cells) <= max(header.values()):
        return header
    task = _clean_task(cells[header["task"]])
    if task:
        due = resolve_due(cells[header["due"]], meeting_date) if "due" in header else None
        owners = _owner_tokens(cells[header["owner"]])
        items.append(RawItem(owners, task, due, False, " ".join(line.split())))
    return header


def _make_item(text: str, done: bool, meeting_date: date) -> RawItem:
    owners, task, due = split_item(text, meeting_date)
    return RawItem(owners, task, due, done, " ".join(text.split()))


# ---------------------------------------------------------------- item text


def _owner_tokens(owner_part: str) -> tuple[str, ...]:
    owner_part = re.sub(r"\([^)]*\)", "", owner_part).strip()
    return tuple(t.strip() for t in _OWNER_SPLIT.split(owner_part) if t.strip())


def _looks_like_owner(part: str) -> bool:
    part = re.sub(r"\([^)]*\)", "", part).strip()
    words = part.split()
    if not words or len(words) > 6:
        return False
    if part.lower() in PLACEHOLDERS:
        return True
    return all(_NAMEISH.match(w) or w.lower() in PLACEHOLDERS for w in words)


def _clean_task(task: str) -> str:
    task = " ".join(task.split()).strip(" \t-–—,;:.")
    return task[:1].upper() + task[1:]


def split_item(text: str, meeting_date: date) -> tuple[tuple[str, ...], str, date | None]:
    """Split ``Owner to task by <due>`` into (owner tokens, task, due date)."""
    text = " ".join(text.split())
    owners: tuple[str, ...] = ()
    task = text
    if m := re.match(r"^@([\w.'-]+)\s*:?\s*(.*)$", text):
        owners, task = (m[1],), m[2]
    else:
        for pattern in _OWNER_PATTERNS:
            m = pattern.match(text)
            if m and _looks_like_owner(m[1]):
                owners, task = _owner_tokens(m[1]), m[2]
                break

    due: date | None = None
    for marker in reversed(list(_DUE_MARKER.finditer(task))):
        resolved = resolve_due(task[marker.end() :], meeting_date)
        if resolved is not None and task[: marker.start()].strip(" -–—,;:"):
            due, task = resolved, task[: marker.start()]
            if marker.group().strip().lower() == "due":  # "..., results due 15 October"
                task = re.sub(r"[,\s]+results\s*$", "", task, flags=re.IGNORECASE)
            break
    if due is None and (m := _BARE_TRAILING.search(task)) and task[: m.start()].strip():
        due, task = resolve_due(m[1], meeting_date), task[: m.start()]
    return owners, _clean_task(task), due
