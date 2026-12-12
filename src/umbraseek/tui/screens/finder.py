"""Best Finder screens.

Best Finder is not a second search engine. It is analysis over what has already
been collected, plus explicit discovery runs that reuse the same research
pipeline.
"""

from __future__ import annotations

import time

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Input, Label, Static

from ...app.workflow import ResearchRunner, WorkflowOptions, score_relevance
from ..screens.common import AppMessage, FormField, LogPanel, ResultSummary
from ..screens.dispatch import ScreenContext, register
from .scan import TablePanel


def _latest_session(ctx):
    rows = ctx.db.list_sessions(limit=1)
    return rows[0] if rows else None


@register("finder.matches")
def finder_matches(ctx):
    session = _latest_session(ctx)
    panel = TablePanel("Best topic matches")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = sorted(ctx.db.results_for_session(session.id), key=lambda r: -r["relevance_score"])
    lines = [f"topic: {session.topic}", ""]
    for r in results[:30]:
        lines.append(f"  {r['relevance_score']:5.1f}  {r['provider']:9}  {r['host'][:36]:36}  {(r['title'] or '')[:34]}")
        for why in (r.get("relevance") or {}).get("explanation", [])[:2]:
            lines.append(f"         [dim]{why}[/dim]")
    if not results:
        lines.append("[dim]no results in the newest session[/dim]")
    panel.set_rows(lines)
    return panel


def _discovery_run(ctx, title: str, intro: str, *, widen: bool = False):
    panel = DiscoveryPanel(ctx, title=title, intro=intro, widen=widen)
    return panel


class DiscoveryPanel(Vertical):
    def __init__(self, ctx: ScreenContext, *, title: str, intro: str, widen: bool = False, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro
        self._widen = widen
        self._running = False
        self._job = None

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        yield Label("Topic", classes="field-label")
        yield Input(placeholder="cybersecurity research", id="topic")
        with Horizontal(classes="actions"):
            yield Button("Discover", variant="primary", id="submit")
            yield Button("Back", id="cancel")
        yield Static("", id="disc-status")
        yield LogPanel(id="disc-log")
        yield ResultSummary(id="disc-summary")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        if self._running and self._job:
            self._job.cancel()
            return
        topic = self.query_one("#topic", Input).value.strip()
        if not topic:
            self.query_one("#disc-status", Static).update("[#f85149]a topic is required[/#f85149]")
            return
        names = [p["name"] for p in self.ctx.db.providers() if p["enabled"]]
        if self._widen:
            names = [p["name"] for p in self.ctx.db.providers()]
        if not names:
            self.query_one("#disc-status", Static).update("[#f85149]no providers available[/#f85149]")
            return
        job = self.ctx.jobs.create("finder", topic)
        self._job = job
        self._running = True
        self.query_one("#submit", Button).label = "Cancel"
        self.query_one("#disc-log", LogPanel).attach(job)
        options = WorkflowOptions(
            topic=topic, providers=names, per_provider_limit=20,
            verify=True, generate_variations=True, limit_verifications=80,
        )
        runner = ResearchRunner(self.ctx.settings, self.ctx.db, tor_status=self.ctx.tor_status)
        track = getattr(self.ctx.app, "track_job", None)
        if track:
            track(job.id)

        async def run():
            try:
                await self.ctx.jobs.run(job, lambda j: runner.run(j, options))
            finally:
                self._running = False
                self.query_one("#submit", Button).label = "Discover"
                self.query_one("#disc-summary", ResultSummary).show(job.summary(), job.result)

        self.run_worker(run(), exclusive=False)


@register("finder.broad")
def finder_broad(ctx):
    return _discovery_run(ctx, "Broad source discovery",
                          "Runs the topic against every registered provider, including disabled ones, "
                          "to see whether the enabled set is missing sources.", widen=True)


@register("finder.cross")
def finder_cross(ctx):
    session = _latest_session(ctx)
    panel = TablePanel("Cross-engine discovery")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session.id)
    per_provider: dict[str, list[dict]] = {}
    for r in results:
        per_provider.setdefault(r["provider"], []).append(r)
    hosts: dict[str, set[str]] = {}
    for r in results:
        hosts.setdefault(r["host"], set()).add(r["provider"])
    lines = [f"topic: {session.topic}", ""]
    for provider, items in sorted(per_provider.items()):
        lines.append(f"[bold]{provider}[/bold]: {len(items)} results")
    overlap = [h for h, provs in hosts.items() if len(provs) > 1]
    lines.append("")
    lines.append(f"hosts found by more than one engine: {len(overlap)}")
    for host in overlap[:20]:
        lines.append(f"  {host[:60]}  ({', '.join(sorted(hosts[host]))})")
    panel.set_rows(lines)
    return panel


@register("finder.new")
def finder_new(ctx):
    return _discovery_run(ctx, "Discover new relevant links",
                          "Searches new variations and keeps only links that are not already stored. "
                          "Existing results are never modified.")


@register("finder.verify")
def finder_verify(ctx):
    from .scan import RecheckPanel
    return RecheckPanel(ctx, title="Verify discovered resources",
                        intro="Runs availability checks over the newest session's results.")


@register("finder.rank")
def finder_rank(ctx):
    session = _latest_session(ctx)
    panel = TablePanel("Rank and categorize")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session.id)
    updated = 0
    for r in results:
        score = score_relevance(session.topic, r["title"], r["description"], r["url"], r["provider"])
        ctx.db.update_result(r["id"], relevance_score=score.total, relevance_json=score.as_dict())
        updated += 1
    lines = [f"recomputed relevance for {updated} results in session {session.id}", ""]
    for r in ctx.db.results_for_session(session.id)[:25]:
        lines.append(f"  {r['relevance_score']:5.1f}  {r['category']:14}  {r['host'][:40]}")
    panel.set_rows(lines)
    return panel


@register("finder.evidence")
def finder_evidence(ctx):
    session = _latest_session(ctx)
    panel = TablePanel("Discovery evidence")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    results = ctx.db.results_for_session(session.id)
    lines = []
    for r in results[:20]:
        lines.append(f"[bold]{r['host']}[/bold]  score {r['relevance_score']:.1f}  [{r['category']}]")
        lines.append(f"  query: {r['discovery_query']}")
        for why in (r.get("relevance") or {}).get("explanation", []):
            lines.append(f"  · {why}")
        lines.append("")
    panel.set_rows(lines or ["[dim]no results[/dim]"])
    return panel


@register("finder.report")
def finder_report(ctx):
    from .export import export_markdown_screen
    return export_markdown_screen(ctx)


# --- Deep discovery --------------------------------------------------------

@register("deep.links")
def deep_links(ctx):
    return CrawlPanel(ctx, title="Discover from verified links",
                      intro="Crawl out from pages that passed verification. Bounded by depth, "
                            "page count and response size. Same-origin by default.")


@register("deep.continue")
def deep_continue(ctx):
    return CrawlPanel(ctx, title="Continue existing discovery",
                      intro="Re-run the bounded crawl for the newest session. Already visited pages are skipped.")


@register("deep.related")
def deep_related(ctx):
    return CrawlPanel(ctx, title="Explore related pages",
                      intro="Queue pages linked from a stored result, one level deep.")


@register("deep.review")
def deep_review(ctx):
    session = _latest_session(ctx)
    panel = TablePanel("Newly discovered links")
    if session is None:
        panel.set_rows(["[dim]no sessions yet[/dim]"])
        return panel
    rows = ctx.db.crawl_nodes(session.id)
    lines = []
    for node in rows[:60]:
        lines.append(f"  {node['state']:12} d{node['depth']}  {node['url'][:64]}")
    if not lines:
        lines = ["[dim]no discovery nodes for the newest session; run Discover from Verified Links[/dim]"]
    panel.set_rows(lines)
    return panel


@register("deep.compare")
def deep_compare(ctx):
    panel = TablePanel("Compare discovery sessions")
    sessions = ctx.db.list_sessions(limit=10)
    lines = []
    for s in sessions:
        nodes = ctx.db.crawl_nodes(s.id)
        if nodes:
            lines.append(f"  {s.id:28} {len(nodes)} nodes  {s.topic[:40]}")
    panel.set_rows(lines or ["[dim]no discovery sessions yet[/dim]"])
    return panel


@register("deep.report")
def deep_report(ctx):
    from .export import export_json_screen
    return export_json_screen(ctx)


class CrawlPanel(Vertical):
    def __init__(self, ctx: ScreenContext, *, title: str, intro: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro
        self._job = None
        self._running = False

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        sessions = self.ctx.db.list_sessions(limit=1)
        if not sessions:
            yield Static("[dim]Run a Search & Scan first: discovery needs verified seeds.[/dim]")
            yield Button("Back", id="cancel")
            return
        session = sessions[0]
        yield Static(f"seed session: {session.id}  ·  {session.topic}")
        yield Static(f"seed count:   {len([r for r in self.ctx.db.results_for_session(session.id)])} stored results")
        yield Button("Start bounded crawl", variant="primary", id="submit")
        yield Button("Back", id="cancel")
        yield Static("", id="crawl-status")
        yield LogPanel(id="crawl-log")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        if self._running and self._job:
            self._job.cancel()
            return
        sessions = self.ctx.db.list_sessions(limit=1)
        if not sessions:
            return
        seed_session = sessions[0]
        job = self.ctx.jobs.create("crawl", seed_session.topic)
        self._job = job
        self._running = True
        self.query_one("#crawl-log", LogPanel).attach(job)
        from ...crawler.bounded import BoundedCrawler
        crawler = BoundedCrawler(self.ctx.settings, self.ctx.db, self.ctx.tor_status)

        async def run():
            try:
                await self.ctx.jobs.run(job, lambda j: crawler.crawl(j, seed_session))
            finally:
                self._running = False
                self.query_one("#crawl-status", Static).update(
                    f"[bold]{job.status.value}[/bold] · {job.counters.get('pages_crawled', 0)} pages"
                )

        self.run_worker(run(), exclusive=False)
