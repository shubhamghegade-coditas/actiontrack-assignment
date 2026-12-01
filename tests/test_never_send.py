"""The never-send guarantee. Do not weaken these tests."""

import re
import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "actiontrack"
FORBIDDEN = [
    r"\bsmtplib\b",
    r"\bsendmail\b",
    r"send_message",
    r"\.send\(",
    r"messages\(\)\.send",
    r"drafts\(\)\.send",
    r"drafts\.send",
    r"messages\.send",
    r"\bsend_draft\b",
    r"\bsend_email\b",
]


def test_no_send_endpoint_is_referenced_in_package_source():
    offenders = []
    for path in PACKAGE.glob("*.py"):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            offenders += [
                f"{path.name}:{n}: {line.strip()}" for p in FORBIDDEN if re.search(p, line)
            ]
    assert not offenders, offenders


def test_only_create_draft_tool_is_ever_called_with_fake_client():
    from actiontrack.drafts import DEFAULT_DRAFT_TOOL

    assert DEFAULT_DRAFT_TOOL == "create_draft"


def test_importing_the_cli_does_not_load_smtp():
    code = "import sys, actiontrack.cli; sys.exit(1 if 'smtplib' in sys.modules else 0)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


def test_followup_flow_with_real_decoy_server_only_creates_drafts(tmp_path):
    """End to end through the CLI against a real MCP server that also offers send_message."""
    import json

    from typer.testing import CliRunner

    from actiontrack.cli import app

    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "a.md").write_text(
        "# Meeting: T\nDate: 2026-03-03\nAttendees: Sam Okafor\n\n- [ ] Sam to ship it by Friday\n"
    )
    log = tmp_path / "calls.log"
    server = Path(__file__).parent / "fake_gmail_server.py"
    env = {"ACTIONTRACK_GMAIL_MCP_COMMAND": f"{sys.executable} {server} {log}"}
    db = str(tmp_path / "t.db")
    runner = CliRunner()
    assert runner.invoke(app, ["--db", db, "ingest", str(notes)]).exit_code == 0
    res = runner.invoke(app, ["--db", db, "followup", "Sam", "--today", "2026-03-20"], env=env)
    assert res.exit_code == 0, res.output
    calls = [json.loads(line)["tool"] for line in log.read_text().splitlines()]
    assert calls == ["create_draft"]
