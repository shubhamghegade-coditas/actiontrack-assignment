import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

from actiontrack import cli
from actiontrack.cli import app
from actiontrack.drafts import DraftError, FakeDraftClient

ENV = {"COLUMNS": "220"}
NOTE = """# Meeting: Planning
Date: 2026-03-03
Attendees: Priya Nair, Priya Shah, Sam Okafor, Rahul Mehta, Karan Joshi

## Action items
- [ ] Sam to ship the release by Friday
- [ ] Sam to write the docs by 2026-04-30
- [ ] Sam to plan the retro
- [ ] Priya N. to fix the login bug by 2026-03-04
- [ ] Priya S. to write the report by 2026-03-12
- [ ] Priya to review the contract
- [ ] Everyone to relax
- [x] Rahul to deploy the beta
- [ ] Rahul to tidy the repo by 2026-03-10
- [x] Karan to close the books
"""
TODAY = "2026-03-20"


@pytest.fixture
def runner():
    return CliRunner()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # so the default drafts/ dir lands in tmp
    for var in (
        "ACTIONTRACK_GMAIL_MCP_COMMAND",
        "ACTIONTRACK_GMAIL_MCP_URL",
        "ACTIONTRACK_PEOPLE",
        "ACTIONTRACK_GMAIL_DRAFT_TOOL",
        "ACTIONTRACK_DB",
    ):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


@pytest.fixture
def db(env):
    notes = env / "notes"
    notes.mkdir()
    (notes / "planning.md").write_text(NOTE)
    return str(env / "t.db")


@pytest.fixture
def seeded(runner, db, env):
    res = runner.invoke(app, ["--db", db, "ingest", str(env / "notes")], env=ENV)
    assert res.exit_code == 0, res.output
    return db


def run(runner, db, *args, env=None):
    return runner.invoke(app, ["--db", db, *args], env={**ENV, **(env or {})})


def ids(output):
    return [int(m) for m in re.findall(r"^│\s*(\d+)\s*│", output, flags=re.M)]


# ----------------------------------------------------------------- ingest


def test_ingest_prints_summary(runner, db, env):
    (env / "notes" / "empty.md").write_text("")
    (env / "notes" / "x.txt").write_text("- [ ] nope")
    res = run(runner, db, "ingest", str(env / "notes"))
    assert res.exit_code == 0
    out = res.output
    assert "Files parsed:       1" in out
    assert "Files skipped:      2" in out
    assert "empty.md: empty file" in out and "x.txt: not a .md file" in out
    assert "Items added:        10" in out and "Duplicates merged:  0" in out


def test_ingest_twice_adds_nothing(runner, seeded, env):
    res = run(runner, seeded, "ingest", str(env / "notes"))
    assert "Items added:        0" in res.output and "Already known:      10" in res.output
    assert len(ids(run(runner, seeded, "list").output)) == 10


def test_ingest_missing_folder_is_clean_error(runner, db, env):
    res = run(runner, db, "ingest", str(env / "nope"))
    assert res.exit_code == 1 and "Not a folder" in res.output and "Traceback" not in res.output


def test_db_env_var_is_used_when_no_flag(runner, env):
    path = env / "viaenv" / "x.db"
    res = runner.invoke(
        app, ["ingest", str(env / "nonexistent")], env={"ACTIONTRACK_DB": str(path)}
    )
    assert res.exit_code == 1 and path.exists()  # DB created at the env path (parent dir too)


def test_db_flag_beats_env_var(runner, db, env):
    other = env / "other.db"
    runner.invoke(
        app, ["--db", db, "ingest", str(env / "notes")], env={"ACTIONTRACK_DB": str(other)}
    )
    assert not other.exists()


def test_unwritable_db_is_clean_error(runner, env):
    res = runner.invoke(app, ["--db", "/dev/null/x.db", "list"])
    assert res.exit_code == 1 and "Cannot open database" in res.output


# ----------------------------------------------------------------- list


def test_list_shows_everything_including_unowned_and_undated(runner, seeded):
    out = run(runner, seeded, "list", "--today", TODAY).output
    assert len(ids(out)) == 10
    assert "ambiguous: Priya Nair | Priya Shah" in out  # flagged, not guessed
    assert "unassigned" in out
    assert "Plan the retro" in out  # no due date still listed
    assert "10 items: 8 open (4 overdue), 2 done" in out
    assert "2 item(s) have no owner or an ambiguous owner" in out


def test_list_status_overdue_is_computed_from_today(runner, seeded):
    out = run(runner, seeded, "list", "--status", "overdue", "--today", TODAY).output
    for task in ("Ship the release", "Fix the login bug", "Tidy the repo", "Write the report"):
        assert task in out
    assert "Write the docs" not in out and "Plan the retro" not in out  # future / undated
    # earlier "today": nothing is overdue yet
    assert (
        "No items match."
        in run(runner, seeded, "list", "--status", "overdue", "--today", "2026-03-01").output
    )
    # due date == today is not overdue
    out = run(runner, seeded, "list", "--status", "overdue", "--today", "2026-03-06").output
    assert "Ship the release" not in out and "Fix the login bug" in out


def test_list_status_open_includes_overdue_and_excludes_done(runner, seeded):
    out = run(runner, seeded, "list", "--status", "open", "--today", TODAY).output
    assert len(ids(out)) == 8 and "Deploy the beta" not in out and "Ship the release" in out


def test_list_status_done(runner, seeded):
    out = run(runner, seeded, "list", "--status", "done").output
    assert len(ids(out)) == 2 and "Deploy the beta" in out and "Close the books" in out


def test_list_owner_filter_full_name_prefix_and_ambiguity(runner, seeded):
    sam = run(runner, seeded, "list", "--owner", "Sam Okafor").output
    assert len(ids(sam)) == 3
    assert (
        len(ids(run(runner, seeded, "list", "--owner", "sam").output)) == 3
    )  # prefix, case-insens
    priya = run(runner, seeded, "list", "--owner", "Priya").output
    assert "Fix the login bug" in priya and "ambiguous" in priya  # ambiguous item surfaces for both
    nair = run(runner, seeded, "list", "--owner", "Priya Shah").output
    assert "Review the contract" in nair and "Fix the login bug" not in nair
    assert "unassigned" in run(runner, seeded, "list", "--owner", "unassigned").output


def test_list_due_before_is_strict_and_skips_undated(runner, seeded):
    out = run(runner, seeded, "list", "--due-before", "2026-03-06").output
    assert "Fix the login bug" in out and "Ship the release" not in out  # 03-06 not before 03-06
    assert "Plan the retro" not in out
    out = run(runner, seeded, "list", "--due-before", "2026-03-07").output
    assert "Ship the release" in out


def test_list_filters_combine(runner, seeded):
    out = run(
        runner, seeded, "list", "--owner", "Sam", "--status", "overdue", "--today", TODAY
    ).output
    assert ids(out) and "Ship the release" in out and "Write the docs" not in out


def test_list_sorted_by_due_date_undated_last(runner, seeded):
    out = run(runner, seeded, "list", "--today", TODAY).output
    assert (
        out.index("Fix the login bug") < out.index("Ship the release") < out.index("Plan the retro")
    )


@pytest.mark.parametrize("opt", ["--today", "--due-before"])
def test_list_bad_date_is_usage_error(runner, seeded, opt):
    res = run(runner, seeded, "list", opt, "13/45/2026")
    assert res.exit_code == 2 and "YYYY-MM-DD" in res.output


def test_list_empty_db(runner, db):
    assert "No items match." in run(runner, db, "list").output


# ----------------------------------------------------------------- done


def test_done_marks_item_and_list_reflects_it(runner, seeded):
    out = run(runner, seeded, "list", "--status", "open").output
    target = ids(out)[0]
    res = run(runner, seeded, "done", str(target))
    assert res.exit_code == 0 and f"Item {target} marked done" in res.output
    assert target not in ids(run(runner, seeded, "list", "--status", "open").output)
    assert target in ids(run(runner, seeded, "list", "--status", "done").output)
    assert "already done" in run(runner, seeded, "done", str(target)).output


def test_done_unknown_id_is_clear_error(runner, seeded):
    res = run(runner, seeded, "done", "9999")
    assert res.exit_code == 1 and "No item with id 9999" in res.output


def test_done_non_integer_id_is_usage_error(runner, seeded):
    assert run(runner, seeded, "done", "abc").exit_code == 2


# ----------------------------------------------------------------- followup


@pytest.fixture
def no_mcp(monkeypatch):
    def boom(cfg):
        raise AssertionError("MCP client must not be created")

    monkeypatch.setattr(cli, "McpDraftClient", boom)


def test_followup_dry_run_prints_overdue_first_and_touches_nothing(runner, seeded, env, no_mcp):
    res = run(
        runner,
        seeded,
        "followup",
        "Sam Okafor",
        "--dry-run",
        "--today",
        TODAY,
        env={"ACTIONTRACK_GMAIL_MCP_COMMAND": "should-not-run"},
    )
    assert res.exit_code == 0, res.output
    out = res.output
    assert "dry run" in out and "Subject: Action items follow-up: 3 open (1 overdue)" in out
    assert out.index("Overdue (1)") < out.index("Ship the release") < out.index("Open (2)")
    assert out.index("Open (2)") < out.index("Write the docs") < out.index("Plan the retro")
    assert not (env / "drafts").exists()  # nothing written


def test_followup_dry_run_excludes_done_and_other_owners(runner, seeded):
    out = run(runner, seeded, "followup", "rahul", "--dry-run", "--today", TODAY).output
    assert "Tidy the repo" in out and "Deploy the beta" not in out and "Ship the release" not in out


def test_followup_accepts_unique_prefix(runner, seeded):
    out = run(runner, seeded, "followup", "Priya S", "--dry-run", "--today", TODAY).output
    assert "Hi Priya," in out and "Write the report" in out
    assert "Fix the login bug" not in out  # that is Priya Nair's
    assert "ambiguous owner may also be Priya Shah" in out  # the unresolved Priya item is flagged


def test_followup_ambiguous_name_is_reported(runner, seeded, env):
    res = run(runner, seeded, "followup", "Priya", "--dry-run")
    assert res.exit_code == 1
    assert "ambiguous" in res.output and "Priya Nair" in res.output and "Priya Shah" in res.output
    assert not (env / "drafts").exists()


def test_followup_unassigned_gives_clear_message(runner, seeded):
    res = run(runner, seeded, "followup", "unassigned", "--dry-run")
    assert res.exit_code == 1
    assert "cannot be followed up" in res.output and "re-ingest" in res.output


def test_followup_unknown_owner(runner, seeded):
    res = run(runner, seeded, "followup", "Zed", "--dry-run")
    assert (
        res.exit_code == 1 and "No owner matches 'Zed'" in res.output and "Sam Okafor" in res.output
    )


def test_followup_owner_with_nothing_open(runner, seeded):
    res = run(runner, seeded, "followup", "Karan", "--dry-run")
    assert res.exit_code == 0 and "No open items for Karan Joshi" in res.output


def test_followup_needs_owner_or_all(runner, seeded):
    assert run(runner, seeded, "followup").exit_code == 2
    assert run(runner, seeded, "followup", "Sam", "--all").exit_code == 2


def test_followup_all_dry_run_one_email_per_owner_with_open_items(runner, seeded, no_mcp):
    res = run(runner, seeded, "followup", "--all", "--dry-run", "--today", TODAY)
    assert res.exit_code == 0, res.output
    out = res.output
    assert out.count("DRAFT for") == 4  # Priya Nair, Priya Shah, Rahul Mehta, Sam Okafor
    for name in ("Priya Nair", "Priya Shah", "Rahul Mehta", "Sam Okafor"):
        assert f"DRAFT for {name}" in out
    assert "DRAFT for Karan" not in out  # only done items
    assert "4 draft(s) printed." in out
    assert "Not followed up: 1 open item(s) are unassigned" in out
    assert "Not followed up: 1 open item(s) have an ambiguous owner" in out


def test_followup_with_fake_client_creates_drafts_not_files(runner, seeded, env, monkeypatch):
    fake = FakeDraftClient()
    monkeypatch.setattr(cli, "McpDraftClient", lambda cfg: fake)
    res = run(
        runner,
        seeded,
        "followup",
        "--all",
        "--today",
        TODAY,
        env={"ACTIONTRACK_GMAIL_MCP_COMMAND": "configured"},
    )
    assert res.exit_code == 0, res.output
    assert sorted(d.owner for d in fake.drafts) == [
        "Priya Nair",
        "Priya Shah",
        "Rahul Mehta",
        "Sam Okafor",
    ]
    assert fake.tool_calls == ["create_draft"] * 4
    sam = next(d for d in fake.drafts if d.owner == "Sam Okafor")
    assert sam.subject == "Action items follow-up: 3 open (1 overdue)"
    assert "NOT sent" in res.output
    assert not (env / "drafts").exists()


def test_followup_to_option_and_people_file(runner, seeded, monkeypatch, env):
    fake = FakeDraftClient()
    monkeypatch.setattr(cli, "McpDraftClient", lambda cfg: fake)
    cfg = {"ACTIONTRACK_GMAIL_MCP_COMMAND": "configured"}
    run(runner, seeded, "followup", "Sam", "--to", "sam@example.com", env=cfg)
    assert fake.drafts[-1].to == ["sam@example.com"]
    people = env / "people.json"
    people.write_text('{"Rahul Mehta": "rahul@example.com"}')
    run(runner, seeded, "followup", "Rahul", env={**cfg, "ACTIONTRACK_PEOPLE": str(people)})
    assert fake.drafts[-1].to == ["rahul@example.com"]


def test_followup_falls_back_to_eml_when_mcp_not_configured(runner, seeded, env):
    res = run(runner, seeded, "followup", "Sam", "--today", TODAY)
    assert res.exit_code == 0, res.output
    eml = env / "drafts" / "sam-okafor-2026-03-20.eml"
    assert eml.exists()
    assert "Gmail MCP server not configured" in res.output
    assert "drafts/sam-okafor-2026-03-20.eml" in res.output
    assert "Subject: Action items follow-up" in res.output  # printed too
    assert "Ship the release" in eml.read_text()


def test_followup_falls_back_when_mcp_fails(runner, seeded, env, monkeypatch):
    monkeypatch.setattr(
        cli, "McpDraftClient", lambda cfg: FakeDraftClient(fail_with=DraftError("boom"))
    )
    res = run(
        runner,
        seeded,
        "followup",
        "Sam",
        "--today",
        TODAY,
        env={"ACTIONTRACK_GMAIL_MCP_COMMAND": "configured"},
    )
    assert res.exit_code == 0 and "boom" in res.output
    assert (env / "drafts" / "sam-okafor-2026-03-20.eml").exists()


def test_followup_custom_drafts_dir(runner, seeded, env):
    run(runner, seeded, "followup", "Sam", "--today", TODAY, "--drafts-dir", str(env / "out"))
    assert (env / "out" / "sam-okafor-2026-03-20.eml").exists()


def test_followup_refuses_a_send_tool_override(runner, seeded, env):
    res = run(
        runner,
        seeded,
        "followup",
        "Sam",
        env={"ACTIONTRACK_GMAIL_MCP_COMMAND": "x", "ACTIONTRACK_GMAIL_DRAFT_TOOL": "send_message"},
    )
    assert res.exit_code == 1 and "Refusing" in res.output
    assert not (env / "drafts").exists()


def test_help_and_version(runner):
    assert "followup" in runner.invoke(app, ["--help"]).output
    assert runner.invoke(app, ["--version"]).output.startswith("actiontrack ")
    assert Path(cli.__file__).name == "cli.py"
