import pytest

from actiontrack.owners import match_owner_query, resolve_owner

TWO_PRIYAS = ["Priya Nair", "Priya Shah", "Rahul Mehta", "Sam Okafor"]


def test_unique_first_name_resolves_to_full_name():
    r = resolve_owner("Sam", TWO_PRIYAS)
    assert (r.owner, r.key, r.attendee) == ("Sam Okafor", "sam okafor", True)


def test_case_and_at_prefix_are_normalised():
    assert resolve_owner("@sam", TWO_PRIYAS).owner == "Sam Okafor"
    assert resolve_owner("SAM", TWO_PRIYAS).owner == "Sam Okafor"


def test_ambiguous_first_name_is_not_guessed():
    r = resolve_owner("Priya", TWO_PRIYAS)
    assert r.owner == "ambiguous"
    assert r.candidates == ["Priya Nair", "Priya Shah"]
    assert r.key.startswith("ambiguous:")


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("Priya N.", "Priya Nair"),
        ("Priya S.", "Priya Shah"),
        ("Priya Shah", "Priya Shah"),
        ("priya na", "Priya Nair"),
    ],
)
def test_initials_and_last_names_disambiguate(token, expected):
    assert resolve_owner(token, TWO_PRIYAS).owner == expected


def test_two_rahuls_in_one_meeting_are_ambiguous_but_not_in_another():
    assert resolve_owner("Rahul", ["Rahul Mehta", "Rahul Verma"]).owner == "ambiguous"
    assert resolve_owner("Rahul", ["Rahul Mehta", "Anita Desai"]).owner == "Rahul Mehta"


@pytest.mark.parametrize("token", [None, "", "Everyone", "team", "Someone", "TBD", "Everybody"])
def test_missing_or_group_owner_is_unassigned(token):
    r = resolve_owner(token, TWO_PRIYAS)
    assert (r.owner, r.key) == ("unassigned", "unassigned")


def test_non_attendee_keeps_raw_name_flagged():
    r = resolve_owner("karan", TWO_PRIYAS)
    assert (r.owner, r.attendee) == ("Karan", False)


def test_query_exact_wins_over_prefix():
    names = ["Sam", "Sam Okafor"]
    assert match_owner_query("sam", names) == ["Sam"]


def test_query_unique_prefix_and_ambiguity_and_none():
    names = ["Priya Nair", "Priya Shah", "Rahul Mehta"]
    assert match_owner_query("Rahul", names) == ["Rahul Mehta"]
    assert match_owner_query("priya n", names) == ["Priya Nair"]
    assert match_owner_query("Priya", names) == ["Priya Nair", "Priya Shah"]  # ambiguous
    assert match_owner_query("nair", names) == []
    assert match_owner_query("  ", names) == []
