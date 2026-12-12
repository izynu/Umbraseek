"""Search, Scan and Search & Scan screens.

Each builder returns a widget. Execution runs as a background asyncio task that
publishes job events, so navigation never blocks while a search is in flight.
"""

from __future__ import annotations

import asyncio
import time

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Input, Label, Select, Static

from ...app.workflow import ResearchRunner, WorkflowOptions
from ...jobs.manager import Job, JobManager
from ...verification.verifier import Verifier
from ..screens.common import AppMessage, FormField, FormScreen, LogPanel, ResultSummary
from ..screens.dispatch import ScreenContext, register


def _provider_choices(ctx: ScreenContext) -> list[tuple[str, str]]:
    rows = ctx.db.providers()
    if not rows:
        return [("all", "All available providers")]
    out = []
    for row in rows:
        suffix = " (requires Tor)" if row["name"] in ("ahmia", "tor66", "onionland") else ""
        out.append((row["name"], f"{row['name']}{suffix}"))
    out.append(("all", "All providers"))
    return out


class RunPanel(Vertical):
    """Form on top, live log below, summary at the end."""

    def __init__(self, ctx: ScreenContext, *, title: str, intro: str, fields: list[FormField],
                 runner_factory, submit_label: str = "Start", id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro
        self._fields = fields
        self._runner_factory = runner_factory
        self._submit_label = submit_label
        self._job: Job | None = None
        self._running = False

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
        yield Static("", id="run-status")
        yield LogPanel(id="logpanel")
        yield ResultSummary(id="summary")

    def values(self) -> dict[str, str]:
        out = {}
        for field in self._fields:
            try:
                widget = self.query_one(f"#{field.id}")
            except Exception:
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
        if event.button.id == "submit":
            if self._running:
                if self._job:
                    self._job.cancel()
                    self.query_one("#run-status", Static).update("[#d29922]cancellation requested[/#d29922]")
                return
            self._start()

    def _start(self) -> None:
        values = self.values()
        try:
            options = self._runner_factory(values)
        except ValueError as exc:
            self.query_one("#run-status", Static).update(f"[#f85149]{exc}[/#f85149]")
            return
        if isinstance(options, str):
            self.query_one("#run-status", Static).update(f"[#f85149]{options}[/#f85149]")
            return
        job = self.ctx.jobs.create(options.topic[:40].replace(" ", "-") or "search", options.topic)
        self._job = job
        self._running = True
        button = self.query_one("#submit", Button)
        button.label = "Cancel"
        self.query_one("#run-status", Static).update(
            f"[#5aa9e6]running session {job.id}[/#5aa9e6]"
        )
        panel = self.query_one("#logpanel", LogPanel)
        panel.attach(job)
        runner = ResearchRunner(self.ctx.settings, self.ctx.db, tor_status=self.ctx.tor_status)
        track = getattr(self.ctx.app, "track_job", None)
        if track:
            track(job.id)

        async def run() -> None:
            try:
                await self.ctx.jobs.run(job, lambda j: runner.run(j, options))
            finally:
                self._running = False
                button.label = self._submit_label
                summary = job.summary()
                self.query_one("#summary", ResultSummary).show(summary, job.result)
                self.query_one("#run-status", Static).update(
                    f"[bold]{job.status.value}[/bold] in {summary['elapsed']}s"
                )

        self.run_worker(run(), exclusive=False)


# ---------------------------------------------------------------------------
# Search & Scan (the flagship flows)
# ---------------------------------------------------------------------------

def _full_options(values: dict[str, str], ctx_screen: RunPanel) -> WorkflowOptions | str:
    topic = values.get("topic", "").strip()
    if not topic:
        return "a topic is required"
    try:
        limit = int(values.get("limit") or 20)
        concurrency = int(values.get("concurrency") or 4)
    except ValueError:
        return "limit and concurrency must be whole numbers"
    chosen = values.get("providers", "all")
    providers = [p["name"] for p in ctx_screen.ctx.db.providers() if p["enabled"]] if chosen == "all" else [chosen]
    if not providers:
        return "no enabled providers; enable one in Provider Manager"
    variations = [v.strip() for v in values.get("variations", "").splitlines() if v.strip()]
    return WorkflowOptions(
        topic=topic,
        variations=variations,
        providers=providers,
        per_provider_limit=max(1, min(limit, 100)),
        max_concurrency=max(1, min(concurrency, 12)),
        verify=True,
        generate_variations=not variations,
        limit_verifications=max(1, min(limit * max(1, len(providers)) * 2, 500)),
    )


def _provider_select_field(ctx: ScreenContext, default: str = "all") -> FormField:
    return FormField("providers", "Providers", kind="select", options=_provider_choices(ctx))


@register("ss_full")
def ss_full(ctx: ScreenContext):
    panel_ref: dict[str, RunPanel] = {}

    def factory(values):
        return _full_options(values, panel_ref["panel"])

    field_topic = FormField("topic", "Research topic", placeholder="cybersecurity research",
                            help_text="The topic drives every generated query and the relevance score.")
    field_variations = FormField("variations", "Variations (one per line, optional)",
                                 placeholder="leave blank to generate them",
                                 help_text="Leave blank to let Topic Intelligence generate the set.")
    field_providers = _provider_select_field(ctx)
    field_limit = FormField("limit", "Results per provider", value=str(ctx.settings.search.per_provider_result_limit))
    field_conc = FormField("concurrency", "Provider concurrency", value=str(ctx.settings.search.max_concurrency))
    panel = RunPanel(ctx, title="Full Topic Search & Scan",
                     intro="Topic, queries, federated search, deduplication, address validation, "
                           "availability checks, relevance scoring and storage in one run.",
                     fields=[field_topic, field_variations, field_providers, field_limit, field_conc],
                     runner_factory=factory, submit_label="Start Search & Scan")
    panel_ref["panel"] = panel
    return panel


@register("ss_quick")
def ss_quick(ctx: ScreenContext):
    panel_ref: dict[str, RunPanel] = {}

    def factory(values):
        topic = values.get("topic", "").strip()
        if not topic:
            return "a topic is required"
        providers = [p["name"] for p in ctx.db.providers() if p["enabled"]]
        honest = [p for p in providers if p in ("ahmia", "tor66")]
        if not honest:
            return "quick mode needs ahmia or tor66 enabled"
        return WorkflowOptions(topic=topic, providers=honest, per_provider_limit=8,
                               verify=True, generate_variations=True,
                               limit_verifications=24)

    panel = RunPanel(ctx, title="Quick Search & Scan",
                     intro="A short run: generated variations, ahmia and tor66, eight results each, "
                           "immediate availability checks.",
                     fields=[FormField("topic", "Research topic", placeholder="cybersecurity research")],
                     runner_factory=factory, submit_label="Run Quick Scan")
    panel_ref["panel"] = panel
    return panel


@register("ss_multi")
def ss_multi(ctx: ScreenContext):
    panel_ref: dict[str, RunPanel] = {}

    def factory(values):
        return _full_options(values, panel_ref["panel"])

    fields = [
        FormField("topic", "Research topic", placeholder="threat intelligence"),
        FormField("variations", "Queries (one per line, optional)"),
        FormField("providers", "Providers", kind="select", options=[p for p in _provider_choices(ctx) if p[0] != "all"]),
        FormField("limit", "Results per provider", value="20"),
        FormField("concurrency", "Concurrency", value="4"),
    ]
    panel = RunPanel(ctx, title="Multi-Engine Search & Scan",
                     intro="Choose a single provider here, or use Full Topic Search & Scan for the whole set.",
                     fields=fields, runner_factory=factory, submit_label="Start")
    panel_ref["panel"] = panel
    return panel


@register("ss_custom")
def ss_custom(ctx: ScreenContext):
    return ss_multi(ctx)


@register("ss_categorize")
def ss_categorize(ctx: ScreenContext):
    return ss_full(ctx)


@register("search.topic")
def search_topic(ctx: ScreenContext):
    return ss_full(ctx)


@register("search.multi")
def search_multi(ctx: ScreenContext):
    return ss_multi(ctx)


@register("ss_resume")
def ss_resume(ctx: ScreenContext):
    return SessionResumePanel(ctx)


class SessionResumePanel(Vertical):
    """Pick an interrupted session and continue it."""

    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Resume a session[/bold]", classes="form-title")
        rows = [s for s in self.ctx.db.list_sessions() if s.status in ("running", "failed", "cancelled")]
        if not rows:
            yield Static("There are no interrupted sessions to resume.\n\n"
                         "Completed sessions can be reopened from Research Sessions, "
                         "but they are not resumed: rerunning them would duplicate work.", classes="form-intro")
            yield Button("Back", id="cancel")
            return
        yield Static("Choose a session to continue. Results already stored are kept; "
                     "the run continues from the unfinished stages.", classes="form-intro")
        for row in rows:
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.started_at))
            yield Button(f"{row.id}  ·  {row.topic[:40]}  ·  {row.status}  ·  {when}",
                         id=f"resume-{row.id}", classes="session-row")
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id and event.button.id.startswith("resume-"):
            session_id = event.button.id[len("resume-"):]
            row = self.ctx.db.get_session(session_id)
            if row is None:
                self.post_message(AppMessage("toast", text="session no longer exists"))
                return
            self.ctx.db.update_session(session_id, status="running")
            self.post_message(AppMessage("toast", text=f"session {session_id} marked for resume; "
                                          f"run a search with the same topic to continue collecting"))


# ---------------------------------------------------------------------------
# Search variants
# ---------------------------------------------------------------------------

class SearchVariantPanel(Vertical):
    """One form, one query-shaping rule, then the standard pipeline."""

    def __init__(self, ctx: ScreenContext, *, title: str, intro: str, provider_mode: str,
                 query_mode: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro
        self._provider_mode = provider_mode  # all | one
        self._query_mode = query_mode        # phrase | advanced | keywords | plain
        self._running = False
        self._job = None

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        yield Label("Topic or query", classes="field-label")
        yield Input(placeholder="cybersecurity research", id="topic")
        if self._query_mode == "advanced":
            yield Label("Required terms", classes="field-label")
            yield Input(placeholder="cybersecurity security", id="required")
            yield Label("Excluded terms", classes="field-label")
            yield Input(placeholder="shop, market", id="excluded")
        if self._query_mode == "keywords":
            yield Label("Keyword combinations (one per line)", classes="field-label")
            yield Input(placeholder="threat intelligence / incident response", id="combos")
        if self._provider_mode == "one":
            yield Label("Provider", classes="field-label")
            yield Select([(p["name"], p["name"]) for p in self.ctx.db.providers()],
                         allow_blank=False, id="provider")
        yield Label("Results per provider", classes="field-label")
        yield Input(value="20", id="limit")
        with Horizontal(classes="actions"):
            yield Button("Search", variant="primary", id="submit")
            yield Button("Back", id="cancel")
        yield Static("", id="variant-status")
        yield LogPanel(id="variant-log")
        yield ResultSummary(id="variant-summary")

    def _build_queries(self) -> list[str]:
        topic = self.query_one("#topic", Input).value.strip()
        if not topic:
            return []
        if self._query_mode == "phrase":
            return [f'"{topic}"']
        if self._query_mode == "advanced":
            required = self.query_one("#required", Input).value.strip()
            excluded = self.query_one("#excluded", Input).value.strip()
            q = topic
            if required:
                q += " " + " ".join(f"+{w}" for w in required.split())
            if excluded:
                q += " " + " ".join(f"-{w.strip()}" for w in excluded.split(",") if w.strip())
            return [q]
        if self._query_mode == "keywords":
            combos = self.query_one("#combos", Input).value.strip()
            if combos:
                return [c.strip() for c in combos.replace(";", "\n").splitlines() if c.strip()]
            return [topic]
        return [topic]

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        if self._running and self._job:
            self._job.cancel()
            return
        queries = self._build_queries()
        if not queries:
            self.query_one("#variant-status", Static).update("[#f85149]a query is required[/#f85149]")
            return
        topic = self.query_one("#topic", Input).value.strip()
        if self._provider_mode == "one":
            providers = [self.query_one("#provider", Select).value]
        else:
            providers = [p["name"] for p in self.ctx.db.providers() if p["enabled"]]
        if not providers:
            self.query_one("#variant-status", Static).update("[#f85149]no providers enabled[/#f85149]")
            return
        try:
            limit = int(self.query_one("#limit", Input).value or 20)
        except ValueError:
            limit = 20
        job = self.ctx.jobs.create("search", topic)
        self._job = job
        self._running = True
        self.query_one("#submit", Button).label = "Cancel"
        self.query_one("#variant-log", LogPanel).attach(job)
        options = WorkflowOptions(topic=topic, variations=queries, providers=providers,
                                  per_provider_limit=max(1, min(limit, 100)), verify=True)
        runner = ResearchRunner(self.ctx.settings, self.ctx.db, tor_status=self.ctx.tor_status)
        track = getattr(self.ctx.app, "track_job", None)
        if track:
            track(job.id)

        async def run():
            try:
                await self.ctx.jobs.run(job, lambda j: runner.run(j, options))
            finally:
                self._running = False
                self.query_one("#submit", Button).label = "Search"
                self.query_one("#variant-summary", ResultSummary).show(job.summary(), job.result)

        self.run_worker(run(), exclusive=False)


@register("search.phrase")
def search_phrase(ctx):
    return SearchVariantPanel(ctx, title="Exact phrase search",
                              intro="The topic is wrapped in quotes and sent as a phrase. "
                                    "Engines that ignore quotes will still return word matches; the "
                                    "relevance score shows whether the phrase actually appears.",
                              provider_mode="all", query_mode="phrase")


@register("search.advanced")
def search_advanced(ctx):
    return SearchVariantPanel(ctx, title="Advanced search",
                              intro="Required terms are prefixed with + and excluded terms with -. "
                                    "Provider support for this syntax varies; unsupported engines "
                                    "treat the query literally, which is visible in the results.",
                              provider_mode="all", query_mode="advanced")


@register("search.keywords")
def search_keywords(ctx):
    return SearchVariantPanel(ctx, title="Keyword combination search",
                              intro="One query per line. Each line runs as its own query, so you can "
                                    "compare which combination returns the better sources.",
                              provider_mode="all", query_mode="keywords")


@register("search.provider")
def search_provider(ctx):
    if not ctx.db.providers():
        panel = SearchVariantPanel(ctx, title="Search a specific provider",
                                   intro="No providers are registered.", provider_mode="one", query_mode="plain")
        return panel
    return SearchVariantPanel(ctx, title="Search a specific provider",
                              intro="Runs against one provider only, which is useful when diagnosing "
                                    "why a provider return is empty or noisy.",
                              provider_mode="one", query_mode="plain")


@register("search.profile")
def search_profile(ctx):
    return ProfileSearchPanel(ctx)


class ProfileSearchPanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Search a saved topic profile[/bold]", classes="form-title")
        profiles = self.ctx.db.list_profiles()
        if not profiles:
            yield Static("[dim]No saved profiles. Create one under Topic Intelligence → Generate Topic Variations → Save profile.[/dim]")
            yield Button("Back", id="cancel")
            return
        yield Static("Choose a profile to run its stored variation set.", classes="form-intro")
        for p in profiles:
            yield Button(f"{p['name']}  ·  {p['topic_text'][:40]}  ·  {len(p['variations'])} queries",
                         id=f"prof-{p['name']}")
        yield Button("Back", id="cancel")
        yield Static("", id="profile-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if not bid or not bid.startswith("prof-"):
            return
        name = bid.split("-", 1)[1]
        profile = next((p for p in self.ctx.db.list_profiles() if p["name"] == name), None)
        if profile is None:
            self.query_one("#profile-out", Static).update("[#f85149]profile missing[/#f85149]")
            return
        self.post_message(AppMessage("run_search", topic=profile["topic_text"],
                                     variations=profile["variations"]))


@register("search.history")
def search_history(ctx):
    from .scan import TablePanel
    rows = ctx.db.list_sessions(status="completed", limit=30)
    panel = TablePanel("Search history")
    lines = []
    for row in rows:
        counts = ctx.db.result_counts(row.id)
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(row.started_at))
        lines.append(f"  {when}  {row.id:26}  {counts['total']:3} results  {row.topic[:40]}")
    panel.set_rows(lines or ["[dim]no completed searches yet[/dim]"])
    return panel
