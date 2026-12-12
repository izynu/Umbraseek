"""Shared screen building blocks.

Most leaves are a form followed by an execution view. Rather than repeat that
layout a dozen times, these helpers provide a consistent form panel, a live log
panel, and an async runner that streams job events into the panel while the
user keeps navigating.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, Select, Static

from ...jobs.manager import EventKind, Job, JobEvent
from ..widgets import MenuEntry, MenuList


class FormField:
    def __init__(self, field_id: str, label: str, *, placeholder: str = "", value: str = "",
                 kind: str = "text", options: list[tuple[str, str]] | None = None,
                 help_text: str = ""):
        self.id = field_id
        self.label = label
        self.placeholder = placeholder
        self.value = value
        self.kind = kind  # text | select | password
        self.options = options or []
        self.help_text = help_text

    def build(self) -> Widget:
        if self.kind == "select":
            # Do not pass value= here: Textual validates it against the option
            # list before children exist. The first option is selected by
            # default, so leaving it unset is correct.
            widget = Select(self.options, id=self.id, allow_blank=False)
            widget.styles.margin = (0, 0, 1, 0)
            return widget
        widget = Input(placeholder=self.placeholder, value=self.value, id=self.id)
        widget.styles.margin = (0, 0, 1, 0)
        return widget


class FormScreen(Vertical):
    """Title, explanatory text, labelled fields, submit button."""

    def __init__(self, title: str, intro: str, fields: list[FormField],
                 submit_label: str = "Run", *, on_submit: Callable[[dict[str, str]], None] | None = None,
                 id: str | None = None):
        super().__init__(id=id)
        self._title = title
        self._intro = intro
        self._fields = fields
        self._submit_label = submit_label
        self._on_submit = on_submit

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        if self._intro:
            yield Static(self._intro, classes="form-intro")
        for field in self._fields:
            yield Label(field.label, classes="field-label")
            if field.help_text:
                yield Static(field.help_text, classes="field-help")
            yield field.build()
        with Horizontal(classes="actions"):
            yield Button(self._submit_label, variant="primary", id="submit")
            yield Button("Back", id="cancel")

    def values(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for field in self._fields:
            try:
                widget = self.query_one(f"#{field.id}")
            except Exception:
                out[field.id] = ""
                continue
            value = getattr(widget, "value", "")
            if isinstance(value, tuple):
                value = value[0] if value else ""
            out[field.id] = str(value or "").strip()
        return out

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id == "submit" and self._on_submit is not None:
            self._on_submit(self.values())


class AppMessage(Static):
    """Tiny message carrier so screens can ask the app to navigate without
    importing it (and creating a cycle)."""

    def __init__(self, action: str, **payload: Any):
        super().__init__()
        self.action = action
        self.payload = payload


class LogPanel(Vertical):
    """Streams job events as they happen."""

    MAX_LINES = 400

    def __init__(self, *, id: str | None = None):
        super().__init__(id=id)
        self._lines: list[str] = []
        self._status = "idle"
        self._counters: dict[str, int] = {}
        self._started: float | None = None
        self._finished: float | None = None

    def compose(self) -> ComposeResult:
        yield Static("", id="log-status")
        with VerticalScroll(id="log-scroll"):
            yield Static("", id="log-body")

    def on_mount(self) -> None:
        self._refresh_view()

    def set_status(self, text: str) -> None:
        self._status = text
        self._refresh_view()

    def attach(self, job: Job) -> None:
        job.subscribe(self.handle_job_event)

    def handle_job_event(self, event: JobEvent) -> None:
        # Named to avoid Textual's on_event dispatch slot, which is reserved for
        # widget messages.
        kind = event.kind
        if kind is EventKind.STAGE_STARTED:
            self._lines.append(f"[#4ec9b0]▸ {event.message}[/#4ec9b0]")
        elif kind is EventKind.STAGE_FINISHED:
            elapsed = event.data.get("elapsed")
            suffix = f" ({elapsed}s)" if elapsed is not None else ""
            self._lines.append(f"[#3fb950]  completed: {event.message}{suffix}[/#3fb950]")
        elif kind is EventKind.RESULT_FOUND:
            self._lines.append(f"[#8b949e]{event.message}[/#8b949e]")
        elif kind is EventKind.RESULT_VERIFIED:
            self._lines.append(f"[#5aa9e6]{event.message}[/#5aa9e6]")
        elif kind is EventKind.WARNING:
            self._lines.append(f"[#d29922]warning: {event.message}[/#d29922]")
        elif kind is EventKind.ERROR:
            self._lines.append(f"[#f85149]error: {event.message}[/#f85149]")
        elif kind is EventKind.PROVIDER_FAILED:
            self._lines.append(f"[#d29922]provider: {event.message}[/#d29922]")
        elif kind is EventKind.LOG:
            self._lines.append(f"[#c9d1d9]{event.message}[/#c9d1d9]")
        elif kind is EventKind.JOB_STARTED:
            self._status = "running"
        elif kind is EventKind.JOB_FINISHED:
            summary = event.data.get("summary", {})
            self._status = summary.get("status", "finished")
            self._counters = summary.get("counters", {})
            self._lines.append(f"[bold]job {self._status} in {summary.get('elapsed', '?')}s[/bold]")
        elif kind is EventKind.JOB_CANCELLED:
            self._status = "cancelled"
        if len(self._lines) > self.MAX_LINES:
            self._lines = self._lines[-self.MAX_LINES:]
        self._refresh_view()

    def _refresh_view(self) -> None:
        try:
            body = self.query_one("#log-body", Static)
            status = self.query_one("#log-status", Static)
        except Exception:
            return
        body.update("\n".join(self._lines) if self._lines else "[dim]no events yet[/dim]")
        try:
            scroll = self.query_one("#log-scroll", VerticalScroll)
            scroll.scroll_end(animate=False)
        except Exception:
            pass
        parts = [f"[bold]{self._status}[/bold]"]
        for key in ("results_found", "results_unique", "verified_reachable", "verified_failed", "errors"):
            if key in self._counters:
                parts.append(f"{key.replace('_', ' ')}: {self._counters[key]}")
        status.update("   ".join(parts))


class ResultSummary(Vertical):
    """The final operations screen."""

    def __init__(self, id: str | None = None):
        super().__init__(id=id)

    def compose(self) -> ComposeResult:
        yield Static("", id="summary-body")

    def show(self, summary: dict[str, Any], result: Any = None) -> None:
        body = self.query_one("#summary-body", Static)
        counters = summary.get("counters", {})
        lines = [
            "[bold]Session complete[/bold]",
            "",
            f"topic:        {summary.get('topic', '')}",
            f"session:      {summary.get('job_id', '')}",
            f"status:       {summary.get('status', '')}",
            f"elapsed:      {summary.get('elapsed', 0)}s",
            f"queries sent: {counters.get('queries_sent', 0)}",
            f"results:      {counters.get('results_unique', 0)} unique "
            f"({counters.get('duplicates_removed', 0)} duplicates removed)",
            f"reachable:    {counters.get('verified_reachable', 0)}",
            f"unreachable:  {counters.get('verified_failed', 0)}",
            f"skipped:      {counters.get('verified_skipped', 0)}",
        ]
        providers = summary.get("providers", {})
        if providers:
            lines.append("")
            lines.append("providers:")
            for name, info in providers.items():
                lines.append(f"  {name:<14} {info.get('status', '?'):<10} {info.get('hits', 0)} hits")
        if summary.get("errors"):
            lines.append("")
            lines.append("[#f85149]errors:[/#f85149]")
            for err in summary["errors"][:8]:
                lines.append(f"  {err}")
        if result is not None:
            paths = getattr(result, "report_paths", {}) or {}
            if paths:
                lines.append("")
                lines.append("reports:")
                for kind, path in paths.items():
                    lines.append(f"  {kind}: {path}")
        body.update("\n".join(lines))
