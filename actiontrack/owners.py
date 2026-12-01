"""Owner resolution against a meeting's attendee list, and owner-name matching for the CLI."""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import AMBIGUOUS, UNASSIGNED

PLACEHOLDERS = frozenset(
    {"everyone", "everybody", "team", "someone", "somebody", "tbd", "anyone", "all", "nobody", "we"}
)


@dataclass
class OwnerResolution:
    owner: str  # full name | UNASSIGNED | AMBIGUOUS | raw name for a non-attendee
    candidates: list[str] = field(default_factory=list)  # only for AMBIGUOUS
    key: str = UNASSIGNED  # stable dedup key
    attendee: bool = True


def _words(token: str) -> list[str]:
    return token.replace(".", " ").replace("@", " ").split()


def resolve_owner(token: str | None, attendees: list[str]) -> OwnerResolution:
    """Resolve a raw owner token (``Priya``, ``Priya N.``, ``anita``) to a full attendee name.

    Never guesses: two matching attendees yield an AMBIGUOUS owner carrying the candidates.
    """
    words = _words(token or "")
    if not words or words[0].lower() in PLACEHOLDERS:
        return OwnerResolution(UNASSIGNED, key=UNASSIGNED)
    first, extra = words[0].lower(), [w.lower() for w in words[1:]]

    candidates = []
    for name in attendees:
        parts = name.split()
        if not parts or parts[0].lower() != first:
            continue
        rest = [p.lower() for p in parts[1:]]
        if all(any(p.startswith(e) for p in rest) for e in extra):
            candidates.append(name)

    if len(candidates) == 1:
        return OwnerResolution(candidates[0], key=candidates[0].lower())
    if len(candidates) > 1:
        key = f"{AMBIGUOUS}:" + "|".join(sorted(c.lower() for c in candidates))
        return OwnerResolution(AMBIGUOUS, candidates=sorted(candidates), key=key)
    raw = " ".join(w.capitalize() if w.islower() else w for w in words)
    return OwnerResolution(raw, key=raw.lower(), attendee=False)


def match_owner_query(query: str, names: list[str]) -> list[str]:
    """Names matching a user-supplied owner: exact full name, else case-insensitive prefix.

    An exact match always wins; otherwise 0, 1 or several (ambiguous) matches are returned.
    """
    q = " ".join(query.lower().split())
    if not q:
        return []
    exact = [n for n in names if n.lower() == q]
    if exact:
        return exact
    return sorted(n for n in names if n.lower().startswith(q))
