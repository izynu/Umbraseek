"""Settings and diagnostics screens."""

from __future__ import annotations

import shutil
import time

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import Button, Label, Select, Static

from ...config.settings import APP_VERSION, REPO_URL, SITE_URL, platform_info
from ...tor.manager import TorManager
from ..screens.common import AppMessage
from ..screens.dispatch import ScreenContext, register
from .scan import TablePanel


@register("settings.general")
def settings_general(ctx):
    return SettingsOverviewPanel(ctx, "General settings", [
        ("home directory", str(ctx.settings.home)),
        ("configuration", str(ctx.settings.config_path)),
        ("database", str(ctx.settings.db_path)),
        ("exports", str(ctx.settings.exports_dir)),
        ("default variation limit", str(ctx.settings.search.default_variation_limit)),
        ("results per provider", str(ctx.settings.search.per_provider_result_limit)),
        ("follow redirects during checks", str(ctx.settings.verify.follow_redirects)),
    ])


class SettingsOverviewPanel(Vertical):
    def __init__(self, ctx: ScreenContext, title: str, rows: list[tuple[str, str]], id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._rows = rows

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        for key, value in self._rows:
            yield Static(f"  {key:36} [bold]{value}[/bold]")
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


@register("settings.tor")
def settings_tor(ctx):
    return TorPanel(ctx)


class TorPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Tor connection[/bold]", classes="form-title")
        yield Static("Mode `auto` uses an existing SOCKS proxy and only starts a bundled "
                     "Tor binary if none is listening.", classes="form-intro")
        yield Static(f"  state:        {self.ctx.tor_status.describe() if self.ctx.tor_status else 'not checked'}")
        yield Static(f"  mode:         {self.ctx.settings.tor.mode}")
        yield Static(f"  socks:        {self.ctx.settings.tor.socks_host}:{self.ctx.settings.tor.socks_port}")
        yield Static(f"  binary:       {self.ctx.settings.tor.tor_binary or '(auto-detected)'}")
        yield Button("Test connection", variant="primary", id="test")
        yield Button("Back", id="cancel")
        yield Static("", id="tor-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "test":
            return
        out = self.query_one("#tor-out", Static)
        out.update("probing…")

        async def run():
            manager = TorManager(self.ctx.settings)
            status = await manager.ensure()
            self.ctx.tor_status = status
            color = "#3fb950" if status.usable else "#f85149"
            out.update(f"[{color}]{status.describe()}[/{color}]")
            if status.usable:
                from ...core.http import build_client
                client = build_client(self.ctx.settings, status)
                try:
                    resp = await client.get(
                        "http://duckduckgogg42xjoc72x3sjasowoarfbgcmvfimaftt6twagswzczad.onion/",
                        timeout=30,
                    )
                    out.update(f"[#3fb950]{status.describe()}[/#3fb950]\n"
                               f"onion reachability: HTTP {resp.status_code}")
                except Exception as exc:
                    out.update(f"[#3fb950]{status.describe()}[/#3fb950]\n"
                               f"[#d29922]SOCKS works but the test onion did not answer: "
                               f"{exc.__class__.__name__}[/#d29922]")
                finally:
                    await client.aclose()
            if manager._process is not None:
                manager.stop()

        self.run_worker(run(), exclusive=True)


@register("settings.network")
def settings_network(ctx):
    return SettingsOverviewPanel(ctx, "Network configuration", [
        ("provider timeout", f"{ctx.settings.search.provider_timeout}s"),
        ("provider retries", str(ctx.settings.search.provider_retries)),
        ("max concurrency", str(ctx.settings.search.max_concurrency)),
        ("min interval per provider", f"{ctx.settings.search.per_provider_min_interval}s"),
        ("verify timeout", f"{ctx.settings.verify.timeout}s"),
        ("max redirects", str(ctx.settings.verify.max_redirects)),
        ("user agent", ctx.settings.verify.user_agent),
    ])


@register("settings.database")
def settings_database(ctx):
    return DatabasePanel(ctx)


class DatabasePanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Database[/bold]", classes="form-title")
        yield Static(f"  path:  {self.ctx.settings.db_path}")
        try:
            size = self.ctx.settings.db_path.stat().st_size
            yield Static(f"  size:  {size / 1024:.1f} KiB")
        except OSError:
            yield Static("  size:  unknown")
        counts = self.ctx.db.counts()
        for table, n in counts.items():
            yield Static(f"  {table:14} {n}")
        yield Button("Integrity check", variant="primary", id="check")
        yield Button("Backup now", id="backup")
        yield Button("Back", id="cancel")
        yield Static("", id="db-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        out = self.query_one("#db-out", Static)
        if event.button.id == "check":
            ok, detail = self.ctx.db.integrity_check()
            color = "#3fb950" if ok else "#f85149"
            out.update(f"[{color}]integrity_check: {detail}[/{color}]")
        elif event.button.id == "backup":
            stamp = time.strftime("%Y%m%d-%H%M%S")
            path = self.ctx.settings.home / "backups" / f"research-{stamp}.db"
            self.ctx.db.backup(path)
            out.update(f"[#3fb950]backup written to {path}[/#3fb950]")


@register("settings.limits")
def settings_limits(ctx):
    return SettingsOverviewPanel(ctx, "Search limits", [
        ("default variations", str(ctx.settings.search.default_variation_limit)),
        ("results per provider", str(ctx.settings.search.per_provider_result_limit)),
        ("max concurrency", str(ctx.settings.search.max_concurrency)),
        ("enabled providers", ", ".join(ctx.settings.enabled_providers) or "(none)"),
    ])


@register("settings.crawl")
def settings_crawl(ctx):
    return SettingsOverviewPanel(ctx, "Crawling limits", [
        ("max depth", str(ctx.settings.crawl.max_depth)),
        ("max pages", str(ctx.settings.crawl.max_pages)),
        ("max links per page", str(ctx.settings.crawl.max_links_per_page)),
        ("same origin only", str(ctx.settings.crawl.same_origin_only)),
        ("max response bytes", str(ctx.settings.crawl.max_response_bytes)),
        ("respect robots.txt", str(ctx.settings.crawl.respect_robots)),
    ])


@register("settings.theme")
def settings_theme(ctx):
    return ThemePanel(ctx)


class ThemePanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Terminal theme[/bold]", classes="form-title")
        yield Static("NO_COLOR in the environment forces monochrome, as defined at no-color.org.", classes="form-intro")
        yield Label("Theme", classes="field-label")
        yield Select(
            [("umbraseek-dark", "umbraseek-dark"), ("umbraseek-light", "umbraseek-light"),
             ("umbraseek-mono", "umbraseek-mono")],
            id="theme", allow_blank=False,
        )
        yield Label("High contrast ASCII glyphs", classes="field-label")
        yield Select([("off", "off"), ("on", "on")], id="ascii", allow_blank=False)
        yield Button("Apply", variant="primary", id="apply")
        yield Button("Back", id="cancel")
        yield Static("", id="theme-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "apply":
            return
        value = self.query_one("#theme", Select).value
        theme = str(value)
        self.ctx.settings.ui.theme = theme
        self.ctx.settings.save()
        app = self.ctx.app
        if hasattr(app, "register_theme"):
            from ..themes import resolve_theme
            selected = resolve_theme(theme)
            app.register_theme(selected)
            app.theme = selected.name
        self.query_one("#theme-out", Static).update(f"[#3fb950]theme set to {theme}[/#3fb950]")


@register("settings.logging")
def settings_logging(ctx):
    return SettingsOverviewPanel(ctx, "Logging", [
        ("log level", ctx.settings.privacy.log_level),
        ("log directory", str(ctx.settings.log_dir)),
        ("redact hosts in logs", str(ctx.settings.privacy.redact_hosts_in_logs)),
    ])


@register("settings.privacy")
def settings_privacy(ctx):
    return SettingsOverviewPanel(ctx, "Privacy", [
        ("store page text", str(ctx.settings.privacy.store_page_text)),
        ("store raw HTML", str(ctx.settings.privacy.store_raw_html)),
        ("retention days (0 = keep)", str(ctx.settings.privacy.retention_days)),
        ("telemetry", "none"),
        ("data location", str(ctx.settings.home)),
    ])


@register("settings.install")
def settings_install(ctx):
    info = platform_info()
    rows = [
        ("umbraseek version", APP_VERSION),
        ("python", f"{info['implementation']} {info['python']}"),
        ("platform", f"{info['distro']} ({info['machine']})"),
        ("repository", REPO_URL),
        ("website", SITE_URL),
        ("store root", str(ctx.settings.home)),
    ]
    manifest = ctx.settings.home / "install-manifest.json"
    rows.append(("installation manifest", str(manifest) if manifest.exists() else "not present"))
    return SettingsOverviewPanel(ctx, "Installation information", rows)


@register("settings.health")
def settings_health(ctx):
    return HealthPanel(ctx)


class HealthPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Health checks[/bold]", classes="form-title")
        yield Button("Run checks", variant="primary", id="run")
        yield Button("Back", id="cancel")
        yield Static("", id="health")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "run":
            return
        lines = []
        ok, detail = self.ctx.db.integrity_check()
        lines.append(self._mark(ok, f"database integrity: {detail}"))
        db_parent = self.ctx.settings.db_path.parent
        lines.append(self._mark(db_parent.exists(), f"database directory: {db_parent}"))
        exp = self.ctx.settings.exports_dir
        try:
            exp.mkdir(parents=True, exist_ok=True)
            probe = exp / ".write-test"
            probe.write_text("ok")
            probe.unlink()
            lines.append(self._mark(True, f"exports writable: {exp}"))
        except OSError as exc:
            lines.append(self._mark(False, f"exports not writable: {exc}"))
        free = shutil.disk_usage(str(self.ctx.settings.home)).free / (1024 ** 3)
        lines.append(self._mark(free > 0.1, f"disk free: {free:.1f} GiB"))
        tor = self.ctx.tor_status
        lines.append(self._mark(bool(getattr(tor, "usable", False)),
                                f"tor: {tor.describe() if tor else 'not checked'}"))
        providers = self.ctx.db.providers()
        healthy = sum(1 for p in providers if p["health"] == "operational")
        lines.append(self._mark(healthy > 0, f"providers operational: {healthy} of {len(providers)}"))
        self.query_one("#health", Static).update("\n".join(lines))

    @staticmethod
    def _mark(ok: bool, text: str) -> str:
        return f"  [#3fb950]ok[/#3fb950]    {text}" if ok else f"  [#f85149]fail[/#f85149]  {text}"


@register("settings.version")
def settings_version(ctx):
    return SettingsOverviewPanel(ctx, "Version and updates", [
        ("installed version", APP_VERSION),
        ("repository", REPO_URL),
        ("update command", "./update.sh --check"),
        ("rollback command", "./update.sh --rollback"),
    ])
