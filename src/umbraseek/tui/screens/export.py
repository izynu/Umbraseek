"""Export screens."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Button, Static

from ...exports import export_session
from ..screens.common import AppMessage
from ..screens.dispatch import ScreenContext, register


class ExportPanel(Vertical):
    def __init__(self, ctx: ScreenContext, fmt: str, title: str, intro: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self.fmt = fmt
        self._title = title
        self._intro = intro

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        sessions = self.ctx.db.list_sessions(limit=15)
        if not sessions:
            yield Static("[dim]No sessions to export yet.[/dim]")
        for row in sessions:
            yield Button(f"export  {row.id}  ·  {row.topic[:40]}", id=f"exp-{row.id}")
        yield Button("Back", id="cancel")
        yield Static("", id="export-status")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if bid and bid.startswith("exp-"):
            session_id = bid.split("-", 1)[1]
            try:
                path = export_session(self.ctx.db, session_id, self.fmt, self.ctx.settings.exports_dir)
            except Exception as exc:
                self.query_one("#export-status", Static).update(f"[#f85149]{exc}[/#f85149]")
                return
            self.query_one("#export-status", Static).update(f"[#3fb950]wrote {path}[/#3fb950]")
            self.post_message(AppMessage("toast", text=f"exported to {path}"))


@register("export.json")
def export_json_screen(ctx):
    return ExportPanel(ctx, "json", "Export JSON", "A complete machine-readable bundle: session, queries, results, verification.")


@register("export.csv")
def export_csv_screen(ctx):
    return ExportPanel(ctx, "csv", "Export CSV", "One row per result, suitable for a spreadsheet.")


@register("export.markdown")
def export_markdown_screen(ctx):
    return ExportPanel(ctx, "markdown", "Export Markdown", "A readable report with a results table and a limitations note.")


@register("export.html")
def export_html_screen(ctx):
    return ExportPanel(ctx, "html", "Export HTML", "A self-contained page with no external assets or scripts.")


@register("export.summary")
def export_summary(ctx):
    return ExportPanel(ctx, "markdown", "Research summary", "The Markdown report opens with a summary section.")


@register("export.provider")
def export_provider(ctx):
    panel = ExportPanel(ctx, "json", "Provider report",
                        "The JSON bundle includes per-provider yield and errors in the session stats. "
                        "Choose a session to write it.")
    return panel


@register("export.verification")
def export_verification(ctx):
    return ExportPanel(ctx, "csv", "Verification report",
                       "The CSV includes the latest verification state per result. "
                       "Use the JSON export for the full history.")


@register("export.discovery")
def export_discovery(ctx):
    return ExportPanel(ctx, "json", "Discovery report",
                       "Discovery sessions are exported as JSON, including the crawl graph.")
