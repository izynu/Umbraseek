# Research and architecture

This document records the research behind Umbraseek, what it concluded, and how
the implementation reflects those conclusions. Claims are labelled as verified,
unverified or proposed. Per-project notes with file-level evidence live in
`docs/research/`.

## Executive summary

The onion search tooling ecosystem is largely stale. Of the tools studied, most
name engines that no longer exist, parse markup that has since changed, or have
not been updated in years. Two exceptions stand out: Ahmia, which still serves a
real full-text index, and a small set of directory-style sites such as Tor66.

The practical conclusion is that a new tool should not inherit an engine list
from an old one. It should ship a small number of adapters that were verified
against live services, treat a provider's health as an observed fact, and fail
loudly when a layout changes. That principle shaped every provider in
Umbraseek.

## Method

- Reference repositories were cloned shallowly into a scratch directory and read
  at source level. README claims were checked against the code that implements
  them.
- Bounded requests (one or two per endpoint, timeouts enforced, no retries) were
  used to confirm whether an endpoint still responds. No CAPTCHAs were
  attempted, no credentials were used, and no installation script from a
  reference repository was executed.
- A Tor daemon (0.4.9.18, the expert bundle) was run locally with a private data
  directory for the duration of provider testing, then stopped.
- Umbraseek's own provider adapters were then validated against the same live
  services through that daemon.

## Reference project analysis

Detailed notes: `docs/research/onionsearch.md`, `onionsearcher.md`,
`darkdump.md`.

### megadose/OnionSearch (Python, no license file in tree at snapshot)

A multiprocessing scraper over a hardcoded engine dictionary. The dictionary
contains thirteen engines; at the snapshot several hosts were unreachable and
others returned no parseable results because their selectors had drifted.
Architecture lesson: the engine list ages badly, and there is no health signal
when it does. Umbraseek takes the opposite approach: adapters are individually
tested and individually report unhealthy.

### OnionSearcher/.OnionSearcher (C#, GPL-3.0)

A Windows desktop application with a SQL-backed crawler and manager. The
architecture separates crawler, searcher, manager and admin databases, which is
a reasonable shape, but the project has not been updated since 2017 and the
engine set is obsolete. Lesson: separate the crawl store from the query store,
which Umbraseek does with session-scoped crawl nodes and edges.

### josh0xA/darkdump (Python, MIT)

An actively maintained CLI with a Flask UI, six engine adapters and a breach
mode. The notes at the snapshot observed that the clearnet Ahmia path and the
Tor-based Tor66 and TorDex paths worked, while four adapters returned zero or
only advertising links. Lesson: ship only what you have verified, and make the
result of a broken parser visible rather than silently empty. Also the source of
the ad-filtering requirement: OnionLand style results mix paid placements with
organic ones, and a research tool must not present an advert as a finding.

### milesrichardson/docker-onion-nmap (Shell, no license at snapshot)

A thin Docker wrapper around nmap with proxying configured for Tor. Studied for
its proxy architecture only. Active scanning is out of scope for Umbraseek by
design; this project is cited here so the boundary is explicit rather than
implied.

### s-rah/onionscan (Go, NOASSERTION)

A service scanner. It demonstrates what metadata a passive inspector can
collect, but most of its checks are active probes. Umbraseek takes only the
passive subset: an ordinary request, a status classification, and title and
description extraction.

### k4m4/onioff (Python, MIT)

A URL inspector classifying alive and dead onion addresses. Its classification
vocabulary informed Umbraseek's verification states: reachable, timeout,
refused, HTTP error, redirect, temporarily unavailable. It has not been updated
since 2022.

### ail-project/ail-framework (Python, AGPL-3.0)

A large analysis framework with a modular collector and a typed storage layer.
Its module boundaries and event-driven ingestion are the closest thing in the
ecosystem to a production architecture. Umbraseek adopts the event model idea,
not the code, and its much narrower scope.

### Ahmia

The one index that consistently works. Its clearnet site returns a redirect to
the front page for automated requests and sets `Disallow: /search/` in
robots.txt, so Umbraseek queries the onion surface over Tor instead. That
surface issues a per-session form token; the adapter performs the two-step
token flow and reports unhealthy if the flow changes.

## What actually works today

Verified during this cycle against live services through Tor:

| Source | Kind | Status | Evidence |
|---|---|---|---|
| Ahmia (onion) | full-text index | working | 100 results for a live query via the form-token flow |
| Tor66 | directory | working | parseable entries for a live query |
| OnionLand | search | working | entries returned; ads filtered; redirect wrapper resolved |

Not shipped, because they were unreachable or refused automated access at the
snapshot: the majority of engines named by OnionSearch and darkdump, including
several `.onion` hosts that no longer resolve and at least one clearnet host
that returns 403 to non-browser clients.

This table is the honest state of coverage. It is small on purpose. A tool that
lists twenty engines and delivers three is less useful than one that lists three
and delivers three.

## Architectural conclusions

### Why Python

The workload is network-bound and parse-bound, not CPU-bound. The ecosystem for
async HTTP (`httpx`), HTML parsing (`BeautifulSoup`, `lxml`) and a real terminal
widget toolkit (`Textual`) is mature. The value of this tool is in the interface
and the auditability of its output, and both are faster to get right in Python.

### Why Textual

The central requirement is a hierarchical picker that feels native. Textual
provides focus management, message-passing between widgets, reactive state, CSS
styling, terminal resize handling, and a headless test mode that lets the whole
navigation tree be exercised in CI. Those last two matter: the navigation was
tested across every one of the ninety-seven leaf screens without a terminal.

### Why Go and Rust were rejected for version one

Both would be appropriate for a headless daemon or a high-throughput crawler.
They were not chosen here because the first requirement is an excellent
interactive terminal, and the Python widget ecosystem is materially ahead for
that. This is a decision about ordering, not about superiority. A future
headless service in Go or Rust that speaks the same database is a reasonable
direction and is listed as an open question below.

### Why SQLite

The product is local-first. A single file is easy to back up with the online
backup API, inspect with any SQLite client, and delete completely on uninstall.
WAL mode keeps a dashboard read from blocking a terminal write.

## Umbraseek architecture

```
src/umbraseek/
  cli.py               argument parsing; opens the TUI when a terminal is present
  app/workflow.py      the research pipeline, called by both interfaces
  jobs/manager.py      job lifecycle, stages, events, cancellation
  providers/           base contract, registry, one module per adapter
  verification/        onion.py (offline) and verifier.py (network)
  topic_intelligence/  lexicon.py and engine.py
  crawler/bounded.py   the bounded crawler
  database/db.py       schema and access layer
  tor/manager.py       discovery, lifecycle and proxy status
  exports/writer.py    four writers
  tui/                 app.py, menu_tree.py, widgets/, screens/, themes/
  dashboard/           api.py and a static client
  config/settings.py   paths and typed settings
```

### The pipeline

`app/workflow.py` runs seven stages, each a scope on the job:

1. **prepare**: generate or accept variations, create the session row.
2. **search**: run providers concurrently with a bounded semaphore.
3. **deduplicate**: normalise URLs, merge across queries and providers.
4. **validate**: offline address checks.
5. **verify**: one request per URL, classified.
6. **persist**: idempotent result insert plus verification observations.
7. **summarize**: counts, provider stats, terminal session status.

The session is finalized in a `finally` block regardless of outcome, so a
cancelled or failed run is never left marked `running`.

### Provider contract

Every adapter subclasses `BaseProvider` and provides a `ProviderMeta`, a
`search` implementation and optionally a `probe`. The base class owns pacing,
one retry, rate-limit handling and the error taxonomy. An adapter owns only its
transport shape and its parser. It may not import another adapter.

For example, Tor66 is a directory rather than a full-text index, and says so in
its results (`raw.scope = "directory"`), so ranking can weight it correctly.

### Job and event model

A `Job` emits plain dataclass events: stage boundaries, results found, results
verified, warnings, errors and completion. Subscribers are plain callables, so a
Textual widget, an SSE writer and a test recorder all consume the same stream.
Counters are updated from events, never estimated.

### Data model

Topics and variations persist independently of sessions so a topic profile can
be reused. Sessions own results; results own verification history; crawl nodes
and edges are keyed to the session. Result insertion is idempotent on
`(session_id, url)`, which is what makes re-running a query safe.

### TUI navigation

`tui/menu_tree.py` is a declarative tree. Every leaf names a screen id, and a
dispatch module maps ids to builders. A test walks the tree and asserts that
every leaf resolves, which is what prevents a decorative menu item from
shipping.

## Threat model

| Threat | Mitigation |
|---|---|
| Malicious page content | parsed as data, never executed; size-capped; escaped on export |
| DNS leak of an onion name | proxy-side name resolution only |
| Unbounded network activity | per-provider pacing, page budgets, depth limits |
| Session left inconsistent | terminal status written on every exit path |
| Dashboard exposed remotely | localhost default; token required for any other bind |
| Provider markup change | adapter raises a specific error; health records it |
| Silent data loss | online SQLite backup, manifest-based uninstall |

## Decisions and rejected alternatives

- **A single "search everything" function.** Rejected. Providers differ enough
  in shape and failure mode that a shared implementation would either hide
  differences or accrete conditionals.
- **A language model for query expansion.** Rejected for the default path. It
  costs money, sends the topic off-device, and makes output non-deterministic.
  The lexicon is original and offline.
- **A single relevance number with no breakdown.** Rejected. Every score is
  stored with its components and shown in the interface.
- **Trust or safety scoring.** Rejected outright. The tool has no basis for such
  a claim, and implying one would be the most harmful thing it could do.
- **Rendering JavaScript during verification.** Rejected. It turns a passive
  check into a browser session with all the associated exposure.

## Open questions

- A headless daemon in Go or Rust that shares the SQLite schema and serves the
  same API.
- A provider manifest that can be updated without a release, so a parser fix
  ships faster than a version bump.
- Optional semantic ranking, clearly labelled and off by default, for users who
  supply their own embedding endpoint.
- A structured evidence format for exports aimed at legal or journalistic use.
