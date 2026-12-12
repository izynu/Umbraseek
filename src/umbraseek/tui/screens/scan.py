"""Scan screens: validation and passive availability checks over stored results."""

from __future__ import annotations

import asyncio
import time

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Static

from ...core.http import build_client
from ...verification.onion import validate as validate_onion
from ...verification.verifier import Verifier, VerifyState
from ..screens.common import AppMessage, FormField, LogPanel
from ..screens.dispatch import ScreenContext, register, _BUILDERS
from ..widgets import MenuEntry, MenuList


class TablePanel(Vertical):
    """A simple scrollable table of preformatted rows.

    Rows may be supplied before the widget is mounted; they are applied on
    mount so callers do not have to reason about composition order.
    """

    def __init__(self, title: str, id: str | None = None):
        super().__init__(id=id)
        self._title = title
        self._rows: list[str] = []

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        with VerticalScroll():
            yield Static("", id="table-body")
        yield Button("Back", id="cancel")

    def on_mount(self) -> None:
        self._apply_rows()

    def set_rows(self, lines: list[str]) -> None:
        self._rows = list(lines)
        if self.is_mounted:
            self._apply_rows()

    def _apply_rows(self) -> None:
        body = self.query_one("#table-body", Static)
        body.update("\n".join(self._rows) if self._rows else "[dim]nothing to show[/dim]")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


def _latest_session(ctx: ScreenContext):
    rows = ctx.db.list_sessions(limit=1)
    return rows[0] if rows else None


def _session_picker(ctx: ScreenContext, title: str, intro: str, prefix: str):
    class _Picker(Vertical):
        def compose(self) -> ComposeResult:
            yield Static(f"[bold]{title}[/bold]", classes="form-title")
            yield Static(intro, classes="form-intro")
            rows = ctx.db.list_sessions(limit=25)
            if not rows:
                yield Static("[dim]no sessions yet; run a search first[/dim]")
            for row in rows:
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.started_at))
                yield Button(f"{row.id}  ·  {row.topic[:40]}  ·  {row.status}  ·  {when}",
                             id=f"{prefix}-{row.id}")
            yield Button("Back", id="cancel")

        def on_button_pressed(self, event: Button.Pressed) -> None:
            if event.button.id == "cancel":
                self.post_message(AppMessage("back"))
                return
            if event.button.id and event.button.id.startswith(f"{prefix}-"):
                session_id = event.button.id.split("-", 1)[1]
                self.post_message(AppMessage("toast", text=f"session {session_id}: use Scan > Check Link Availability"))

    return _Picker()


@register("scan.current")
def scan_current(ctx: ScreenContext):
    session = _latest_session(ctx)
    if session is None:
        panel = TablePanel("Scan current topic results")
        panel.set_rows(["[dim]No sessions yet. Run a search first.[/dim]"])
        return panel
    results = ctx.db.results_for_session(session.id)
    panel = TablePanel(f"Current session: {session.id}")
    lines = [f"topic: {session.topic}", f"results: {len(results)}", ""]
    for r in results[:40]:
        state = "onion" if r["is_onion"] else "clearnet"
        lines.append(f"  {r['relevance_score']:5.1f}  {state:8}  {r['host'][:38]:38}  {r['title'][:30]}")
    if not results:
        lines.append("[dim]this session has no results[/dim]")
    panel.set_rows(lines)
    return panel


@register("scan.selected")
def scan_selected(ctx: ScreenContext):
    return _session_picker(ctx, "Scan selected search results",
                           "Pick a session; its results appear in Results & Analysis where each row can be checked.",
                           "scan")


@register("scan.validate")
def scan_validate(ctx: ScreenContext):
    return AddressValidatorPanel(ctx)


class AddressValidatorPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._input = None

    def compose(self) -> ComposeResult:
        yield Static("[bold]Validate onion addresses[/bold]", classes="form-title")
        yield Static("Checks length, base32 alphabet, version byte and the SHA3-256 checksum. "
                     "No network request is made.", classes="form-intro")
        from textual.widgets import Input, TextArea
        self._input = TextArea(id="addresses", classes="address-input")
        yield self._input
        yield Button("Validate", variant="primary", id="submit")
        yield Button("Back", id="cancel")
        yield Static("", id="validate-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        text = self._input.text if self._input else ""
        from ...verification.onion import extract_candidates
        candidates = extract_candidates(text) or [ln.strip() for ln in text.splitlines() if ln.strip()]
        out = []
        for cand in candidates[:200]:
            check = validate_onion(cand)
            mark = "[#3fb950]valid[/#3fb950]" if check.is_valid else "[#f85149]invalid[/#f85149]"
            out.append(f"{mark}  {check.status.value:18}  {cand[:70]}  {check.detail}")
        self.query_one("#validate-out", Static).update("\n".join(out) if out else "no addresses found")


@register("scan.availability")
def scan_availability(ctx: ScreenContext):
    return RecheckPanel(ctx, title="Check link availability",
                        intro="One ordinary HTTP request per stored URL. Redirects are reported, not followed.")


@register("scan.recheck")
def scan_recheck(ctx: ScreenContext):
    return RecheckPanel(ctx, title="Recheck saved URLs",
                        intro="Re-run availability checks on the newest session's results and append new observations.")


class RecheckPanel(Vertical):
    def __init__(self, ctx: ScreenContext, *, title: str, intro: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        yield Button("Check newest session", variant="primary", id="submit")
        yield Button("Back", id="cancel")
        yield LogPanel(id="recheck-log")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        session = _latest_session(self.ctx)
        if session is None:
            self.query_one("#recheck-log", LogPanel).set_status("no sessions")
            return
        job = self.ctx.jobs.create("recheck", session.topic)
        panel = self.query_one("#recheck-log", LogPanel)
        panel.attach(job)

        async def run():
            client = build_client(self.ctx.settings, self.ctx.tor_status)
            verifier = Verifier(client, timeout=self.ctx.settings.verify.timeout,
                                tor_available=self.ctx.tor_usable)
            results = self.ctx.db.results_for_session(session.id)
            try:
                with job.stage("recheck", "Recheck stored URLs"):
                    for r in results:
                        job.check_cancelled()
                        v = await verifier.verify(r["url"])
                        self.ctx.db.add_verification(
                            r["id"], r["url"], v.state.value, status_code=v.status_code,
                            final_url=v.final_url, redirect_chain=v.redirect_chain,
                            elapsed_ms=v.elapsed_ms, error_class=v.error_class,
                            error_detail=v.error_detail,
                        )
                        self.ctx.db.update_result(r["id"], last_checked_at=time.time())
                        job.log(f"{v.label}: {r['host'][:40]}")
            finally:
                await client.aclose()

        self.run_worker(self.ctx.jobs.run(job, lambda j: run()), exclusive=False)


@register("scan.metadata")
def scan_metadata(ctx: ScreenContext):
    session = _latest_session(ctx)
    panel = TablePanel("Page metadata")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session.id)
    lines = ["title and description captured during the last availability check:", ""]
    for r in results[:60]:
        if r["title"] or r["description"]:
            lines.append(f"  {r['host'][:36]:36}  {r['title'][:40]}")
            if r["description"]:
                lines.append(f"    {r['description'][:90]}")
    if len(lines) == 2:
        lines.append("[dim]no metadata captured; run Check Link Availability first[/dim]")
    panel.set_rows(lines)
    return panel


@register("scan.compare")
def scan_compare(ctx: ScreenContext):
    session = _latest_session(ctx)
    panel = TablePanel("Verification comparison")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    lines = []
    rows = ctx.db.conn.execute(
        "SELECT v.url, v.state, v.checked_at FROM verification v JOIN results r ON r.id=v.result_id"
        " WHERE r.session_id=? ORDER BY v.url, v.checked_at DESC", (session.id,)
    ).fetchall()
    grouped: dict[str, list] = {}
    for row in rows:
        grouped.setdefault(row["url"], []).append(row)
    changed = 0
    for url, obs in grouped.items():
        if len(obs) < 2:
            continue
        newest, previous = obs[0], obs[1]
        if newest["state"] != previous["state"]:
            changed += 1
            lines.append(f"  {url[:50]}")
            lines.append(f"    was {previous['state']} → now {newest['state']}")
    if not lines:
        lines.append("[dim]no changed observations yet; recheck a session to create a second pass[/dim]")
    else:
        lines.insert(0, f"{changed} URLs changed state between checks\n")
    panel.set_rows(lines)
    return panel


@register("scan.history")
def scan_history(ctx: ScreenContext):
    rows = ctx.db.conn.execute(
        "SELECT url, state, status_code, checked_at FROM verification ORDER BY checked_at DESC LIMIT 100"
    ).fetchall()
    panel = TablePanel("Verification history")
    lines = []
    for row in rows:
        when = time.strftime("%m-%d %H:%M:%S", time.localtime(row["checked_at"]))
        lines.append(f"  {when}  {row['state']:22} {row['url'][:60]}")
    if not lines:
        lines.append("[dim]no verification observations yet[/dim]")
    panel.set_rows(lines)
    return panel
