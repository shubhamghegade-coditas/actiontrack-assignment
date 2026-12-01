"""Task-text normalisation and fuzzy matching used to merge repeated action items."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# Ratio at/above which two normalised task texts (same owner) are the same item.
# 0.85 merges article/preposition drift ("send the revised quote to Acme" vs "send revised quote
# Acme") but keeps genuinely different tasks that share a verb apart ("fix the pagination bug" vs
# "fix top three critical bugs").
SIMILARITY_THRESHOLD = 0.85

STOPWORDS = frozenset({"the", "a", "an", "to", "for", "of", "and", "with"})


def normalize_task(text: str) -> str:
    """Lowercase, strip punctuation/stopwords, collapse whitespace."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[^\w\s]|_", " ", text)
    return " ".join(w for w in text.split() if w not in STOPWORDS)


def similarity(a_norm: str, b_norm: str) -> float:
    if a_norm == b_norm:
        return 1.0
    return SequenceMatcher(None, a_norm, b_norm).ratio()


def same_item(a_norm: str, b_norm: str, threshold: float = SIMILARITY_THRESHOLD) -> bool:
    return bool(a_norm) and bool(b_norm) and similarity(a_norm, b_norm) >= threshold
