# Umbraseek

**Topic-based search. Verified discovery. Organized intelligence.**

Umbraseek is a local-first research tool for topic-driven discovery across onion
indexes. You give it a topic. It turns that topic into traceable search
variations, queries several independent providers, deduplicates what comes
back, validates every onion address, checks whether each link answers, scores
relevance with an explanation, and stores the whole run in a local database you
can inspect and export.

It ships with two interfaces over the same backend: a hierarchical terminal
application and a local web dashboard. Neither one holds search logic of its
own.

```
umbraseek
```

That command opens the interactive picker. There is no separate "start" step.

---

## What it is not

Umbraseek does not scan ports, enumerate services, probe for
vulnerabilities, bypass authentication, solve CAPTCHAs, harvest credentials,
or attempt to deanonymise anyone. Its "scan" means one plain HTTP request to a
URL to see whether it answers, plus address validation done entirely offline.
A page that responds is reported as reachable, which says nothing about
whether it is trustworthy, safe or legal.

---

## Features

- **Hierarchical terminal UI.** Thirteen top-level areas, each with its own
  submenu and real workflow. Arrow keys, digit shortcuts, `/` filtering,
  contextual help, breadcrumbs, and safe cancellation.
- **Topic Intelligence.** One topic becomes a grouped, explainable set of
  queries. Every variation records the rule that produced it. Works entirely
  offline with an original lexicon.
- **Independent providers.** Ahmia, Tor66 and OnionLand, each with its own
  adapter and its own health. One provider failing never interrupts the others.
- **Real verification.** Tor v3 address validation with SHA3-256 checksum, and
  passive availability classification: reachable, timeout, refused, HTTP error,
  redirect, temporarily unavailable.
- **Explainable ranking.** Relevance is a lexical match with every component
  displayed. It is not a trust score, and the UI says so.
- **Bounded crawling.** Topic-focused discovery with hard limits on depth,
  pages, and response size. Respects robots.txt by default.
- **Research sessions.** Every run is stored with its queries, providers,
  results, verification history and reports. Sessions can be resumed, compared
  and exported.
- **Four export formats.** JSON, CSV, Markdown and self-contained HTML.
- **Local web dashboard.** The same backend, with live Server-Sent Events
  progress. Binds to localhost by default.
- **No telemetry.** The database is one SQLite file on your disk.

---

## Requirements

- Python 3.10 or newer, with `venv`
- Linux, tested on Kali, Debian and Ubuntu
- Tor, for onion providers. The tool runs without it and reports onion
  providers as unavailable rather than pretending they work.

---

## Installation

```bash
git clone https://github.com/izynu/Umbraseek.git
cd Umbraseek
./install.sh
```

The installer detects your distribution, checks Python and Tor, creates an
isolated virtual environment under `~/.umbraseek`, installs the command, and
runs the application's own health check. It will not report success if that
check fails.

Options:

```bash
./install.sh --yes              # accept defaults, no prompts
./install.sh --prefix DIR       # install somewhere else
./install.sh --plain            # no colour or animation
```

Nothing is installed globally. Python packages live in the installation's own
virtual environment.

---

## Quick start

```bash
umbraseek
```

1. Select **Search & Scan**.
2. Select **Full Topic Search & Scan**.
3. Enter a topic, for example `cybersecurity research`.
4. Leave the variations field empty to generate them automatically, or paste
   your own, one per line.
5. Choose providers. Ahmia is enabled by default.
6. Start the run.

The execution panel shows each stage as it happens: queries sent, results
found, duplicates removed, addresses validated, links checked. When it
finishes, a summary gives the counts, the providers that answered, and the
session id.

Then open **Results & Analysis** to inspect what was found, or **Export &
Reports** to write it out.

---

## The interactive picker

| Area | What it does |
|---|---|
| Search | Topic-based, multi-engine, phrase, advanced, keyword and single-provider search, plus saved profiles and history |
| Scan | Validate addresses offline, check availability, inspect metadata, compare verification passes |
| Search & Scan | The complete pipeline in one run, quick or full |
| Topic Intelligence | Generate, inspect and manage the queries derived from a topic |
| Best Finder | Rank and explain the best matches, and run discovery passes |
| Deep Discovery | Bounded crawling outward from verified seeds |
| Research Sessions | Browse, resume and delete sessions |
| Results & Analysis | Every result by state, source and relevance category |
| Export & Reports | JSON, CSV, Markdown, HTML and summary reports |
| Provider Manager | Enable, disable, health-check and test providers |
| Settings & Diagnostics | Tor, network, database, limits, theme, privacy, health |
| Help & Documentation | Concepts, keys, commands and responsible use |

Keys work the same at every depth:

```
up / down or k / j   move
enter                open
1 to 9               jump to a numbered entry
/                    filter this menu
?                    contextual help
esc / backspace      go back
q                    back, or leave at the top level
ctrl+c               cancel a running job
```

---

## Topic Intelligence

A topic is not sent to a search engine as-is. It is expanded into variations,
each labelled with its category and the rule that produced it:

- **synonym** — alternative phrasings, from the domain lexicon or a general
  substitution
- **narrower** — subtopics that sharpen an over-broad topic
- **broader** — parent concepts, when a topic returns too little
- **related** — terms that co-occur in the domain
- **technical** — documentation and specification framing
- **question** — question forms that surface Q&A and forum content

The generator is deterministic and works offline. It does not call a language
model, and it never sends your topic anywhere. You can edit every variation,
add your own, exclude terms, and save the whole set as a topic profile.

---

## Providers

A provider is an independent adapter with its own transport, parsing, pacing
and health. The registry currently ships:

| Provider | Kind | Requires Tor | Status |
|---|---|---|---|
| Ahmia | onion index | yes | verified working |
| Tor66 | onion directory | yes | verified working |
| OnionLand | onion search | yes | verified working, ads filtered |

Provider health is measured, never assumed. An untested provider says
`not_tested`. A provider that fails says why. **Provider Manager → Check
Provider Health** performs a real request against each one and records the
result.

Many engines that appear in older tools are offline or refuse automated
access. They are not shipped, rather than shipped and broken.

---

## Verification

Every onion address is validated locally before any network request:

- 56 character base32 labels
- version byte must be 3
- SHA3-256 checksum over `.onion checksum`, the public key and the version
- version 2 addresses rejected (the protocol was removed from Tor in 0.4.6)

Availability checking sends one ordinary HTTP request. The outcome is
classified, never guessed:

`reachable`, `not reachable`, `connection timeout`, `connection refused`,
`HTTP error`, `redirect`, `temporarily unavailable`, `not yet verified`,
`skipped`.

A failed check means "did not answer just now". Onion services go up and down
with their operators, so a timeout is not evidence that a service is gone.

---

## Command line

The interactive picker is the default. These commands exist for automation and
never replace it.

```bash
umbraseek
umbraseek search --topic "cybersecurity research"
umbraseek search --topic "..." --providers ahmia,tor66 --limit 10 --json
umbraseek scan --session SESSION_ID
umbraseek scan --session SESSION_ID --validate-only
umbraseek run --topic "cybersecurity research"
umbraseek finder --topic "cybersecurity research"
umbraseek providers
umbraseek providers --test ahmia
umbraseek providers --health
umbraseek export --session SESSION_ID --format markdown
umbraseek dashboard --port 8731
umbraseek doctor
umbraseek version
umbraseek update --check
```

In a non-interactive environment, running `umbraseek` with no arguments prints
help and exits non-zero rather than starting a terminal UI that cannot render.

---

## Dashboard

```bash
umbraseek dashboard
```

Opens `http://127.0.0.1:8731`. The dashboard reads and writes the same
database as the terminal application and runs the same workflow functions. Live
job progress is streamed with Server-Sent Events.

It binds to localhost by default. Binding it elsewhere requires a token, and
the server refuses to start on a non-local address without one:

```bash
umbraseek dashboard --host 0.0.0.0 --token "$(openssl rand -hex 24)"
```

---

## Database

One SQLite file, by default `~/.umbraseek/data/research.db`. It holds topics,
variations, sessions, results, verification history, crawl nodes and edges,
provider state, events and report records.

- **Settings → Diagnostics → Database** shows size, row counts, runs an
  integrity check, and takes a backup.
- `scripts/backup.sh` writes a consistent online backup plus your settings.
- Result insertion is idempotent on `(session, url)`.
- Deleting a session cascades to its results and verification history.

There is no retention timer by default. Set one in **Settings → Privacy** if
you want old observations removed automatically.

---

## Exporting

```bash
umbraseek export --session SESSION_ID --format json
umbraseek export --session SESSION_ID --format csv
umbraseek export --session SESSION_ID --format markdown
umbraseek export --session SESSION_ID --format html
```

The JSON export is the complete record. The HTML export is self-contained with
no scripts and no external assets, so it can be opened anywhere.

---

## Troubleshooting

**Onion providers report unavailable.**
Tor is not running, or not listening on the configured port. Check with
`umbraseek doctor`. Start Tor with `sudo systemctl start tor`, or point
Umbraseek at a Tor binary in **Settings → Tor**.

**A provider works in a browser but not here.**
The provider's page layout may have changed, or it may be refusing automated
requests. **Provider Manager → Test Provider Integration** shows exactly what
came back. The adapter fails loudly instead of silently returning nothing.

**Results look unrelated to the topic.**
Open **Results & Analysis → Relevance Categories** and read the explanation on
an individual result. It names the topic terms that were found and those that
were not.

**The dashboard will not start on my network address.**
That is deliberate. It requires a token for non-local binding.

---

## Updating

```bash
./update.sh --check     # is a newer version in this checkout?
./update.sh             # stage, validate, health-check, activate
./update.sh --rollback  # restore the previous application
```

The updater backs up the application and the database, stages the new files,
installs dependencies, and runs a health check. If the new version fails, it
rolls back automatically and tells you.

---

## Uninstalling

```bash
./uninstall.sh --preview      # show what would be removed
./uninstall.sh                # remove the app, keep your research
./uninstall.sh --purge-data   # also delete the database and exports
```

The uninstaller works from the installation manifest and removes only what the
installer created. It never touches system Tor, shared Python, or files
outside the installation directory. Purging data requires an explicit
confirmation and writes a database backup first.

---

## Security

- Requests leave the machine only for providers you selected and URLs you asked
  to check.
- Onion names are resolved by the proxy, never by the local resolver.
- Page content is parsed as data. Scripts are never executed. Response bodies
  are capped at a configurable byte limit.
- Crawling is bounded by depth, page count, same-origin rules, and robots.txt.
- All research data stays local. There is no telemetry.

See [docs/SECURITY.md](docs/SECURITY.md) for the full model.

---

## Responsible use

Use Umbraseek for authorised research: open-source intelligence, journalism,
academic work, security assessment of your own assets, and general discovery
of public information. Respect the terms of the providers you query and the
laws that apply to you. Do not use it to target private individuals, to
harass, or to access material you have no right to see.

---

## Architecture

```
src/umbraseek/
  app/workflow.py      the research pipeline both interfaces call
  jobs/manager.py      event-driven job model and cancellation
  providers/           one adapter per source, plus the registry
  verification/        onion validation and passive availability checks
  topic_intelligence/  lexicon and variation generator
  crawler/             bounded, topic-focused crawler
  database/            SQLite schema and access layer
  tor/                 Tor discovery and lifecycle
  tui/                 Textual application, pickers and screens
  dashboard/           FastAPI application and static client
  exports/             JSON, CSV, Markdown and HTML writers
  config/              settings and paths
```

The TUI and the dashboard both call `app/workflow.py`. Provider adapters never
import each other. The job manager emits events that any interface can
subscribe to.

See [docs/RESEARCH_AND_ARCHITECTURE.md](docs/RESEARCH_AND_ARCHITECTURE.md).

---

## Testing

```bash
pytest -q
```

The suite covers onion validation against real and synthetic addresses, the
topic generator, the database layer including thread safety, every provider
adapter against deterministic fixtures, the full workflow with mocked
transport, all four exporters, the dashboard API, and the terminal navigation
across every menu node.

Network-dependent integration tests are opt-in:

```bash
UMBRASEEK_LIVE_TESTS=1 pytest tests/integration -q
```

---

## License

MIT. See [LICENSE](LICENSE).

Umbraseek is independent software. It is not affiliated with Ahmia, Tor66,
OnionLand or the Tor Project. Provider names are used descriptively.

## Contributing

Issues and pull requests are welcome at
[github.com/izynu/Umbraseek](https://github.com/izynu/Umbraseek). Run the tests
before opening a pull request. See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## Limitations

- Provider coverage is small on purpose. Only integrations that were verified
  to work are shipped.
- Onion search engines change their markup without notice. When one does, its
  adapter reports itself unhealthy rather than returning misleading results.
- Relevance is lexical. It finds pages that use the words you gave it, and it
  says so. It does not measure trust, safety or quality.
- The crawler does not render JavaScript. Pages that require it are seen as
  they are served.
- The point-in-time status of any onion service is a snapshot, not a verdict.
