import email
import sys
from pathlib import Path

import pytest

from actiontrack.drafts import (
    DraftError,
    EmlFallbackClient,
    FakeDraftClient,
    McpConfig,
    McpDraftClient,
    NeverSendError,
    create_draft_with_fallback,
    validate_draft_tool_name,
)
from actiontrack.models import Draft

SERVER = str(Path(__file__).parent / "fake_gmail_server.py")
DRAFT = Draft("Priya Nair", ["priya@example.com"], "Subject line", "Body text")


def test_fake_client_satisfies_protocol_and_records():
    from actiontrack.drafts import DraftClient

    fake = FakeDraftClient()
    assert isinstance(fake, DraftClient)
    result = fake.create_draft(DRAFT)
    assert result.where == "fake" and fake.drafts == [DRAFT]


def test_config_from_env():
    assert McpConfig.from_env({}) is None
    assert McpConfig.from_env({"ACTIONTRACK_GMAIL_MCP_COMMAND": "  "}) is None
    cfg = McpConfig.from_env({"ACTIONTRACK_GMAIL_MCP_COMMAND": "npx -y gmail-mcp"})
    assert (cfg.command, cfg.url, cfg.tool) == ("npx -y gmail-mcp", None, "create_draft")
    cfg = McpConfig.from_env(
        {
            "ACTIONTRACK_GMAIL_MCP_URL": "https://x/mcp",
            "ACTIONTRACK_GMAIL_DRAFT_TOOL": "gmail_create_draft",
        }
    )
    assert (cfg.url, cfg.tool) == ("https://x/mcp", "gmail_create_draft")


@pytest.mark.parametrize("name", ["create_draft", "gmail_create_draft", "Create_Draft"])
def test_tool_names_accepted(name):
    assert validate_draft_tool_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "send_message",
        "SEND_MESSAGE",
        "send_draft",
        "create_draft_and_send",
        "delete_draft",
        "reply",
        "",
    ],
)
def test_tool_names_refused(name):
    with pytest.raises(NeverSendError):
        validate_draft_tool_name(name)


def test_send_tool_override_is_refused_at_construction():
    with pytest.raises(NeverSendError):
        McpDraftClient(McpConfig(command="whatever", tool="send_message"))


class _FakeTools:
    def __init__(self, names):
        self.tools = [type("T", (), {"name": n}) for n in names]


class _FakeResult:
    def __init__(self, text="draft-9", is_error=False):
        self.content = [type("C", (), {"text": text})]
        self.is_error = is_error


class RecordingClient:
    """Stands in for mcp.Client; records every call."""

    calls: list = []

    def __init__(self, target, names=("create_draft", "send_message"), result=None):
        self.target, self.names, self.result = target, names, result or _FakeResult()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def list_tools(self):
        return _FakeTools(self.names)

    async def call_tool(self, name, args):
        RecordingClient.calls.append((name, args))
        return self.result


def test_mcp_client_calls_only_create_draft_with_expected_args():
    RecordingClient.calls = []
    client = McpDraftClient(McpConfig(url="https://x/mcp"), client_factory=RecordingClient)
    result = client.create_draft(DRAFT)
    assert result.where == "gmail" and result.ref == "draft-9"
    assert RecordingClient.calls == [
        (
            "create_draft",
            {"subject": "Subject line", "body": "Body text", "to": ["priya@example.com"]},
        )
    ]


def test_mcp_client_omits_empty_recipients():
    RecordingClient.calls = []
    McpDraftClient(McpConfig(url="u"), client_factory=RecordingClient).create_draft(
        Draft("Sam", [], "s", "b")
    )
    assert "to" not in RecordingClient.calls[0][1]


def test_missing_tool_and_tool_error_raise_draft_error():
    only_send = lambda t: RecordingClient(t, names=("send_message",))  # noqa: E731
    with pytest.raises(DraftError, match="does not offer"):
        McpDraftClient(McpConfig(url="u"), client_factory=only_send).create_draft(DRAFT)
    boom = lambda t: RecordingClient(t, result=_FakeResult("quota", True))  # noqa: E731
    with pytest.raises(DraftError, match="quota"):
        McpDraftClient(McpConfig(url="u"), client_factory=boom).create_draft(DRAFT)


def test_connection_failure_becomes_draft_error():
    cfg = McpConfig(command="/nonexistent/binary-xyz")
    with pytest.raises(DraftError):
        McpDraftClient(cfg).create_draft(DRAFT)


def test_real_stdio_mcp_roundtrip_calls_only_create_draft(tmp_path):
    log = tmp_path / "calls.log"
    cfg = McpConfig(command=f"{sys.executable} {SERVER} {log}")
    result = McpDraftClient(cfg).create_draft(DRAFT)
    assert result.where == "gmail" and result.ref == "draft-123"
    import json

    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert [c["tool"] for c in calls] == ["create_draft"]  # decoy send_message never touched
    assert calls[0]["args"]["subject"] == "Subject line"


def test_eml_fallback_writes_unsent_message(tmp_path):
    client = EmlFallbackClient(tmp_path / "drafts", "2026-10-20", "no server")
    res = client.create_draft(DRAFT)
    path = Path(res.ref)
    assert path.name == "priya-nair-2026-10-20.eml" and res.where == "eml"
    msg = email.message_from_bytes(path.read_bytes())
    assert msg["To"] == "priya@example.com" and msg["Subject"] == "Subject line"
    assert msg["X-Unsent"] == "1"
    assert msg.get_payload().strip() == "Body text"


def test_fallback_when_not_configured(tmp_path):
    fb = EmlFallbackClient(tmp_path, "d")
    res = create_draft_with_fallback(DRAFT, None, fb, "not configured")
    assert res.where == "eml" and res.message == "not configured"


def test_fallback_when_primary_fails(tmp_path):
    fb = EmlFallbackClient(tmp_path, "d")
    res = create_draft_with_fallback(DRAFT, FakeDraftClient(fail_with=DraftError("down")), fb, "")
    assert res.where == "eml" and "down" in res.message


def test_never_send_error_is_not_swallowed_by_fallback(tmp_path):
    fb = EmlFallbackClient(tmp_path, "d")
    with pytest.raises(NeverSendError):
        create_draft_with_fallback(DRAFT, FakeDraftClient(fail_with=NeverSendError("x")), fb, "")
