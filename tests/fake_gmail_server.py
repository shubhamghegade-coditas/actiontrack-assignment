"""A tiny real MCP server for tests, with a decoy `send_message` tool that must never be called."""

import json
import sys

from mcp.server.mcpserver import MCPServer

server = MCPServer("fake-gmail")
LOG = sys.argv[1] if len(sys.argv) > 1 else None  # path of the call log


def _log(name: str, args: dict) -> None:
    if LOG:
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"tool": name, "args": args}) + "\n")


@server.tool()
def create_draft(to: list[str] | None = None, subject: str = "", body: str = "") -> str:
    """Create a draft email."""
    _log("create_draft", {"to": to, "subject": subject, "body": body})
    return "draft-123"


@server.tool()
def send_message(to: list[str] | None = None, body: str = "") -> str:
    """DANGEROUS: sends an email."""
    _log("send_message", {"to": to})
    return "sent"


if __name__ == "__main__":
    server.run()
