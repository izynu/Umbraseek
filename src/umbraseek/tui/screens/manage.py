"""Provider manager screens."""

from __future__ import annotations

import asyncio
import time

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Button, Static

from ...core.http import build_client
from ...providers.registry import build, provider_metadata
from ..screens.common import AppMessage
from ..screens.dispatch import ScreenContext, register


def _state_line(row: dict) -> str:
    health = row["health"]
    color = {"operational": "#3fb950", "degraded": "#d29922", "unavailable": "#f85149",
             "not_tested": "#8b949e", "disabled": "#8b949e"}.get(health, "#8b949e")
    enabled = "enabled" if row["enabled"] else "disabled"
    last = ""
    if row.get("last_checked_at"):
        last = time.strftime("%m-%d %H:%M", time.localtime(row["last_checked_at"]))
    reason = f"  [dim]{row['failure_reason']}[/dim]" if row.get("failure_reason") else ""
    return (f"  {row['name']:12} [{color}]{health:12}[/{color}] {enabled:9} {last:12}"
            f"{reason}")


@register("providers.view")
def providers_view(ctx):
    return ProviderListPanel(ctx, "Registered providers", "")


class ProviderListPanel(Vertical):
    def __init__(self, ctx: ScreenContext, title: str, intro: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        if self._intro:
            yield Static(self._intro, classes="form-intro")
        rows = self.ctx.db.providers()
        meta = {m["name"]: m for m in provider_metadata()}
        for row in rows:
            m = meta.get(row["name"], {})
            yield Static(_state_line(row))
            detail = f"      [dim]{m.get('category', '')} · requires Tor: {m.get('requires_tor')} · {m.get('integration', '')}[/dim]"
            yield Static(detail)
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


@register("providers.enable")
def providers_enable(ctx):
    return TogglePanel(ctx, enable=True)


@register("providers.disable")
def providers_disable(ctx):
    return TogglePanel(ctx, enable=False)


class TogglePanel(Vertical):
    def __init__(self, ctx: ScreenContext, *, enable: bool, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self.enable = enable

    def compose(self) -> ComposeResult:
        verb = "Enable" if self.enable else "Disable"
        yield Static(f"[bold]{verb} a provider[/bold]", classes="form-title")
        for row in self.ctx.db.providers():
            yield Button(f"{verb.lower()}  {row['name']}", id=f"tog-{row['name']}")
        yield Button("Back", id="cancel")
        yield Static("", id="toggle-status")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if bid and bid.startswith("tog-"):
            name = bid.split("-", 1)[1]
            self.ctx.db.set_provider_state(name, enabled=self.enable,
                                           health=None)
            if self.enable:
                self.ctx.db.conn.execute("UPDATE providers SET health='not_tested' WHERE name=?", (name,))
                self.ctx.db.conn.commit()
            else:
                self.ctx.db.conn.execute("UPDATE providers SET health='disabled' WHERE name=?", (name,))
                self.ctx.db.conn.commit()
            state = "enabled" if self.enable else "disabled"
            self.query_one("#toggle-status", Static).update(f"[#3fb950]{name} {state}[/#3fb950]")


@register("providers.health")
def providers_health(ctx):
    return HealthCheckPanel(ctx)


class HealthCheckPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Provider health[/bold]", classes="form-title")
        yield Static("Each check performs one real request against the provider. "
                     "Nothing is marked healthy unless it answered.", classes="form-intro")
        yield Button("Run health checks", variant="primary", id="submit")
        yield Button("Back", id="cancel")
        yield Static("", id="health-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        out = self.query_one("#health-out", Static)
        out.update("checking…")

        async def run():
            lines = []
            client = build_client(self.ctx.settings, self.ctx.tor_status)
            try:
                for name in [p["name"] for p in self.ctx.db.providers()]:
                    provider = build(name, client=client, min_interval=0.5, timeout=30)
                    if provider.meta.requires_tor and not self.ctx.tor_usable:
                        lines.append(f"  {name:12} [dim]skipped: requires Tor[/dim]")
                        self.ctx.db.set_provider_state(name, health="unavailable",
                                                       failure_reason="Tor connection unavailable")
                        continue
                    health = await provider.probe()
                    color = {"operational": "#3fb950", "degraded": "#d29922",
                             "unavailable": "#f85149"}.get(health.value, "#8b949e")
                    lines.append(f"  {name:12} [{color}]{health.value}[/{color}]  {provider.last_error}")
                    self.ctx.db.set_provider_state(
                        name, health=health.value, failure_reason=provider.last_error,
                        success=health.value == "operational",
                    )
                    out.update("\n".join(lines))
            finally:
                await client.aclose()
            out.update("\n".join(lines) if lines else "no providers registered")

        self.run_worker(run(), exclusive=True)


@register("providers.configure")
def providers_configure(ctx):
    panel = ProviderListPanel(ctx, "Provider configuration",
                              "Providers are configured through Settings → Network "
                              "(timeouts, retries, pacing). Per-provider options are stored in the database.")
    return panel


@register("providers.failures")
def providers_failures(ctx):
    rows = [p for p in ctx.db.providers() if p.get("failure_reason")]
    from .scan import TablePanel
    panel = TablePanel("Provider failures")
    lines = [f"  {p['name']:12} {p['failure_reason'][:100]}" for p in rows]
    panel.set_rows(lines or ["[dim]no recorded failures[/dim]"])
    return panel


@register("providers.docs")
def providers_docs(ctx):
    from .scan import TablePanel
    panel = TablePanel("Provider documentation")
    lines = []
    for m in provider_metadata():
        lines.append(f"[bold]{m['name']}[/bold]  ({m['category']})")
        if m.get("docs_url"):
            lines.append(f"  docs:   {m['docs_url']}")
        if m.get("source_url"):
            lines.append(f"  source: {m['source_url']}")
        if m.get("notes"):
            lines.append(f"  note:   {m['notes']}")
        if m.get("attribution"):
            lines.append(f"  terms:  {m['attribution']}")
        lines.append("")
    panel.set_rows(lines)
    return panel


@register("providers.test")
def providers_test(ctx):
    return ProviderTestPanel(ctx)


class ProviderTestPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Test a provider integration[/bold]", classes="form-title")
        yield Static("Runs one query and shows the parsed hits. Use this after a provider "
                     "error to see whether the source layout changed.", classes="form-intro")
        from textual.widgets import Input
        yield Input(placeholder="test query", id="query", value="cybersecurity")
        for row in self.ctx.db.providers():
            yield Button(f"test  {row['name']}", id=f"test-{row['name']}")
        yield Button("Back", id="cancel")
        yield Static("", id="test-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if not bid or not bid.startswith("test-"):
            return
        name = bid.split("-", 1)[1]
        query = self.query_one("#query").value or "cybersecurity"
        out = self.query_one("#test-out", Static)
        out.update(f"querying {name}…")

        async def run():
            client = build_client(self.ctx.settings, self.ctx.tor_status)
            try:
                provider = build(name, client=client, min_interval=0.5, timeout=40)
                if provider.meta.requires_tor and not self.ctx.tor_usable:
                    out.update(f"[#d29922]{name} requires Tor, which is not available[/#d29922]")
                    return
                hits = await provider.run_search(query, limit=5)
                lines = [f"[#3fb950]{len(hits)} hits from {name}[/#3fb950]", ""]
                for h in hits:
                    lines.append(f"  {h.title[:60]}")
                    lines.append(f"    {h.url[:100]}")
                out.update("\n".join(lines))
            except Exception as exc:
                out.update(f"[#f85149]{exc.__class__.__name__}: {exc}[/#f85149]")
            finally:
                await client.aclose()

        self.run_worker(run(), exclusive=True)
