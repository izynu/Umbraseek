"""Results, sessions and browse screens."""

from __future__ import annotations

import time

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Static

from ..screens.common import AppMessage
from ..screens.dispatch import ScreenContext, register
from .scan import TablePanel


def _fmt_time(ts: float | None) -> str:
    if not ts:
        return ""
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _result_rows(rows: list[dict], *, show_state: bool = False) -> list[str]:
    lines = []
    for r in rows:
        cat = r.get("category", "")
        score = r.get("relevance_score", 0)
        host = r.get("host", "")[:36]
        title = (r.get("title") or "")[:40]
        lines.append(f"  {score:5.1f}  {cat:14}  {host:36}  {title}")
    return lines


def _latest_session_results(ctx: ScreenContext, predicate=None) -> list[dict]:
    session = ctx.db.list_sessions(limit=1)
    if not session:
        return []
    rows = ctx.db.results_for_session(session[0].id)
    if predicate:
        rows = [r for r in rows if predicate(r, ctx, session[0].id)]
    return rows


@register("results.all")
def results_all(ctx: ScreenContext):
    rows = ctx.db.all_results(200)
    panel = TablePanel(f"All results ({len(rows)})")
    lines = []
    for r in rows[:120]:
        lines.append(f"  {r['relevance_score']:5.1f}  {r['category']:14}  {r['provider']:9}  "
                     f"{r['host'][:30]:30}  {(r['title'] or '')[:28]}")
    panel.set_rows(lines)
    return panel


@register("results.reachable")
def results_reachable(ctx: ScreenContext):
    session = ctx.db.list_sessions(limit=1)
    if not session:
        panel = TablePanel("Reachable links")
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    latest = ctx.db.latest_verification_map(session[0].id)
    results = ctx.db.results_for_session(session[0].id)
    rows = [r for r in results if latest.get(r["id"], {}).get("state") == "reachable"]
    panel = TablePanel(f"Reachable links in {session[0].id} ({len(rows)})")
    panel.set_rows(_result_rows(rows))
    return panel


@register("results.unavailable")
def results_unavailable(ctx: ScreenContext):
    session = ctx.db.list_sessions(limit=1)
    if not session:
        panel = TablePanel("Unavailable links")
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    latest = ctx.db.latest_verification_map(session[0].id)
    failed_states = {"not_reachable", "connection_timeout", "connection_refused", "http_error", "temporarily_unavailable"}
    rows = [r for r in ctx.db.results_for_session(session[0].id)
            if latest.get(r["id"], {}).get("state") in failed_states]
    panel = TablePanel(f"Unavailable links in {session[0].id} ({len(rows)})")
    lines = []
    for r in rows:
        state = latest.get(r["id"], {}).get("state", "?")
        lines.append(f"  {state:24}  {r['host'][:40]:40}  {(r['title'] or '')[:30]}")
    panel.set_rows(lines)
    return panel


@register("results.duplicates")
def results_duplicates(ctx: ScreenContext):
    session = ctx.db.list_sessions(limit=1)
    panel = TablePanel("Duplicate results by host")
    if not session:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    groups = ctx.db.duplicate_candidates(session[0].id)
    lines = []
    for g in groups[:60]:
        lines.append(f"  {g['n']} entries on {g['host']}")
        for url in g["urls"].split("|")[:5]:
            lines.append(f"      {url[:90]}")
    if not lines:
        lines = ["[dim]no duplicate hosts in the newest session[/dim]"]
    panel.set_rows(lines)
    return panel


@register("results.unverified")
def results_unverified(ctx: ScreenContext):
    rows = [r for r in ctx.db.all_results(300) if r["last_checked_at"] is None]
    panel = TablePanel(f"Unverified links ({len(rows)})")
    lines = []
    for r in rows[:100]:
        lines.append(f"  {r['provider']:9}  {r['host'][:44]:44}  {(r['title'] or '')[:30]}")
    panel.set_rows(lines)
    return panel


@register("results.relevance")
def results_relevance(ctx: ScreenContext):
    session = ctx.db.list_sessions(limit=1)
    panel = TablePanel("Relevance categories")
    if not session:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session[0].id)
    buckets: dict[str, list[dict]] = {}
    for r in results:
        buckets.setdefault(r["category"], []).append(r)
    lines = []
    for category, items in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        lines.append(f"[bold]{category}[/bold]  ({len(items)})")
        for r in sorted(items, key=lambda x: -x["relevance_score"])[:5]:
            lines.append(f"  {r['relevance_score']:5.1f}  {r['host'][:40]:40}  {(r['title'] or '')[:34]}")
        lines.append("")
    panel.set_rows(lines)
    return panel


@register("results.sources")
def results_sources(ctx: ScreenContext):
    session = ctx.db.list_sessions(limit=1)
    panel = TablePanel("Source breakdown")
    if not session:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session[0].id)
    counts: dict[str, int] = {}
    for r in results:
        counts[r["provider"]] = counts.get(r["provider"], 0) + 1
    lines = [f"  {name:14} {n:4} results" for name, n in sorted(counts.items(), key=lambda kv: -kv[1])]
    panel.set_rows(lines or ["[dim]no results[/dim]"])
    return panel


class ResultDetail(Vertical):
    def __init__(self, ctx: ScreenContext, result: dict, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self.result = result

    def compose(self) -> ComposeResult:
        r = self.result
        yield Static("[bold]Result detail[/bold]", classes="form-title")
        yield Static(f"[bold]{r.get('title') or '(no title)'}[/bold]")
        yield Static(r.get("url", ""))
        yield Static("")
        yield Static(f"provider:        {r.get('provider', '')}")
        yield Static(f"discovery query: {r.get('discovery_query', '')}")
        yield Static(f"category:        {r.get('category', '')}")
        yield Static(f"relevance:       {r.get('relevance_score', 0):.1f}")
        yield Static(f"first seen:      {_fmt_time(r.get('first_seen_at'))}")
        yield Static(f"last checked:    {_fmt_time(r.get('last_checked_at'))}")
        if r.get("description"):
            yield Static("")
            yield Static("[dim]description[/dim]")
            yield Static(r["description"][:600])
        relevance = r.get("relevance") or {}
        if relevance.get("explanation"):
            yield Static("")
            yield Static("[dim]why this ranked here[/dim]")
            for line in relevance["explanation"]:
                yield Static(f"  · {line}")
        history = self.ctx.db.verification_for_result(r["id"])
        if history:
            yield Static("")
            yield Static("[dim]verification history[/dim]")
            for obs in history[:10]:
                yield Static(f"  {_fmt_time(obs['checked_at'])}  {obs['state']:24} "
                             f"{obs.get('status_code') or ''}  {obs.get('error_detail') or ''}"[:120])
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


@register("results.detail")
def results_detail(ctx: ScreenContext):
    rows = ctx.db.all_results(1)
    if not rows:
        panel = TablePanel("Result detail")
        panel.set_rows(["[dim]no results yet[/dim]"])
        return panel
    return ResultDetail(ctx, rows[0])


def _sessions_panel(ctx: ScreenContext, status: str, title: str):
    rows = ctx.db.list_sessions(status=status, limit=50)
    panel = TablePanel(f"{title} ({len(rows)})")
    lines = []
    for row in rows:
        lines.append(f"  {row.id:28}  {row.status:10}  {_fmt_time(row.started_at)}  {row.topic[:40]}")
        counts = ctx.db.result_counts(row.id)
        lines.append(f"      {counts['total']} results, {counts['onions']} onion")
    if not lines:
        lines = [f"[dim]no {status} sessions[/dim]"]
    panel.set_rows(lines)
    return panel


@register("sessions.active")
def sessions_active(ctx):
    return _sessions_panel(ctx, "running", "Active sessions")


@register("sessions.completed")
def sessions_completed(ctx):
    return _sessions_panel(ctx, "completed", "Completed sessions")


@register("sessions.failed")
def sessions_failed(ctx):
    return _sessions_panel(ctx, "failed", "Failed sessions")


@register("sessions.cancelled")
def sessions_cancelled(ctx):
    return _sessions_panel(ctx, "cancelled", "Cancelled sessions")


@register("sessions.resume")
def sessions_resume(ctx):
    from .research import SessionResumePanel
    return SessionResumePanel(ctx)


@register("sessions.delete")
def sessions_delete(ctx):
    return SessionDeletePanel(ctx)


class SessionDeletePanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._pending: str | None = None

    def compose(self) -> ComposeResult:
        yield Static("[bold]Delete a session[/bold]", classes="form-title")
        yield Static("Deleting removes the session, its results and its verification history. "
                     "This cannot be undone. The confirmation step is deliberate.", classes="form-intro")
        rows = self.ctx.db.list_sessions(limit=25)
        for row in rows:
            yield Button(f"delete  {row.id}  ·  {row.topic[:40]}", id=f"del-{row.id}")
        yield Button("Back", id="cancel")
        yield Static("", id="delete-status")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if bid and bid.startswith("del-"):
            session_id = bid.split("-", 1)[1]
            if self._pending != session_id:
                self._pending = session_id
                self.query_one("#delete-status", Static).update(
                    f"[#d29922]press delete again to confirm removing {session_id}[/#d29922]"
                )
                return
            ok = self.ctx.db.delete_session(session_id)
            self._pending = None
            self.query_one("#delete-status", Static).update(
                f"[#3fb950]deleted {session_id}[/#3fb950]" if ok else "[#f85149]session not found[/#f85149]"
            )
