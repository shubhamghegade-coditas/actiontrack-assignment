import pytest

from actiontrack.dedup import SIMILARITY_THRESHOLD, normalize_task, same_item, similarity


def test_normalisation_ignores_case_whitespace_punctuation_stopwords():
    assert normalize_task("  Send THE revised   quote, to Acme!! ") == "send revised quote acme"
    assert normalize_task("Cut costs — proposal") == "cut costs proposal"


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Send the revised quote to Acme", "send revised quote Acme"),
        ("Confirm cloud budget with finance", "Confirm cloud budget with finance."),
        (
            "Write the acceptance tests for the signup flow",
            "Write acceptance tests for signup flow",
        ),
        (
            "Collect 5 customer quotes for the landing page",
            "collect five customer quotes for landing page",
        ),
    ],
)
def test_minor_wording_differences_match(a, b):
    assert same_item(normalize_task(a), normalize_task(b))


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Fix the pagination bug", "Fix the top three critical bugs"),
        ("Write the postmortem", "Write the migration runbook"),
        ("Review the schema mapping doc", "Estimate the SSO work"),
        ("Book the venue", ""),
    ],
)
def test_different_tasks_do_not_match(a, b):
    assert not same_item(normalize_task(a), normalize_task(b))


def test_threshold_is_sensible_and_boundary_is_inclusive():
    assert 0.7 <= SIMILARITY_THRESHOLD <= 0.95
    a, b = "alpha beta gamma delta", "alpha beta gamma delta eps"
    ratio = similarity(a, b)
    assert same_item(a, b, threshold=ratio)
    assert not same_item(a, b, threshold=ratio + 0.001)
