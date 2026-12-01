import shutil
from datetime import date

import pytest

from actiontrack.ingest import ingest_folder
from actiontrack.store import Store


def write(folder, name, text):
    (folder / name).write_text(text, encoding="utf-8")


def note(day, attendees, *lines):
    body = "\n".join(lines)
    return f"# Meeting: T\nDate: {day}\nAttendees: {attendees}\n\n## Action items\n{body}\n"


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


@pytest.fixture
def dups(tmp_path):
    f = tmp_path / "dups"
    f.mkdir()
    pn = "Priya Nair, Rahul Mehta"
    write(
        f,
        "a.md",
        note(
            "2026-03-02",
            pn,
            "- [ ] Priya to send the revised quote to Acme",
            "- [ ] Rahul to fix the pagination bug",
        ),
    )
    write(
        f,
        "b.md",
        note(
            "2026-03-09",
            pn,
            "- [ ] PRIYA to send revised quote to Acme — by Friday",
            "- [ ] Rahul to fix top three critical bugs by Friday",
        ),
    )
    write(f, "c.md", note("2026-03-16", pn, "- [x] Priya N. to send the revised quote to Acme!"))
    return f


def test_duplicates_across_meetings_are_merged(store, dups):
    s = ingest_folder(store, dups)
    assert (s.items_added, s.duplicates_merged) == (3, 2)
    items = {i.owner + i.task: i for i in store.all_items()}
    quote = items["Priya NairSend the revised quote to Acme"]
    assert quote.sources == ["a.md", "b.md", "c.md"]  # every source remembered
    assert quote.source_file == "a.md" and quote.meeting_date == date(
        2026, 3, 2
    )  # earliest canonical
    assert quote.task == "Send the revised quote to Acme"  # earliest wording kept
    assert quote.due_date == date(2026, 3, 13)  # later note added a due date
    assert quote.status == "done"  # later [x] completes it
    assert len(store.all_items()) == 3


def test_distinct_tasks_stay_separate(store, dups):
    ingest_folder(store, dups)
    tasks = sorted(i.task for i in store.all_items())
    assert "Fix the pagination bug" in tasks and "Fix top three critical bugs" in tasks


def test_same_text_different_owner_not_merged(store, tmp_path):
    write(
        tmp_path,
        "a.md",
        note(
            "2026-03-02",
            "Priya Nair, Rahul Mehta",
            "- [ ] Priya to write the docs",
            "- [ ] Rahul to write the docs",
        ),
    )
    s = ingest_folder(store, tmp_path)
    assert (s.items_added, s.duplicates_merged) == (2, 0)


def test_reingest_is_idempotent(store, dups):
    ingest_folder(store, dups)
    before = [(i.id, i.owner, i.task, i.due_date, i.status, i.sources) for i in store.all_items()]
    n_sources = store.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
    again = ingest_folder(store, dups)
    after = [(i.id, i.owner, i.task, i.due_date, i.status, i.sources) for i in store.all_items()]
    assert before == after
    assert store.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0] == n_sources
    assert (again.items_added, again.duplicates_merged, again.already_known) == (0, 0, 5)


def test_reingest_does_not_reopen_item_marked_done_by_user(store, dups):
    ingest_folder(store, dups)
    item = next(i for i in store.all_items() if "pagination" in i.task)
    store.mark_done(item.id)
    ingest_folder(store, dups)
    assert store.get_item(item.id).status == "done"


def test_earlier_note_ingested_later_becomes_canonical(store, tmp_path):
    late, early = tmp_path / "late", tmp_path / "early"
    late.mkdir(), early.mkdir()
    write(
        late,
        "late.md",
        note("2026-03-16", "Sam Okafor", "- [ ] Sam to rotate the staging credentials"),
    )
    write(
        early,
        "early.md",
        note("2026-03-02", "Sam Okafor", "- [ ] Sam to rotate staging credentials by 2026-03-06"),
    )
    ingest_folder(store, late)
    s = ingest_folder(store, early)
    (item,) = store.all_items()
    assert s.duplicates_merged == 1
    assert (item.source_file, item.meeting_date) == ("early.md", date(2026, 3, 2))
    assert item.task == "Rotate staging credentials"
    assert item.sources == ["early.md", "late.md"]
    assert item.due_date == date(2026, 3, 6)


def test_existing_due_date_is_not_overwritten(store, tmp_path):
    write(tmp_path, "a.md", note("2026-03-02", "Sam Okafor", "- [ ] Sam to ship it by 2026-03-05"))
    write(tmp_path, "b.md", note("2026-03-09", "Sam Okafor", "- [ ] Sam to ship it by 2026-03-20"))
    ingest_folder(store, tmp_path)
    assert store.all_items()[0].due_date == date(2026, 3, 5)


def test_no_owner_becomes_unassigned_and_no_due_is_never_overdue(store, tmp_path):
    write(
        tmp_path,
        "a.md",
        note(
            "2026-03-02",
            "Sam Okafor",
            "- [ ] Update the CRM notes",
            "- [ ] Everyone to review the prototype",
        ),
    )
    ingest_folder(store, tmp_path)
    items = store.all_items()
    assert [i.owner for i in items] == ["unassigned", "unassigned"]
    assert all(i.due_date is None for i in items)
    assert not any(i.is_overdue(date(2099, 1, 1)) for i in items)


def test_overdue_is_computed_from_today(store, tmp_path):
    write(
        tmp_path,
        "a.md",
        note(
            "2026-03-03",
            "Sam Okafor",
            "- [ ] Sam to ship it by Friday",
            "- [x] Sam to ship done thing by Friday",
        ),
    )
    ingest_folder(store, tmp_path)
    ship, done = store.all_items()
    assert ship.due_date == date(2026, 3, 6)
    assert not ship.is_overdue(date(2026, 3, 6))  # due today is not overdue
    assert ship.is_overdue(date(2026, 3, 7))
    assert not done.is_overdue(date(2026, 3, 7))  # done is never overdue


def test_ambiguous_first_name_is_stored_not_guessed(store, tmp_path):
    attendees = "Priya Nair, Priya Shah, Sam Okafor"
    write(
        tmp_path,
        "a.md",
        note(
            "2026-03-02",
            attendees,
            "- [ ] Priya to own the hiring plan",
            "- [ ] Priya S. to run the tests",
            "- [ ] Sam to help",
        ),
    )
    ingest_folder(store, tmp_path)
    hiring, tests, sam = store.all_items()
    assert hiring.owner == "ambiguous"
    assert hiring.owner_candidates == ["Priya Nair", "Priya Shah"]
    assert tests.owner == "Priya Shah" and sam.owner == "Sam Okafor"


def test_ambiguity_is_resolved_per_meeting(store, tmp_path):
    write(tmp_path, "a.md", note("2026-03-02", "Priya Nair, Priya Shah", "- [ ] Priya to ship it"))
    write(tmp_path, "b.md", note("2026-03-09", "Priya Nair, Sam Okafor", "- [ ] Priya to ship it"))
    ingest_folder(store, tmp_path)
    assert sorted(i.owner for i in store.all_items()) == ["Priya Nair", "ambiguous"]


def test_multiple_owners_create_one_item_each(store, tmp_path):
    write(
        tmp_path,
        "a.md",
        note(
            "2026-03-02",
            "Anita Desai, Rahul Mehta",
            "- [ ] Anita & Rahul to agree on the API by Wednesday",
        ),
    )
    s = ingest_folder(store, tmp_path)
    assert s.items_added == 2
    assert sorted(i.owner for i in store.all_items()) == ["Anita Desai", "Rahul Mehta"]


def test_malformed_files_are_skipped_and_summarised(store, tmp_path, fixture):
    for name in [
        "basic.md",
        "empty.md",
        "binary.md",
        "no_date.md",
        "bad_date.md",
        "no_attendees.md",
        "frontmatter_broken.md",
        "not_markdown.txt",
        "frontmatter.md",
    ]:
        shutil.copy(fixture(name), tmp_path / name)
    (tmp_path / "subdir").mkdir()
    s = ingest_folder(store, tmp_path)
    assert sorted(s.parsed) == ["basic.md", "frontmatter.md"]
    reasons = dict(s.skipped)
    assert reasons["empty.md"] == "empty file"
    assert reasons["binary.md"] == "not valid UTF-8"
    assert reasons["not_markdown.txt"] == "not a .md file"
    assert reasons["no_date.md"] == "missing date"
    assert reasons["no_attendees.md"] == "missing attendees"
    assert reasons["bad_date.md"].startswith("unparseable date")
    assert reasons["frontmatter_broken.md"].startswith("broken front matter")
    assert len(s.skipped) == 7
    assert s.items_added == 4


def test_unexpected_parser_crash_is_contained(store, tmp_path, monkeypatch):
    write(tmp_path, "a.md", note("2026-03-02", "Sam Okafor", "- [ ] Sam to ship it"))

    def boom(path):
        raise RuntimeError("kaboom")

    monkeypatch.setattr("actiontrack.ingest.parse_note_file", boom)
    s = ingest_folder(store, tmp_path)
    assert s.skipped == [("a.md", "internal parse error: RuntimeError")]


def test_missing_folder_raises_for_cli_to_report(store, tmp_path):
    with pytest.raises(NotADirectoryError):
        ingest_folder(store, tmp_path / "nope")
