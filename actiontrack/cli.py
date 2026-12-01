"""Typer CLI. The only module that prints, reads the environment, or reads the clock."""

from __future__ import annotations

import json
import os
from datetime import date
from enum import StrEnum
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from . import __version__
from .composer import build_followup
from .drafts import (
    EmlFallbackClient,
    McpConfig,
    McpDraftClient,
    NeverSendError,
    create_draft_with_fallback,
)
from .ingest import ingest_folder
from .models import AMBIGUOUS, UNASSIGNED, Draft, Item
from .owners import match_owner_query
from .store import Store, StoreError

DEFAULT_DB = Path.home() / ".actiontrack" / "actiontrack.db"
NOT_CONFIGURED = (
    "Gmail MCP server not configured (set ACTIONTRACK_GMAIL_MCP_COMMAND or "
    "ACTIONTRACK_GMAIL_MCP_URL); draft saved locally instead"
)

app = typer.Typer(
    add_completion=False,
    no_args_is_help=True,
    help="Track action items from meeting notes and draft (never send) follow-up emails.",
)


class Status(StrEnum):
    open = "open"
    done = "done"
    overdue = "overdue"


def _console() -> Console:
    return Console(highlight=False)


def _fail(message: str, code: int = 1) -> typer.Exit:
    typer.echo(message, err=True)
    return typer.Exit(code)


def _version(value: bool) -> None:
    if value:
        typer.echo(f"actiontrack {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    db: Path | None = typer.Option(
        None, "--db", envvar="ACTIONTRACK_DB", help=f"SQLite database path (default: {DEFAULT_DB})."
    ),
    version: bool = typer.Option(False, "--version", callback=_version, is_eager=True),
) -> None:
    ctx.obj = db or DEFAULT_DB


def _open_store(ctx: typer.Context) -> Store:
    try:
        return Store(ctx.obj)
    except StoreError as exc:
        raise _fail(str(exc)) from exc


def _parse_date(value: str | None, option: str) -> date | None:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise typer.BadParameter(
            f"'{value}' is not a valid YYYY-MM-DD date", param_hint=option
        ) from exc


# ------------------------------------------------------------------ ingest


@app.command()
def ingest(
    ctx: typer.Context,
    folder: Path = typer.Argument(..., help="Folder containing .md meeting notes."),
) -> None:
    """Parse every note in FOLDER and add its action items (idempotent)."""
    store = _open_store(ctx)
    try:
        s = ingest_folder(store, folder)
    except NotADirectoryError as exc:
        raise _fail(f"Not a folder: {folder}") from exc
    finally:
        store.close()
    out = _console()
    out.print("[bold]Ingest summary[/bold]", highlight=False)
    out.print(f"  Files parsed:       {len(s.parsed)}")
    out.print(f"  Files skipped:      {len(s.skipped)}")
    for name, reason in s.skipped:
        out.print(Text(f"    - {name}: {reason}"))
    out.print(f"  Items added:        {s.items_added}")
    out.print(f"  Duplicates merged:  {s.duplicates_merged}")
    if s.already_known:
        out.print(f"  Already known:      {s.already_known} (unchanged since last ingest)")


# ------------------------------------------------------------------ list


def _owner_cell(item: Item) -> Text:
    if item.owner == AMBIGUOUS:
        return Text("⚠ ambiguous: " + " | ".join(item.owner_candidates), style="yellow")
    if item.owner == UNASSIGNED:
        return Text("⚠ unassigned", style="yellow")
    return Text(item.owner)


def _status_label(item: Item, today: date) -> tuple[str, str]:
    if item.status == "done":
        return "done", "green"
    if item.is_overdue(today):
        return "overdue", "bold red"
    return "open", ""


def _owner_matches(item: Item, query: str) -> bool:
    return bool(match_owner_query(query, [item.owner, *item.owner_candidates]))


@app.command(name="list")
def list_items(
    ctx: typer.Context,
    owner: str | None = typer.Option(None, "--owner", help="Full name or unique prefix."),
    status: Status | None = typer.Option(
        None, "--status", help="open (includes overdue), done, or overdue."
    ),
    due_before: str | None = typer.Option(
        None, "--due-before", help="YYYY-MM-DD (strictly before)."
    ),
    today: str | None = typer.Option(None, "--today", help="Override today's date (YYYY-MM-DD)."),
) -> None:
    """Show action items in a table."""
    today_d = _parse_date(today, "--today") or date.today()
    cutoff = _parse_date(due_before, "--due-before")
    store = _open_store(ctx)
    try:
        items = store.all_items()
    finally:
        store.close()

    if owner:
        items = [i for i in items if _owner_matches(i, owner)]
    if status == Status.open:
        items = [i for i in items if i.status == "open"]
    elif status == Status.done:
        items = [i for i in items if i.status == "done"]
    elif status == Status.overdue:
        items = [i for i in items if i.is_overdue(today_d)]
    if cutoff:
        items = [i for i in items if i.due_date is not None and i.due_date < cutoff]
    items.sort(key=lambda i: (i.due_date is None, i.due_date or date.max, i.id))

    out = _console()
    if not items:
        out.print("No items match.")
        return
    table = Table(show_lines=False, header_style="bold")
    for col in ("ID", "Owner", "Task", "Due", "Status", "Meeting", "Seen"):
        table.add_column(col, no_wrap=col in {"ID", "Due", "Status", "Meeting", "Seen"})
    for i in items:
        label, style = _status_label(i, today_d)
        table.add_row(
            str(i.id),
            _owner_cell(i),
            Text(i.task),
            i.due_date.isoformat() if i.due_date else "—",
            Text(label, style=style),
            i.meeting_date.isoformat(),
            str(len(i.sources) or 1),
        )
    out.print(table)
    n_open = sum(i.status == "open" for i in items)
    n_over = sum(i.is_overdue(today_d) for i in items)
    out.print(f"{len(items)} items: {n_open} open ({n_over} overdue), {len(items) - n_open} done")
    n_unowned = sum(i.owner in (UNASSIGNED, AMBIGUOUS) for i in items)
    if n_unowned:
        out.print(
            f"\u26a0 {n_unowned} item(s) have no owner or an ambiguous owner "
            "and cannot be followed up."
        )


# ------------------------------------------------------------------ done


@app.command()
def done(
    ctx: typer.Context, item_id: int = typer.Argument(..., help="Item id from `list`.")
) -> None:
    """Mark an item as done."""
    store = _open_store(ctx)
    try:
        outcome = store.mark_done(item_id)
    finally:
        store.close()
    if outcome == "missing":
        raise _fail(f"No item with id {item_id}. Run `actiontrack list` to see valid ids.")
    typer.echo(
        f"Item {item_id} marked done" if outcome == "done" else f"Item {item_id} was already done"
    )


# ------------------------------------------------------------------ followup


def _load_people() -> dict[str, str]:
    path = os.environ.get("ACTIONTRACK_PEOPLE")
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return {str(k).lower(): str(v) for k, v in data.items()}
    except (OSError, ValueError, AttributeError):
        typer.echo(
            f"Warning: could not read people file {path}; drafting without recipients.", err=True
        )
        return {}


def _print_draft(draft: Draft, header: str) -> None:
    typer.echo(f"----- {header} -----")
    typer.echo(f"To: {', '.join(draft.to) if draft.to else '(no recipient set)'}")
    typer.echo(f"Subject: {draft.subject}")
    typer.echo("")
    typer.echo(draft.body)
    typer.echo("-" * 40)


def _ids(items: list[Item]) -> str:
    return ", ".join(str(i.id) for i in items)


def _unfollowable_note(items: list[Item]) -> list[str]:
    unassigned = [i for i in items if i.status == "open" and i.owner == UNASSIGNED]
    ambiguous = [i for i in items if i.status == "open" and i.owner == AMBIGUOUS]
    lines = []
    if unassigned:
        lines.append(
            f"{len(unassigned)} open item(s) are unassigned and cannot be followed up "
            f"(ids: {_ids(unassigned)}). Add an owner in the note and re-ingest."
        )
    if ambiguous:
        lines.append(
            f"{len(ambiguous)} open item(s) have an ambiguous owner and were skipped "
            f"(ids: {_ids(ambiguous)}); use a full name in the note and re-ingest."
        )
    return lines


@app.command()
def followup(
    ctx: typer.Context,
    owner: str | None = typer.Argument(None, help="Full name or unique prefix of the owner."),
    all_owners: bool = typer.Option(False, "--all", help="One draft per owner with open items."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Print the email; do not touch Gmail."),
    to: list[str] = typer.Option([], "--to", help="Recipient address (single owner only)."),
    today: str | None = typer.Option(None, "--today", help="Override today's date (YYYY-MM-DD)."),
    drafts_dir: Path = typer.Option(Path("drafts"), "--drafts-dir", help="Fallback .eml folder."),
) -> None:
    """Draft a follow-up email (open + overdue items, overdue first). Never sends."""
    today_d = _parse_date(today, "--today") or date.today()
    if not owner and not all_owners:
        raise _fail("Give an owner name or use --all.", 2)
    if owner and all_owners:
        raise _fail("Use either an owner or --all, not both.", 2)

    store = _open_store(ctx)
    try:
        items = store.all_items()
    finally:
        store.close()
    real_owners = sorted({i.owner for i in items if i.owner not in (UNASSIGNED, AMBIGUOUS)})

    if all_owners:
        targets = sorted({i.owner for i in items if i.status == "open"} & set(real_owners))
    else:
        assert owner is not None
        if owner.strip().lower() == UNASSIGNED:
            raise _fail(
                "Unassigned items cannot be followed up: there is no one to email.\n"
                + "\n".join(_unfollowable_note(items) or ["(There are no open unassigned items.)"])
            )
        matches = match_owner_query(owner, real_owners)
        if not matches:
            hint = ", ".join(real_owners) or "none yet - run `actiontrack ingest` first"
            raise _fail(f"No owner matches '{owner}'. Known owners: {hint}")
        if len(matches) > 1:
            raise _fail(
                f"'{owner}' is ambiguous: it matches {' and '.join(matches)}. "
                "Use the full name to choose one."
            )
        targets = matches

    people = _load_people()
    cfg = McpConfig.from_env(os.environ)
    try:
        primary = None if (dry_run or cfg is None) else McpDraftClient(cfg)
    except NeverSendError as exc:
        raise _fail(str(exc)) from exc
    fallback = EmlFallbackClient(drafts_dir, today_d.isoformat())

    drafted = 0
    for name in targets:
        mine = [i for i in items if i.owner == name and i.status == "open"]
        if not mine:
            typer.echo(f"No open items for {name}.")
            continue
        recipients = (
            list(to)
            if (to and not all_owners)
            else ([people[name.lower()]] if name.lower() in people else [])
        )
        draft = build_followup(name, mine, today_d, recipients)
        if dry_run:
            _print_draft(draft, f"DRAFT for {name} (dry run: nothing created)")
            drafted += 1
            continue
        try:
            result = create_draft_with_fallback(draft, primary, fallback, NOT_CONFIGURED)
        except NeverSendError as exc:
            raise _fail(str(exc)) from exc
        drafted += 1
        if result.where == "eml":
            _print_draft(draft, f"DRAFT for {name}")
            typer.echo(f"Saved to {result.ref}\nNote: {result.message}")
        else:
            typer.echo(
                f"Draft created for {name} (NOT sent; review it in Gmail Drafts): {result.ref}"
            )

    if all_owners:
        typer.echo(f"{drafted} draft(s) {'printed' if dry_run else 'created'}.")
        for line in _unfollowable_note(items):
            typer.echo(f"Not followed up: {line}")
    elif owner and targets:
        extra = [
            i
            for i in items
            if i.owner == AMBIGUOUS and i.status == "open" and _owner_matches(i, targets[0])
        ]
        if extra:
            typer.echo(
                f"Note: {len(extra)} open item(s) with an ambiguous owner may also be "
                f"{targets[0]}'s (ids: {_ids(extra)}); they were not included."
            )
