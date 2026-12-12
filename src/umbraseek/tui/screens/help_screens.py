"""Help screens. Content is real: it describes what the software actually does."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Button, Static

from ...config.settings import APP_VERSION, REPO_URL, SITE_URL
from ..screens.common import AppMessage
from ..screens.dispatch import ScreenContext, register


class DocPanel(Vertical):
    def __init__(self, title: str, body: str, id: str | None = None):
        super().__init__(id=id)
        self._title = title
        self._body = body

    def compose(self) -> ComposeResult:
        yield Static(f"[bold]{self._title}[/bold]", classes="form-title")
        with VerticalScroll():
            yield Static(self._body, classes="doc-body")
        yield Button("Back", id="cancel")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cancel":
            self.post_message(AppMessage("back"))


QUICKSTART = """\
1. Run `umbraseek`. The main picker opens.
2. Choose Search & Scan, then Full Topic Search & Scan.
3. Enter a topic such as "cybersecurity research".
4. Leave the variations field blank the first time. Topic Intelligence will
   generate a set and you can review it under Topic Intelligence > Generate
   Topic Variations.
5. Choose providers. ahmia and tor66 are enabled by default; onionland can be
   enabled in Provider Manager.
6. Start the run. The execution panel shows stage progress, provider results
   and verification outcomes as they happen.
7. When it finishes, open Results & Analysis, then Export & Reports.

Everything runs locally. The database is a single SQLite file. Nothing is sent
anywhere except the requests you asked for, to the providers you chose.
"""

KEYS = """\
Navigation
  up / down, k / j    move the highlight
  enter               open the highlighted entry
  1 to 9              open that numbered entry
  home / end, g / G   first / last entry
  pageup / pagedown   move ten entries

Menus
  /                   filter the current menu; esc clears
  ?                   contextual help for the current menu

Leaving
  esc, backspace      one level back
  q                   one level back, or leave at the top level
  ctrl+c              cancel a running job (never an abrupt kill)

Execution panels
  Tab                 move between form fields and buttons
  enter on Start      begin the run; it becomes Cancel while running
"""

CONCEPTS = """\
Topic
  A single research subject. It anchors every generated query and every
  relevance score, so a result is always traceable to the topic it serves.

Variation
  One query derived from the topic. Each variation records its category
  (synonym, narrower, broader, technical, question, language) and the rule
  that produced it. Nothing is invented silently.

Provider
  One independent search source with its own adapter. Providers do not share
  internals. A provider failure is recorded against that provider only.

Verification
  A single ordinary HTTP request per URL, classified as reachable, timeout,
  refused, HTTP error, redirect or not reachable. A failed check means "not
  reachable now", never "gone forever".

Relevance
  A lexical score with every component shown: title coverage, description
  coverage, topic coverage, provider weight and duplicate penalty. It is not a
  trust score.
"""

PROVIDERS = """\
ahmia
  An onion index with a real full-text search. Requires Tor. Served from its
  onion address because the clearnet site does not answer automated queries.
  Each session uses the form token Ahmia issues.

tor66
  A curated onion directory. Matching is against titles and tags rather than
  page text, so a hit is weaker evidence than an index hit. Requires Tor.

onionland
  An onion search engine. Responses include paid placements; Umbraseek filters
  ads and resolves the redirect wrapper to the real target without following
  it. Requires Tor.

Providers that appear in older tools but are not shipped here were either
offline when tested or forbid automated access. The Provider Manager shows
health as measured, never assumed.
"""

COMMANDS = """\
Interactive (the default)
  umbraseek                      open the main picker
  umbraseek tui --theme mono     open with a specific theme

Non-interactive
  umbraseek search --topic "cybersecurity research"
  umbraseek search --topic "..." --providers ahmia,tor66 --limit 10
  umbraseek scan --session SESSION_ID
  umbraseek run --topic "cybersecurity research"
  umbraseek finder --topic "cybersecurity research"
  umbraseek providers
  umbraseek providers --test ahmia
  umbraseek export --session SESSION_ID --format json
  umbraseek doctor
  umbraseek version
  umbraseek update --check

In a non-interactive environment (no TTY), running `umbraseek` with no
arguments prints help and exits non-zero rather than starting a TUI that
cannot render.
"""

SECURITY = """\
What Umbraseek does
  - Sends ordinary requests to public indexes and to the URLs you ask it to
    check.
  - Stores what it finds in a local SQLite database.
  - Reports relevance and reachability separately and honestly.

What Umbraseek does not do
  - Port scanning, service enumeration or vulnerability probing.
  - Authentication bypass, CAPTCHA solving or rate-limit evasion.
  - Credential harvesting, account access or exploitation of any kind.
  - Deanonymisation, or targeting of private individuals.
  - Executing page scripts or downloading files for execution.

Handling of untrusted content
  Pages are parsed as data. Scripts are never run. Response bodies are capped
  at a byte limit. Extracted text is never interpreted as instructions.

Your data
  The database stays on your machine. There is no telemetry. Exports go where
  you write them.
"""

ABOUT = f"""\
Umbraseek {APP_VERSION}
Topic-based search. Verified discovery. Organized intelligence.

Repository: {REPO_URL}
Website:    {SITE_URL}

Licensed under the MIT License. See LICENSE in the repository.

Umbraseek is independent software. It is not affiliated with Ahmia, Tor66,
OnionLand or the Tor Project. Provider names are used descriptively.
"""


@register("help.quickstart")
def help_quickstart(ctx):
    return DocPanel("Quick start", QUICKSTART)


@register("help.keys")
def help_keys(ctx):
    return DocPanel("Keyboard reference", KEYS)


@register("help.concepts")
def help_concepts(ctx):
    return DocPanel("Core concepts", CONCEPTS)


@register("help.providers")
def help_providers(ctx):
    return DocPanel("Provider guide", PROVIDERS)


@register("help.commands")
def help_commands(ctx):
    return DocPanel("Command line reference", COMMANDS)


@register("help.security")
def help_security(ctx):
    return DocPanel("Security and responsible use", SECURITY)


@register("help.about")
def help_about(ctx):
    return DocPanel("About Umbraseek", ABOUT)


@register("exit")
def exit_screen(ctx):
    return DocPanel("Exit", "Press esc to return, or quit the application with ctrl+q.")
