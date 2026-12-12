"""Main Textual application.

The app is deliberately thin. It renders a menu node, tracks a path stack, and
delegates every leaf to a screen builder. Business logic lives in
`umbraseek.app.workflow`; screens are views over it.

Navigation contract, consistent at every depth:
  arrows / j k      move
  enter             open the highlighted entry
  digit keys        open that numbered entry
  /                 filter the current menu
  ?                 contextual help for the current menu
  esc / backspace   go back one level, or confirm exit at the root
  q                 back one level, or leave the application
  ctrl+c            cancel a running job, never kill the process silently
"""

from __future__ import annotations

from typing import Callable

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Footer, Static

from ..config.settings import APP_VERSION, Settings, TAGLINE
from ..database.db import Database
from ..jobs.manager import JobManager
from .menu_tree import MAIN_MENU, Node, index_tree
from .screens.dispatch import ScreenContext, build_screen
from .themes import LOGO, glyphs, resolve_theme
from .widgets import Breadcrumb, DetailPanel, FilterInput, Header, MenuEntry, MenuList, StatusBar

KEY_HINTS = "↑↓ move  enter open  / filter  ? help  esc back  q exit"
KEY_HINTS_FILTER = "type to filter  enter apply  esc clear"


class UmbraseekApp(App):
    CSS = """
    Screen {
        background: $background;
    }
    #topbar {
        height: 1;
        background: $boost;
        padding: 0 1;
    }
    #crumb {
        height: 1;
        padding: 0 1;
        background: $surface;
    }
    #body {
        height: 1fr;
    }
    #left {
        width: 2fr;
        height: 1fr;
        border: round $primary 30%;
    }
    #right {
        width: 1fr;
        height: 1fr;
        border: round $primary 20%;
        padding: 0 1;
    }
    #menu {
        height: auto;
        padding: 0 1;
    }
    #filter {
        dock: bottom;
        height: 1;
        display: none;
        border: none;
        padding: 0 1;
    }
    #filter.visible {
        display: block;
    }
    #status {
        height: 1;
        background: $boost;
        padding: 0 1;
    }
    #stagebar {
        height: 1;
        background: $surface;
        padding: 0 1;
        color: $text-muted;
    }
    .form-title {
        padding: 1 1 0 1;
        height: auto;
    }
    .form-intro {
        padding: 0 1 1 1;
        height: auto;
        color: $text-muted;
    }
    .field-label {
        padding: 0 1;
        height: 1;
        color: $text-muted;
    }
    .field-help {
        padding: 0 1;
        height: auto;
        color: $text-muted;
        text-style: italic;
    }
    .actions {
        height: auto;
        padding: 1 1;
    }
    .actions Button {
        margin: 0 1 0 0;
        min-width: 12;
    }
    .doc-body {
        padding: 0 1 1 1;
        height: auto;
    }
    .address-input {
        height: 8;
        margin: 0 1 1 1;
        border: tall $primary 40%;
    }
    .variation-row {
        height: auto;
        padding: 0 0 0 1;
    }
    .variation-row Checkbox {
        width: 4;
        min-width: 4;
    }
    .variation-row Input {
        width: 1fr;
    }
    .variation-rationale {
        width: 1fr;
        padding: 0 0 0 1;
        height: auto;
    }
    .variation-group {
        height: 1;
        padding: 1 0 0 1;
    }
    .session-row {
        width: 100%;
        margin: 0 0 1 0;
    }
    #run-status, #disc-status, #crawl-status, #variant-status, #export-status,
    #toggle-status, #delete-status, #profile-out, #theme-out, #tor-out, #db-out,
    #health-out, #health, #validate-out, #terms-out, #out, #test-out {
        height: auto;
        padding: 0 1;
    }
    #logpanel, #recheck-log, #crawl-log, #variant-log, #disc-log {
        height: auto;
        max-height: 22;
        padding: 0 1;
    }
    #log-scroll {
        height: 10;
        border: round $primary 20%;
    }
    #summary, #disc-summary, #variant-summary {
        height: auto;
        padding: 1 1;
    }
    """

    BINDINGS = [
        Binding("escape", "back", "Back", show=False),
        Binding("backspace", "back", "Back", show=False),
        Binding("q", "quit_context", "Quit", show=False),
        Binding("question_mark", "help", "Help", show=False),
        Binding("slash", "filter", "Filter", show=False),
        Binding("ctrl+c", "cancel_job", "Cancel", show=False, priority=True),
        Binding("f1", "help", "Help", show=False),
    ]

    def __init__(self, settings: Settings, db: Database, jobs: JobManager, *,
                 tor_status=None, start_node: Node | None = None):
        super().__init__()
        self.settings = settings
        self.db = db
        self.jobs = jobs
        self.tor_status = tor_status
        self.index = index_tree()
        self.root = Node(key="root", label="Umbraseek", help="", children=MAIN_MENU)
        self.path: list[Node] = [start_node or self.root]
        self._filter_mode = False
        self._active_job_id: str | None = None
        self._extra_exit = False

    # ---- composition ---------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Header(id="topbar")
        yield Breadcrumb(id="crumb")
        with Horizontal(id="body"):
            with VerticalScroll(id="left"):
                yield MenuList(id="menu")
            yield DetailPanel(id="right")
        yield Static("", id="stagebar")
        yield FilterInput(id="filter")
        yield StatusBar(KEY_HINTS, id="status")

    def on_mount(self) -> None:
        theme = resolve_theme(self.settings.ui.theme)
        self.register_theme(theme)
        self.theme = theme.name
        self.sub_title = TAGLINE
        self._render_node(self.path[-1], initial=True)
        self.set_interval(0.5, self._tick_stagebar)

    # ---- rendering -----------------------------------------------------
    def _render_node(self, node: Node, initial: bool = False) -> None:
        self.path = self.path[: self.path.index(node) + 1] if node in self.path else self.path + [node]
        crumb = self.query_one("#crumb", Breadcrumb)
        # The synthetic root is named Umbraseek itself, so it is not repeated.
        crumb.set_path(["Umbraseek"] + [n.label for n in self.path if n is not self.root])
        header = self.query_one("#topbar", Header)
        header.set_title(node.label, node.help)
        status = self.query_one("#status", StatusBar)
        status.set_hint(KEY_HINTS)
        self._update_status_left()

        if node.is_menu:
            entries = [
                MenuEntry(
                    key=child.key, label=child.label, description=child.help,
                    number=i + 1, section="" if i else "",
                )
                for i, child in enumerate(node.children)
            ]
            if node is not self.root:
                entries.append(MenuEntry(key="__back__", label="Back",
                                         description="Return to the previous menu",
                                         number=len(entries) + 1))
            menu = self.query_one("#menu", MenuList)
            menu.set_entries(entries)
            menu.display = True
            self.query_one("#right", DetailPanel).show(entries[0])
            menu.focus()
        else:
            self._open_leaf(node)

    def _open_leaf(self, node: Node) -> None:
        menu = self.query_one("#menu", MenuList)
        menu.display = False
        ctx = ScreenContext(
            app=self, node=node, settings=self.settings, db=self.db,
            jobs=self.jobs, tor_status=self.tor_status,
        )
        builder: Callable | None = build_screen(node.screen)
        if builder is None:
            self.query_one("#right", DetailPanel).show(
                MenuEntry(key=node.key, label=node.label, description=node.help)
            )
            self.notify(f"no view registered for '{node.screen}'", severity="error")
            return
        container = self.query_one("#left", VerticalScroll)
        for child in list(container.children):
            if child.id != "menu":
                child.remove()
        view = builder(ctx)
        container.mount(view)
        self.call_after_refresh(self._focus_first_input, view)

    def _focus_first_input(self, view) -> None:
        focusable = view.query("Input, Button, OptionList")
        if focusable:
            try:
                focusable.first().focus()
            except Exception:
                pass

    # ---- event handlers ------------------------------------------------
    def on_menu_list_selected(self, message: MenuList.Selected) -> None:
        if self._filter_mode:
            self._leave_filter()
        entry = message.entry
        if entry.key == "__back__":
            self.action_back()
            return
        node = self.index.get(entry.key)
        if node is None:
            self.notify(f"unknown menu entry '{entry.key}'", severity="error")
            return
        self.path.append(node)
        self._render_node(node)

    def on_menu_list_highlighted(self, message: MenuList.Highlighted) -> None:
        self.query_one("#right", DetailPanel).show(message.entry)

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "filter":
            self.query_one("#menu", MenuList).filter_by(event.value)

    def on_key(self, event) -> None:
        """App-level number keys.

        MenuList binds its own navigation keys, but the digits are handled here
        so they work regardless of which widget has focus. Reaching this handler
        means no focused widget consumed the key first, which is exactly the
        case we want.
        """
        if self._filter_mode:
            if event.key == "escape":
                self._leave_filter()
                event.stop()
            return
        if len(event.key) == 1 and event.key.isdigit():
            menu = self.query_one("#menu", MenuList)
            if menu.display and menu.select_number(int(event.key)):
                event.stop()

    # ---- actions -------------------------------------------------------
    def action_back(self) -> None:
        if self._filter_mode:
            self._leave_filter()
            return
        if len(self.path) > 1:
            self.path.pop()
            self._render_node(self.path[-1])
            return
        self.action_quit_context()

    def action_quit_context(self) -> None:
        current = self.path[-1]
        if current.key == "exit":
            self.exit()
            return
        if len(self.path) > 1 or current.key != "main":
            if len(self.path) > 1:
                self.path.pop()
                self._render_node(self.path[-1])
                return
        self.exit()

    def action_filter(self) -> None:
        menu = self.query_one("#menu", MenuList)
        if not menu.display:
            return
        if self._filter_mode:
            self._leave_filter()
            return
        self._filter_mode = True
        field = self.query_one("#filter", FilterInput)
        field.add_class("visible")
        field.value = ""
        field.focus()
        self.query_one("#status", StatusBar).set_hint(KEY_HINTS_FILTER)

    def _leave_filter(self) -> None:
        self._filter_mode = False
        field = self.query_one("#filter", FilterInput)
        field.remove_class("visible")
        field.value = ""
        self.query_one("#menu", MenuList).filter_by("")
        self.query_one("#menu", MenuList).focus()
        self.query_one("#status", StatusBar).set_hint(KEY_HINTS)

    def action_help(self) -> None:
        node = self.path[-1]
        lines = [
            f"[bold]{node.label}[/bold]",
            node.help,
            "",
            "[bold]Keys[/bold]",
            "  up/down or j/k   move",
            "  enter            open",
            "  1-9              jump to a numbered entry",
            "  /                filter this menu",
            "  ?                this help",
            "  esc / backspace  back",
            "  q                back, or leave at the top level",
            "  ctrl+c           cancel a running job",
        ]
        self.notify("\n".join(lines), title="Help", timeout=12)

    async def action_cancel_job(self) -> None:
        if self._active_job_id:
            job = self.jobs.get(self._active_job_id)
            if job and job.status.value == "running":
                job.cancel()
                self.notify("cancellation requested; the job will stop at the next safe point",
                            severity="warning")
                return
        self.notify("no running job to cancel", severity="information")

    # ---- live status ---------------------------------------------------
    def _update_status_left(self) -> None:
        status = self.query_one("#status", StatusBar)
        parts = []
        if self.tor_status is not None:
            usable = getattr(self.tor_status, "usable", False)
            parts.append(("Tor connected" if usable else "Tor unavailable"))
        job = self.jobs.get(self._active_job_id) if self._active_job_id else None
        if job:
            parts.append(f"{job.kind} {job.status.value}")
        status.set_left("  ·  ".join(parts))

    def _tick_stagebar(self) -> None:
        bar = self.query_one("#stagebar", Static)
        job = self.jobs.get(self._active_job_id) if self._active_job_id else None
        if job is None:
            bar.update("")
            return
        if job.status.value == "running":
            stage = job.current_stage or "starting"
            bar.update(
                f"  {stage}: {job.counters['results_found']} found · "
                f"{job.counters['verified_reachable']} reachable · "
                f"{len(job.errors)} errors"
            )
        else:
            bar.update(f"  last job {job.id} {job.status.value}")
            self._update_status_left()

    def track_job(self, job_id: str) -> None:
        self._active_job_id = job_id
        self._update_status_left()
