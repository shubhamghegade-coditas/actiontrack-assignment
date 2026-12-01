"""Draft creation behind a small interface.

HARD RULE: this module (and the whole package) can only create drafts. There is no send path.
"""

from __future__ import annotations

import asyncio
import re
import shlex
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .models import Draft

DEFAULT_DRAFT_TOOL = "create_draft"
ENV_COMMAND = "ACTIONTRACK_GMAIL_MCP_COMMAND"
ENV_URL = "ACTIONTRACK_GMAIL_MCP_URL"
ENV_TOOL = "ACTIONTRACK_GMAIL_DRAFT_TOOL"


class NeverSendError(Exception):
    """Raised when anything tries to use a tool that is not a plain create-draft tool."""


class DraftError(Exception):
    """Draft creation failed (the caller falls back to an .eml file)."""


@dataclass
class DraftResult:
    where: str  # 'gmail' | 'eml' | 'fake'
    ref: str  # draft id / file path
    message: str = ""


@runtime_checkable
class DraftClient(Protocol):
    def create_draft(self, draft: Draft) -> DraftResult: ...


def validate_draft_tool_name(name: str) -> str:
    """The only tool the MCP client may call: a create-draft tool, never anything that sends."""
    lowered = name.lower()
    if "send" in lowered or "draft" not in lowered or "create" not in lowered:
        raise NeverSendError(
            f"Refusing to use MCP tool '{name}': only a create-draft tool is allowed, never send."
        )
    return name


# ---------------------------------------------------------------- MCP


@dataclass
class McpConfig:
    command: str | None = None
    url: str | None = None
    tool: str = DEFAULT_DRAFT_TOOL

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> McpConfig | None:
        command = (env.get(ENV_COMMAND) or "").strip() or None
        url = (env.get(ENV_URL) or "").strip() or None
        if not command and not url:
            return None
        return cls(command=command, url=url, tool=env.get(ENV_TOOL) or DEFAULT_DRAFT_TOOL)


def _default_client_factory(target: Any):
    from mcp import Client

    return Client(target)


class McpDraftClient:
    """Connects to the configured Gmail MCP server and calls only its create-draft tool."""

    def __init__(self, config: McpConfig, client_factory: Callable[[Any], Any] | None = None):
        self.config = config
        self.tool = validate_draft_tool_name(config.tool)
        self._factory = client_factory or _default_client_factory

    def _target(self) -> Any:
        if self.config.command:
            from mcp import StdioServerParameters

            parts = shlex.split(self.config.command)
            return StdioServerParameters(command=parts[0], args=parts[1:])
        return self.config.url

    def create_draft(self, draft: Draft) -> DraftResult:
        try:
            return asyncio.run(self._create(draft))
        except (NeverSendError, DraftError):
            raise
        except BaseException as exc:  # noqa: BLE001 - connection/protocol errors become fallbacks
            if isinstance(exc, KeyboardInterrupt):
                raise
            raise DraftError(f"{type(exc).__name__}: {exc}") from exc

    async def _create(self, draft: Draft) -> DraftResult:
        validate_draft_tool_name(self.tool)  # re-checked immediately before every call
        async with self._factory(self._target()) as client:
            tools = await client.list_tools()
            if self.tool not in {t.name for t in tools.tools}:
                raise DraftError(f"MCP server does not offer a '{self.tool}' tool")
            args: dict[str, Any] = {"subject": draft.subject, "body": draft.body}
            if draft.to:
                args["to"] = draft.to
            result = await client.call_tool(self.tool, args)
        text = " ".join(getattr(c, "text", "") for c in result.content).strip()
        if getattr(result, "is_error", False):
            raise DraftError(f"MCP tool '{self.tool}' returned an error: {text or 'unknown'}")
        return DraftResult(
            "gmail", text or "(created)", "Gmail draft created for review (not sent)"
        )


# ---------------------------------------------------------------- fake / fallback


class FakeDraftClient:
    """In-memory client for tests."""

    def __init__(self, fail_with: Exception | None = None):
        self.drafts: list[Draft] = []
        self.tool_calls: list[str] = []
        self._fail = fail_with

    def create_draft(self, draft: Draft) -> DraftResult:
        if self._fail:
            raise self._fail
        self.tool_calls.append(DEFAULT_DRAFT_TOOL)
        self.drafts.append(draft)
        return DraftResult("fake", f"fake-{len(self.drafts)}", "fake draft stored")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "draft"


class EmlFallbackClient:
    """Writes an unsent .eml file under ``drafts_dir``. Never touches the network."""

    def __init__(self, drafts_dir: Path, stamp: str, reason: str = ""):
        self.drafts_dir = Path(drafts_dir)
        self.stamp = stamp
        self.reason = reason

    def create_draft(self, draft: Draft) -> DraftResult:
        msg = EmailMessage()
        if draft.to:
            msg["To"] = ", ".join(draft.to)
        msg["Subject"] = draft.subject
        msg["X-Unsent"] = "1"  # opens as an editable draft in mail clients
        msg.set_content(draft.body)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)
        path = self.drafts_dir / f"{_slug(draft.owner)}-{self.stamp}.eml"
        path.write_bytes(bytes(msg))
        return DraftResult("eml", str(path), self.reason)


def create_draft_with_fallback(
    draft: Draft, primary: DraftClient | None, fallback: EmlFallbackClient, not_configured: str
) -> DraftResult:
    """Use the primary client; on absence or failure save an .eml instead and say why."""
    if primary is None:
        fallback.reason = not_configured
        return fallback.create_draft(draft)
    try:
        return primary.create_draft(draft)
    except NeverSendError:
        raise
    except Exception as exc:  # noqa: BLE001
        fallback.reason = f"Gmail draft creation failed ({exc}); saved locally instead"
        return fallback.create_draft(draft)
