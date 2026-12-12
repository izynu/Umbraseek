"""Reusable TUI widgets.

The navigation model is consistent everywhere: a list the user moves through
with arrows or j/k, jumps in with a digit, filters with '/', and opens with
Enter. Every menu screen is the same widget with different data, which is what
keeps behaviour identical from the main picker down to a sub-sub-menu.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Input, Static


@dataclass
class MenuEntry:
    key: str
    label: str
    description: str = ""
    number: int | None = None
    status: str = ""
    status_text: str = ""
    disabled: bool = False
    section: str = ""


class MenuList(Widget, can_focus=True):
    """A keyboard-driven list of menu entries."""

    BINDINGS = [
        Binding("enter", "choose", "Open", show=False),
        Binding("up,k", "move(-1)", "Up", show=False),
        Binding("down,j", "move(1)", "Down", show=False),
        Binding("home,g", "first", "First", show=False),
        Binding("end,G", "last", "Last", show=False),
        Binding("pageup", "page(-1)", "Page up", show=False),
        Binding("pagedown", "page(1)", "Page down", show=False),
    ]

    class Selected(Message):
        def __init__(self, entry: MenuEntry):
            super().__init__()
            self.entry = entry

    class Highlighted(Message):
        def __init__(self, entry: MenuEntry | None):
            super().__init__()
            self.entry = entry

    index: reactive[int] = reactive(0)

    def __init__(self, entries: list[MenuEntry] | None = None, *, show_numbers: bool = True,
                 id: str | None = None):
        super().__init__(id=id)
        self._all_entries: list[MenuEntry] = entries or []
        self._entries: list[MenuEntry] = list(self._all_entries)
        self.show_numbers = show_numbers
        self._filter = ""
        self._render_lines: list[MenuEntry] = []

    @property
    def entries(self) -> list[MenuEntry]:
        return self._entries

    def set_entries(self, entries: list[MenuEntry]) -> None:
        self._all_entries = entries
        self._apply_filter()
        self.index = 0
        self.refresh()

    def filter_by(self, text: str) -> None:
        self._filter = text.strip().lower()
        self._apply_filter()
        self.index = min(self.index, max(0, len(self._entries) - 1))
        self.refresh()

    def _apply_filter(self) -> None:
        if not self._filter:
            self._entries = list(self._all_entries)
            return
        needle = self._filter
        self._entries = [
            e for e in self._all_entries
            if needle in e.label.lower() or needle in e.description.lower() or needle in e.key.lower()
        ]

    @property
    def current(self) -> MenuEntry | None:
        if not self._entries:
            return None
        return self._entries[min(self.index, len(self._entries) - 1)]

    def on_mount(self) -> None:
        self.refresh()

    def render(self) -> Text:
        text = Text()
        if not self._entries:
            text.append("  No matching entries", style="dim italic")
            self._render_lines = []
            return text
        width = self.size.width or 80
        label_width = max(24, min(48, width - 26))
        last_section = None
        for i, entry in enumerate(self._entries):
            if entry.section and entry.section != last_section:
                last_section = entry.section
                text.append(f"  {entry.section.upper()}\n", style="bold dim")
            selected = i == self.index
            marker = "❯ " if selected else "  "
            number = f"{entry.number:>2}. " if (self.show_numbers and entry.number is not None) else "    "
            style = "bold #ffffff on #1f6feb" if selected else ""
            if entry.disabled:
                style = "dim"
            text.append(f"{marker}", style="bold #5aa9e6" if selected else "")
            text.append(f"{number}", style="dim")
            label = entry.label
            if len(label) > label_width:
                label = label[: label_width - 1] + "…"
            text.append(f"{label:<{label_width}}", style=style)
            if entry.status:
                text.append(f" {entry.status} ", style=self._status_style(entry.status))
                if entry.status_text:
                    text.append(entry.status_text, style="dim")
            if selected and entry.description:
                text.append(f"\n      {entry.description}", style="dim italic")
            text.append("\n")
        self._render_lines = self._entries
        return text

    @staticmethod
    def _status_style(status: str) -> str:
        return {
            "success": "#3fb950", "warning": "#d29922", "error": "#f85149",
            "info": "#5aa9e6", "pending": "dim", "active": "#4ec9b0",
        }.get(status, "dim")

    def action_move(self, delta: int) -> None:
        if not self._entries:
            return
        self.index = (self.index + delta) % len(self._entries)
        self.refresh()
        self.post_message(self.Highlighted(self.current))

    def action_first(self) -> None:
        self.index = 0
        self.refresh()

    def action_last(self) -> None:
        self.index = max(0, len(self._entries) - 1)
        self.refresh()

    def action_page(self, direction: int) -> None:
        self.action_move(direction * 10)

    def action_choose(self) -> None:
        entry = self.current
        if entry is None or entry.disabled:
            return
        self.post_message(self.Selected(entry))

    def select_number(self, number: int) -> bool:
        for i, entry in enumerate(self._entries):
            if entry.number == number:
                self.index = i
                self.refresh()
                if not entry.disabled:
                    self.post_message(self.Selected(entry))
                return True
        return False

    def on_click(self, event) -> None:
        # Map the click's vertical position to a rendered line. Section headers
        # shift rows, so recompute from the rendered text rather than assuming
        # one row per entry.
        y = event.y
        line = 0
        entry_index = 0
        last_section = None
        for i, entry in enumerate(self._entries):
            if entry.section and entry.section != last_section:
                last_section = entry.section
                line += 1
            if line == y or (y == line + 1 and i == self.index):
                self.index = i
                self.refresh()
                self.post_message(self.Selected(entry))
                return
            line += 1
            if i == self.index and entry.description:
                line += 1
            entry_index += 1


class Breadcrumb(Static):
    """Path display: Umbraseek > Search & Scan > Topic Intelligence."""

    def __init__(self, *parts: str, id: str | None = None):
        self._parts = list(parts)
        super().__init__(id=id)

    def push(self, part: str) -> None:
        self._parts.append(part)
        self.refresh()

    def pop(self) -> None:
        if len(self._parts) > 1:
            self._parts.pop()
            self.refresh()

    def set_path(self, parts: list[str]) -> None:
        self._parts = list(parts)
        self.refresh()

    def render(self) -> Text:
        text = Text()
        for i, part in enumerate(self._parts):
            if i:
                text.append(" › ", style="dim")
            if i == len(self._parts) - 1:
                text.append(part, style="bold #5aa9e6")
            else:
                text.append(part, style="#8b949e")
        return text


class StatusBar(Static):
    """Bottom bar: context-sensitive key hints plus live job state."""

    def __init__(self, hint: str = "", id: str | None = None):
        self._hint = hint
        self._left = ""
        super().__init__(id=id)

    def set_hint(self, hint: str) -> None:
        self._hint = hint
        self.refresh()

    def set_left(self, text: str) -> None:
        self._left = text
        self.refresh()

    def render(self) -> Text:
        text = Text()
        if self._left:
            text.append(f" {self._left} ", style="bold #4ec9b0")
            text.append("│", style="dim")
        text.append(f" {self._hint} ", style="#8b949e")
        return text


class Header(Static):
    def __init__(self, title: str = "", subtitle: str = "", id: str | None = None):
        self._title = title
        self._subtitle = subtitle
        super().__init__(id=id)

    def set_title(self, title: str, subtitle: str = "") -> None:
        self._title = title
        self._subtitle = subtitle
        self.refresh()

    def render(self) -> Text:
        text = Text()
        text.append(" UMBRASEEK ", style="bold #0d1117 on #5aa9e6")
        if self._title:
            text.append(f"  {self._title}", style="bold #e6e6e6")
        if self._subtitle:
            text.append(f"   {self._subtitle}", style="dim")
        return text


class DetailPanel(Static):
    """Right-hand context panel describing the highlighted entry."""

    def __init__(self, id: str | None = None):
        super().__init__(id=id)
        self._entry: MenuEntry | None = None
        self._extra: list[tuple[str, str]] = []

    def show(self, entry: MenuEntry | None, extra: list[tuple[str, str]] | None = None) -> None:
        self._entry = entry
        self._extra = extra or []
        self.refresh()

    def render(self) -> Text:
        text = Text()
        if self._entry is None:
            text.append("Select an entry to see details.", style="dim italic")
            return text
        text.append(f"{self._entry.label}\n", style="bold #e6e6e6")
        text.append("─" * min(40, max(10, self.size.width - 2)) + "\n", style="dim")
        if self._entry.description:
            text.append(f"{self._entry.description}\n\n", style="#c9d1d9")
        for key, value in self._extra:
            text.append(f"{key}\n", style="dim")
            text.append(f"  {value}\n", style="#e6e6e6")
        return text


class FilterInput(Input):
    """Slash-activated inline filter."""

    def __init__(self, id: str | None = None):
        super().__init__(placeholder="filter…", id=id)
