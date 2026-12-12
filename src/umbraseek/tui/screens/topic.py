"""Topic Intelligence screens."""

from __future__ import annotations

import time

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Checkbox, Input, Label, Static

from ...topic_intelligence.engine import TopicEngine
from ..screens.common import AppMessage, FormField
from ..screens.dispatch import ScreenContext, register
from ..widgets import MenuList, MenuEntry


def _engine() -> TopicEngine:
    return TopicEngine()


class VariationManager(Vertical):
    """Generate, review, edit and save a variation set.

    This is the screen that makes topic generation auditable: every row shows
    its category, the rule that produced it, and whether it is selected.
    """

    def __init__(self, ctx: ScreenContext, *, topic: str = "", id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self.engine = _engine()
        self._topic = topic
        self._ctx = None
        self._checkboxes: dict[str, Checkbox] = {}
        self._inputs: dict[str, Input] = {}

    def compose(self) -> ComposeResult:
        yield Static("[bold]Topic variations[/bold]", classes="form-title")
        yield Static("Enter a topic and generate a traceable set of queries. "
                     "Each row shows which rule produced it.", classes="form-intro")
        yield Label("Topic", classes="field-label")
        yield Input(value=self._topic, placeholder="cybersecurity research", id="topic")
        with Horizontal(classes="actions"):
            yield Button("Generate", variant="primary", id="generate")
        yield Static("", id="variation-summary")
        yield VerticalScroll(id="variation-list")
        with Horizontal(classes="actions"):
            yield Button("Select all", id="all")
            yield Button("Select none", id="none")
            yield Button("Save profile", id="save")
            yield Button("Search selected", id="search")
            yield Button("Back", id="cancel")

    def _regenerate(self) -> None:
        topic = self.query_one("#topic", Input).value.strip()
        if not topic:
            self.query_one("#variation-summary", Static).update("[#f85149]a topic is required[/#f85149]")
            return
        self._topic = topic
        self._ctx = self.engine.generate(topic, max_variations=40, include_questions=True)
        container = self.query_one("#variation-list", VerticalScroll)
        for child in list(container.children):
            child.remove()
        self._checkboxes.clear()
        self._inputs.clear()
        current_category = ""
        for i, var in enumerate(self._ctx.variations):
            if var.category != current_category:
                current_category = var.category
                container.mount(Static(f"[bold dim]{current_category.upper()}[/bold dim]", classes="variation-group"))
            row = Horizontal(classes="variation-row")
            container.mount(row)
            box = Checkbox(value=True, id=f"chk-{i}")
            field = Input(value=var.text, id=f"txt-{i}")
            self._checkboxes[var.text] = box
            self._inputs[var.text] = field
            row.mount(box)
            row.mount(field)
            row.mount(Static(f"[dim]{var.rationale}[/dim]", classes="variation-rationale"))
        self.query_one("#variation-summary", Static).update(
            f"[#4ec9b0]{len(self._ctx.variations)} variations[/#4ec9b0] in "
            f"{len({v.category for v in self._ctx.variations})} categories"
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "cancel":
            self.post_message(AppMessage("back"))
            return
        if bid == "generate":
            self._regenerate()
            return
        if bid in ("all", "none"):
            for box in self._checkboxes.values():
                box.value = bid == "all"
            return
        if bid == "save":
            self._save_profile()
            return
        if bid == "search":
            self._search_selected()

    def selected(self) -> list[str]:
        out = []
        for text, box in self._checkboxes.items():
            field = self._inputs.get(text)
            out.append((field.value if field else text, box.value))
        return [text for text, on in out if on]

    def _save_profile(self) -> None:
        if not self._ctx:
            return
        name = f"profile-{time.strftime('%Y%m%d-%H%M%S')}"
        topic_id = self.ctx.db.upsert_topic(self._topic)
        self.ctx.db.save_variations(topic_id, [v.as_dict() for v in self._ctx.variations])
        self.ctx.db.save_profile(name, self._topic, self.selected(), [], ["en"])
        self.post_message(AppMessage("toast", text=f"saved topic profile '{name}'"))

    def _search_selected(self) -> None:
        chosen = self.selected()
        if not chosen:
            self.post_message(AppMessage("toast", text="select at least one variation"))
            return
        self.post_message(AppMessage("run_search", topic=self._topic, variations=chosen))


@register("topic.generate")
def topic_generate(ctx: ScreenContext):
    return VariationManager(ctx)


class _TermList(Vertical):
    def __init__(self, ctx: ScreenContext, title: str, intro: str, method: str, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx
        self._title = title
        self._intro = intro
        self._method = method

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        yield Static(self._intro, classes="form-intro")
        yield Label("Topic", classes="field-label")
        yield Input(placeholder="cybersecurity research", id="topic")
        yield Button("Show", variant="primary", id="submit")
        yield Button("Use in a search", id="search")
        yield Button("Back", id="cancel")
        yield Static("", id="terms-out")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        topic = self.query_one("#topic", Input).value.strip()
        if event.button.id == "search":
            if topic:
                self.post_message(AppMessage("run_search", topic=topic, variations=[topic]))
            return
        if not topic:
            return
        engine = _engine()
        if self._method == "related":
            pairs = engine.related_keywords(topic)
        elif self._method == "synonyms":
            pairs = engine.synonyms(topic)
        elif self._method == "narrower":
            pairs = engine.narrower(topic)
        elif self._method == "broader":
            pairs = engine.broader(topic)
        elif self._method == "technical":
            ctx = engine.generate(topic, include_questions=False)
            pairs = [(v.text, v.rationale) for v in ctx.variations if v.category == "technical"]
        elif self._method == "questions":
            ctx = engine.generate(topic, include_questions=True)
            pairs = [(v.text, v.rationale) for v in ctx.variations if v.category == "question"]
        else:
            pairs = []
        lines = [f"  {term:50} [dim]{why}[/dim]" for term, why in pairs]
        if not lines:
            lines = ["[dim]No terms found for this topic in the local lexicon. "
                     "Add custom variations instead of guessing.[/dim]"]
        self.query_one("#terms-out", Static).update("\n".join(lines))


@register("topic.related")
def topic_related(ctx):
    return _TermList(ctx, "Related keywords", "Terms that co-occur with the topic in the local lexicon.", "related")


@register("topic.synonyms")
def topic_synonyms(ctx):
    return _TermList(ctx, "Synonyms", "Alternative phrasings, each traceable to a rule.", "synonyms")


@register("topic.broader")
def topic_broader(ctx):
    return _TermList(ctx, "Broader topics", "Parent concepts, useful when a topic is too narrow.", "broader")


@register("topic.narrower")
def topic_narrower(ctx):
    return _TermList(ctx, "Narrower topics", "Subtopic concepts from the local lexicon.", "narrower")


@register("topic.technical")
def topic_technical(ctx):
    return _TermList(ctx, "Technical terminology", "Documentation and specification framing.", "technical")


@register("topic.questions")
def topic_questions(ctx):
    return _TermList(ctx, "Question-based searches", "Question forms that surface Q&A content.", "questions")


@register("topic.excluded")
def topic_excluded(ctx):
    return KeywordListManager(ctx)


class KeywordListManager(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        yield Static("[bold]Excluded keywords[/bold]", classes="form-title")
        yield Static("Excluded terms are removed from every generated query.", classes="form-intro")
        yield Label("One term per line", classes="field-label")
        from textual.widgets import TextArea
        yield TextArea(id="terms", classes="address-input")
        yield Button("Save", variant="primary", id="submit")
        yield Button("Back", id="cancel")
        yield Static("", id="out")

    def on_mount(self) -> None:
        import json
        from pathlib import Path
        path = self.ctx.settings.home / "config" / "excluded.json"
        if path.exists():
            try:
                terms = json.loads(path.read_text())
                self.query_one("#terms").text = "\n".join(terms)
            except Exception:
                pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))
            return
        if event.button.id != "submit":
            return
        import json
        text = self.query_one("#terms").text
        terms = [ln.strip() for ln in text.splitlines() if ln.strip()]
        path = self.ctx.settings.home / "config" / "excluded.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(terms))
        self.query_one("#out", Static).update(f"[#3fb950]saved {len(terms)} excluded terms[/#3fb950]")


@register("topic.languages")
def topic_languages(ctx):
    return LanguagePanel(ctx)


class LanguagePanel(Vertical):
    def __init__(self, ctx: ScreenContext, id: str | None = None):
        super().__init__(id=id)
        self.ctx = ctx

    def compose(self) -> ComposeResult:
        from ...topic_intelligence.lexicon import LANGUAGE_QUALIFIERS
        yield Static("[bold]Language variations[/bold]", classes="form-title")
        yield Static("Adding a language qualifier widens recall for topics that are discussed "
                     "in more than one language. Terms are not translated.", classes="form-intro")
        yield Label("Languages", classes="field-label")
        for code, qualifiers in sorted(LANGUAGE_QUALIFIERS.items()):
            if code == "en":
                continue
            yield Checkbox(f"{code}  ({', '.join(qualifiers)})", value=False, id=f"lang-{code}")
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


@register("topic.save")
def topic_save(ctx):
    return VariationManager(ctx)


@register("topic.profiles")
def topic_profiles(ctx):
    panel = _TermList(ctx, "Saved topic profiles", "Stored topic profiles.", "none")

    class _Profiles(Vertical):
        def compose(self) -> ComposeResult:
            yield Static("[bold]Saved topic profiles[/bold]", classes="form-title")
            profiles = ctx.db.list_profiles()
            if not profiles:
                yield Static("[dim]No profiles saved yet. Topic Intelligence → Generate Topic Variations → Save profile.[/dim]")
                yield Button("Back", id="cancel")
                return
            for p in profiles:
                when = time.strftime("%Y-%m-%d %H:%M", time.localtime(p["updated_at"]))
                yield Static(f"[bold]{p['name']}[/bold]  [dim]{when}[/dim]")
                yield Static(f"  topic: {p['topic_text']}", classes="form-intro")
                for v in p["variations"][:8]:
                    yield Static(f"    · {v}")
                yield Static("")
            yield Button("Back", id="cancel")

        def on_button_pressed(self, event: Button.Pressed) -> None:
            if event.button.id == "cancel":
                self.post_message(AppMessage("back"))

    return _Profiles()
