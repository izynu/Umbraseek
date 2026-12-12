# OnionSearch — repository research notes

Research date: 2026-12-12. Source reviewed: shallow clone of `https://github.com/megadose/OnionSearch` at commit
`fc9d62c84f9cac9cd260d727bdac770ce3c4c743` (master, 2023-12-29), plus GitHub API metadata, PyPI metadata, open
issues/PRs, and one bounded clearnet HTTP probe per reachable target.

Repo: https://github.com/megadose/OnionSearch

## Overview

OnionSearch is a small Python 3 command-line scraper that queries a hard-coded list of Tor hidden-service search
engines, parses each engine's result page with BeautifulSoup, and writes the scraped `(engine, name, url)` triples to a
CSV file. It is a **scraper, not an index**: every result comes from a third-party engine at query time; the tool stores
nothing but the final CSV.

| Field | Value | How verified |
|---|---|---|
| Package name / version | `onionsearch` 1.3 | `setup.py:6`, PyPI JSON |
| Language | Python 3 | `setup.py:1`, source |
| License | GPL-3.0 (GNU General Public License v3.0) | `LICENSE`, GitHub API `license.spdx_id = GPL-3.0` |
| Stars / forks / open issues (GitHub) | 1872 / 230 / 18 | GitHub REST API, 2026-12-12 |
| Last commit on master | `fc9d62c8`, 2023-12-29, "Update README.md" | `git log -1` |
| Last change to scraper code (`core.py`) | 2022-09-07, "Updated ahmia to v3 onion" | GitHub commits API filtered by path |
| Last PyPI release | 1.3, 2021-10-22 | PyPI JSON |
| Default branch | `master` | GitHub API |
| Archived? | No | GitHub API `archived: false` |

Note: GitHub reports `pushed_at` 2024-08-08, later than any commit on `master`; that push did not land on master (the
only branch is `master`). Treat the effective code state as **frozen since 2022**.

## Repository structure

The entire project is four hand-written files; there are no tests, no CI config, no requirements file in master.

```
onionsearch/
├── .gitignore
├── LICENSE                 # full GPLv3 text
├── README.md               # 186 lines, engine list + CLI docs
├── setup.py                # setuptools, version 1.3, console_script entry point
└── onionsearch/
    ├── __init__.py         # one line: from onionsearch.core import *
    └── core.py             # 967 lines: everything
```

| File | Lines | Role |
|---|---|---|
| `onionsearch/core.py` | 967 | ENGINES table, argparse, all 17 engine functions, `link_finder` parsers, CSV writer, multiprocessing driver |
| `onionsearch/__init__.py` | 1 | star-import of core |
| `setup.py` | 19 | packaging and `onionsearch = onionsearch.core:scrape` entry point |
| `README.md` | 186 | user documentation (partly stale, see below) |

No `tests/`, no `.github/`, no `pyproject.toml`, no `requirements.txt`, no Dockerfile, no documentation of a library
API.

## Architecture

Single-module, top-to-bottom script with four layers:

1. **Static engine table** — `ENGINES` dict, `core.py:22-40`, mapping a short key to a base URL (17 entries).
2. **CLI** — a module-level `argparse.ArgumentParser` built at import time (`core.py:82-100`), so importing
   `onionsearch.core` parses `sys.argv`; the package is not usable as a library without side effects.
3. **One fetcher per engine** — 17 functions (`ahmia`, `darksearchio`, `onionland`, `notevil`, `darksearchenginer`,
   `phobos`, `onionsearchserver`, `torgle`, `torgle1`, `onionsearchengine`, `tordex`, `tor66`, `tormax`, `haystack`,
   `multivac`, `evosearch`, `deeplink`). Each builds a URL/POST, loops pages, and hands a BeautifulSoup tree to
   `link_finder(engine_key, soup)`.
4. **Parsing dispatcher** — `link_finder` (`core.py:751-891`) is a long chain of `if engine_str == ...` blocks, each
   using CSS selectors or `find_all` to pull a name and a link; one branch per engine key.
5. **Aggregation/output** — `scrape()` (`core.py:905-967`) builds the work list, runs the engine functions in a
   `multiprocessing.Pool` (`core.py:944-946`), flattens the result lists, then writes CSV either at the end or
   progressively (`--continuous_write`).

Control flow for one run:

```
argv -> parser.parse_args() (import time)
     -> scrape(): filename $DATE/$SEARCH expansion
     -> func_args = ["engine:search", ...] filtered by --engines/--exclude
     -> Pool(units).map(run_method, func_args)
          run_method: globals()[engine_name](search)  # exceptions swallowed
     -> reduce(concat) -> write_to_csv() per row, or append inside link_finder
     -> print per-engine counts
```

Failure model: `run_method` (`core.py:894-902`) wraps each engine in `try/except Exception` and prints
`Exception occured: {e}` from the worker process, returning `[]` (or `None` for `darksearchio`, which does a bare
`return` on non-200; `scrape`'s `reduce` tolerates `None`). A changed selector therefore silently yields zero results
for that engine while the run reports success. One engine cannot kill the run, but there is no error propagation,
no exit code, and no per-engine status signal beyond the printed exception text.

## Sources / engines

`ENGINES` has **17 keys**; README's "Currently supported" list has **16** (it omits `torgle1`, which is fully
implemented). All 17 have both a fetcher function and a `link_finder` branch — checked individually by grep.

| Key | Base URL (as in code) | Transport / selector | Status |
|---|---|---|---|
| `ahmia` | `juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion` | GET `/search/?q=`; `li.result h4`, href split on `redirect_url=` | Code targets the **v3 onion only**; inline comment `# Offline?`. Clearnet `ahmia.fi/search/` now 302-redirects to `/` and serves a JS-only page ("we have not deployd non-JavaScript version"), so the old HTML selector cannot match even if the onion answers. **Stale/likely broken.** |
| `darksearchio` | `darksearch.io` | GET `/api/search?query=&page=`; JSON `data[].title/.link` | **Dead at DNS**: `darksearch.io` returns NXDOMAIN (checked 2026-12-12). This is the only clearnet engine in the default list. |
| `onionland` | `3bbad7fauom4d6sgppalyqddsqbf5u5p56b5k5uk2zxsy3d6ey2jobad.onion` | GET `/search?q=&page=`; `.result-block .title a`, parses `About N results` | No live check (no Tor in this environment). Plausible but unverified. |
| `notevil` | `hss3uro2hsxfogfq.onion` (v2) | GET `/index.php?q=`; `<p><a>` href `./r2d.php?url=` | Inline `# Offline?`; a **v2 onion address**, unusable on post-2021 Tor. **Clearly dead.** |
| `darksearchenginer` | `l4rsciqnpzdndt2llgjx3luvnxip7vbyj6k6nmdy4xs77tx6gkd24ead.onion` | POST `search[keyword]`; `.table-responsive a` | Code comment "very likely to timeout". Unverified live. |
| `phobos` | `phobosxilamwcg75xt22id7aywkzol6q6rfl2flipcqoc4e4ahima5id.onion` | GET `/search?query=&p=`; `.serp .titles` | Unverified live; PR #46 (2025) proposes removing it as offline. |
| `onionsearchserver` | `3fzh7yuupdfyjhwt3ugzqqof6ulbcl27ecev33knxe3u7goi3vfn2qqd.onion` | GET `/oss/`, discovers hidden iframe `src` then queries it | Endpoint depends on scraping a discoverable iframe; fragile. Unverified. |
| `torgle` | `no6m4wzdexe3auiupv2zwif7rm6qwxcyhslkcnzisxgeiw6pvjsgafad.onion` | GET `/search.php?term=`; `ul#page a` text | Code comment says the service is now "Submarine". Unverified. |
| `torgle1` | `torgle5fj664v7pf.onion` (v2-length) | GET `/torgle/index-frame.php?...`; `#results a.title` | Inline `# Offline?`; not in README. Unverified. |
| `onionsearchengine` | `onionf4j3fwqpeo5.onion` (v2) | GET `/search.php?search=&submit=Search&page=`; `table a b` | Inline `# Offline?`, v2 onion. Comment also preserves an older v2 alias `5u56fjmxu63xcmbk.onion`. **Clearly dead.** |
| `tordex` | `tordex7iie7z2wcg.onion` (v2) | GET `/search?query=&page=`; `.container h5 a` | Inline `# Offline?`, v2 onion. **Clearly dead.** |
| `tor66` | `tor66sewebgixwhcqfnp5inzp5x5uohhdy3kvtnyfxc2e5mxiuh34iid.onion` | GET `/search?q=&sorttype=rel&page=`; `hr` then following `<b><a>` | Unverified; long-running engine, plausible. |
| `tormax` | `tormaxunodsbvtgo.onion` (v2) | GET `/search?q=`; `section#search-results article` | Inline `# Offline?`, v2 onion. **Clearly dead.** |
| `haystack` | `haystak5njsmn2hqkewecpaxetahtwhsbsa64jom2k22z5afxhnpxfid.onion` | GET `/?q=&offset=`; `.result b a`, page offset 20 | Code comment: "At the 52nd page, it timeouts 100% of the time." Unverified. |
| `multivac` | `multivacigqzqqon.onion` (v2) | GET `/?q=&page=`; `dl dt a` | Inline `# Offline?`, v2 onion. **Clearly dead.** |
| `evosearch` | `evo7no6twwwrm63c.onion` (v2) | GET `/evo/search.php?query=&start=&...`; `#results .title a` | Inline `# Offline?`, v2 onion. **Clearly dead.** |
| `deeplink` | `deeplinkdeatbml7.onion` (v2) | GET `/?search=&type=verified`; four-cell table rows | Inline `# Offline?`, v2 onion. **Clearly dead.** |

Verification boundary: the sandbox has no Tor (`tor` binary absent, `127.0.0.1:9050` closed), so no `.onion` endpoint
could be contacted. Statuses above marked "clearly dead" are derived from source-level facts (v2 onion addresses,
maintainer `# Offline?` comments, DNS failure) rather than live onion requests; "unverified" means exactly that.
A stronger external signal: open PR #46 (2025-07-03, unmerged) proposes removing 10 engines — including
`darksearchio`, `notevil`, `phobos`, `torgle1`, `onionsearchengine`, `tordex`, `tormax`, `multivac`, `evosearch`,
`deeplink` — and adding `torch`; open issue #31 ("Errors due to outdated onion search engine addresses") and issue
#46's own summary confirm the engine list has rotted.

The README is stale in three concrete ways:

* it advertises 16 engines while the code ships 17 (`torgle1` is undocumented);
* the `--exclude` example uses `candle`, an engine that exists nowhere in the code (`README.md:111` vs `core.py`);
* the pasted `--help` text is from an older argparse layout (e.g. shows `127.0.0.1:9050` where the code default is
  the string `localhost:9050`, `core.py:83`).

## Query handling

* The query is the single positional argument (`core.py:89`); there is no multi-term syntax, no operators, no
  per-engine query templates beyond string interpolation.
* Interpolation is via `urllib.parse.quote()` with the default `safe='/'` (`core.py:134`, `150`, `192`, ...). Spaces
  become `%20`; `/` is left literal. Fine for these engines, but it means there is no notion of a typed query object
  that adapters can transform.
* Two engines deviate from GET-with-query-param: `darksearchenginer` POSTs `{"search[keyword]": query, "page": n}`
  (`core.py:287`), and `onionsearchserver` first GETs `/oss/` to discover an iframe URL and then substitutes the query
  into that discovered `src` (`core.py:361-369`). The latter is the most brittle construction in the codebase.
* Pagination is engine-specific and derived by parsing result counts from HTML or JSON: regexes such as
  `About ([,0-9]+) result` (onionland), `\.Onion\sites\sfound\s:\s([0-9]+)` (tor66), `([0-9]+) result[s]? found !`
  (onionsearchengine), `of\s([0-9]+)` (torgle1), or `last_page` from JSON (darksearchio). Each engine also has a
  default page cap (`max_nb_page` 10-100) that is **overridden, not capped, by `--limit`** (`if args.limit != 0:
  max_nb_page = args.limit`), so `--limit` is actually "max pages per engine" despite the help text saying "max
  number of pages per engine to load".
* Without `--limit`, a single default run can request 100 pages from onionland/phobos/tordex/tor66 etc. There is no
  global request budget, no concurrency limit per host beyond the process pool, and only `notevil` and
  `darksearchio` sleep (1 s) between pages (`core.py:185`, `267`). No retry/backoff anywhere.
* No result de-duplication, no canonicalization beyond optional domain extraction (`get_domain_from_url`,
  `core.py:724-730`), and no filtering by relevance, type, or freshness.
* `--fields` handling has a bug in `write_to_csv` (`core.py:733-748`): `domain` is appended inside the loop whenever
  the literal token `domain` is requested, independent of the `if f in fields` check, and a requested field can be
  appended twice if `--fields` is passed more than once (`args.fields[0]` is the only list used, because
  `action='append'` + `nargs='*'` produces a list of lists). The same list-of-lists pattern affects `--engines`
  (`core.py:919-921`) and `--exclude` (`core.py:923`): only the first occurrence is honored.
* `--continuous_write` is declared `type=bool` (`core.py:87`), so `--continuous_write False` evaluates to `True`
  (`bool("False")`); once passed, it cannot be turned off from the CLI. README documents the flag as if it worked.

## Tor integration

* One SOCKS proxy string, built once at import: `proxies = {'http': 'socks5h://localhost:9050', 'https':
  'socks5h://localhost:9050'}` (`core.py:101`). `socks5h` is the correct choice: hostname resolution happens at the
  Tor exit/onion layer rather than locally, which both enables `.onion` names and avoids DNS leaks for clearnet hosts
  (the one clearnet engine, `darksearch.io`).
* `--proxy` lets the user point at another SOCKS port, but there is **no** Tor control-port integration (no
  `NEWNYM`, no circuit building), **no** stream isolation (no `IsolateSOCKSAuth` username trick or per-engine
  `SocksPort`), and **no** bundling or detection of Tor. The daemon must already be running.
* **Every request lacks a timeout** (grep of `requests.get`/`s.post` in `core.py` shows no `timeout=` argument;
  only two comments mention timeouts). A dead or slow onion service therefore blocks a worker process until the
  kernel/Tor gives up, which on hidden services can be minutes. Combined with `Pool.map`, the whole run waits for the
  slowest engine.
* When Tor is absent, the symptom is a `SOCKSHTTPConnectionPool ... NewConnectionError('Connection refused')` printed
  per engine and a zero-result CSV — exactly open issue #38. There is no preflight check of the proxy port and no
  actionable error message.
* User-Agents are rotated from an 12-entry `desktop_agents` list (`core.py:42-59`) with a per-request
  `random_headers()`; Accept headers mimic a browser. This is UA spoofing only — no cookies, no JS execution, no
  CAPTCHA handling. Several engines have JS-gated result pages (Ahmia today), which a requests+bs4 scraper cannot
  satisfy.

## Storage and data model

* Output is a single CSV file named from `--output`, default `output_$SEARCH_$DATE.txt` (yes, `.txt` by default,
  `core.py:84`), with `$DATE` = `%Y%m%d%H%M%S` and `$SEARCH` = first 9 characters of the query with spaces removed
  (`core.py:911-915`).
* Written with `csv.writer(..., quoting=csv.QUOTE_ALL)` and configurable single-character delimiter
  (`--field_delimiter`, only honored if length 1, `core.py:104-105`).
* Default columns: `engine,name,link`. Optional `domain` column via `--fields`. Available field names are
  `engine`, `name`, `link`, `domain` (`core.py:63-68`).
* No database, no dedupe, no run history, no raw-response archive, no provenance timestamps per row. Progressive
  writing appends rows inside `link_finder` (`core.py:758-767`), re-opening the file for every result — workable but
  only lightly tested per README's own warning.
* Because results are third-party-controlled strings written with CSV quoting but no formula-neutralization, a link or
  title beginning with `=`, `+`, `-`, or `@` would be interpreted as a formula when the CSV is opened in a
  spreadsheet. This is a code-level observation, not a demonstrated exploit (no malicious result crafted here).
* Strings are only whitespace-collapsed (`clear()`, `core.py:113-116`); no URL validation, no scheme allow-list, no
  `.onion`-only enforcement. Clearnet or non-HTTP strings returned by an engine are written as-is (subject to the
  optional `domain` regex).

## Interface

* CLI only, one console script: `onionsearch = onionsearch.core:scrape` (`setup.py:14`).
* Usage: `onionsearch "<query>" [--proxy HOST:PORT] [--output PATH] [--continuous_write BOOL] [--limit N]
  [--engines ...] [--exclude ...] [--fields ...] [--field_delimiter C] [--mp_units N]`.
* Progress: `tqdm` bars per engine, positioned by `current_process()._identity[0]` — a CPython private attribute
  (`core.py:124-129`), which breaks under `spawn` start methods and is why README warns bars misbehave with
  `mp_units > 1`.
* No library API in practice: importing `onionsearch.core` executes `parse_args()` at module import (`core.py:100`),
  so any embedding harness must mutate `sys.argv` first. No return value, no structured result objects, no JSON output.
* No interactive mode, no config file, no logging facade (plain `print` from child processes).

## Installation

* `pip3 install onionsearch` (PyPI, last release 1.3, 2021-10-22) or `git clone ... && python3 setup.py install`.
* Runtime dependencies declared in `setup.py:10`: `requests`, `argparse` (stdlib — redundant), `termcolor`
  (**imported nowhere**; dead dependency), `tqdm`, `html5lib`, `bs4`, `PySocks`. `urllib3` is used via
  `urllib3.exceptions.ProtocolError` without being declared (pulled in transitively by `requests`).
* `html5lib` is a hard requirement because every parse calls `BeautifulSoup(text, 'html5lib')`; its absence is the
  cause of open issue #39. `bs4` + `html5lib` is also the slowest parser choice.
* No pinned versions, no lockfile, no `requirements.txt`, no `pyproject.toml` in master. PR #46 would modernize this
  (add `pyproject.toml`/`requirements.txt`, delete `setup.py`) but is unmerged.
* Python 3 only; no stated minimum version. `setup.py` uses `find_packages()` and includes package data.

## Maintenance

* Effectively dormant: master's last commit (2023-12-29) touched only README; scraper code last changed 2022-09-07.
  PyPI last release 2021-10-22, so `pip install` gives a build that predates even the v3-Ahmia fix.
* 18 open issues, several of them the exact rot seen in code: #31 "outdated onion search engine addresses",
  #30 SOCKS connection errors to a v2 address (`msydqstlz2kzerdg.onion`), #39 html5lib parser error, #38 connection
  refused (Tor not running), #28 core.py changes ignored after install.
* Open PRs: #45 (add SECURITY.md, 2025-05), #46 (replace/curate engines, add `torch`, modern packaging, 2025-07),
  #47 (README install option, 2026-10). None merged as of 2026-12-12. PR #41 (2024-08, "Added csv export, disabled
  SSL check") was closed unmerged, so master still verifies TLS by default and has no CSV-export subcommand.
* No CI, no tests, no dependency updates, no security policy in master. Bus factor: one maintainer.

License and attribution (verbatim from `LICENSE` and `setup.py`):

```
                    GNU GENERAL PUBLIC LICENSE
                       Version 3, 29 June 2007

 Copyright (C) 2007 Free Software Foundation, Inc. <https://fsf.org/>
 Everyone is permitted to copy and distribute verbatim copies
 of this license document, but changing it is not allowed.
```

`setup.py` classifier: `"License :: OSI Approved :: GNU General Public License v3 (GPLv3)"`; README: "GNU General
Public License v3.0". GPLv3 is copyleft: if Umbraseek copied code from this project and distributed the result, the
derivative would have to be GPLv3-licensed and ship source. Re-implementing the *approach* (engine table + per-engine
adapter + CSV) is not copying; copying `core.py` functions verbatim would trigger GPL obligations. Attribution to
`megadose/OnionSearch` is also the honest thing to do in docs/credits regardless.

## Security limitations

| Limitation | Evidence |
|---|---|
| No request timeouts; a single slow engine can hang the run | no `timeout=` anywhere in `core.py`; issue #38 reports indefinite connection failures |
| Exceptions swallowed per engine; failures look like "0 results" | `run_method`, `core.py:894-902` |
| No Tor preflight or control-port use; no stream/circuit isolation | `core.py:101`; no `stem`/control-port code |
| Every result is an unvalidated third-party string — no URL scheme check, no `.onion` enforcement | `link_finder`, `write_to_csv` |
| CSV formula injection not neutralized (spreadsheet-open risk) | `write_to_csv`, `core.py:733-748` (code observation) |
| UA spoofing only; no JS, so JS-gated engines silently fail | `random_headers`, Ahmia live probe |
| html5lib parse of hostile HTML — parser-level risk accepted; no size cap on responses | every `BeautifulSoup(..., 'html5lib')` call |
| `argparse` at import time makes the module unsafe to import in another tool | `core.py:82-100` |
| Dead dependency (`termcolor`) and undeclared `urllib3` import | `core.py:20`, `setup.py:10` |
| Default run scrapes up to 100 pages per engine, no global budget — noisy against third parties | `max_nb_page` defaults in each fetcher |

## Working vs broken vs unverified

**Verified working (source-level; runtime not executed because no Tor here):**

* Package installs as `onionsearch` 1.3 from PyPI, console entry point `onionsearch.core:scrape`.
* `core.py` compiles under Python 3 (`py_compile`).
* All 17 `ENGINES` keys have a corresponding fetcher function and a `link_finder` branch (grep-checked 1:1).
* SOCKS5h proxy wiring is correct in principle (`socks5h://` → remote DNS, no DNS leak, `.onion` capable).
* CSV output with configurable delimiter and QUOTE_ALL; `$DATE`/`$SEARCH` filename templating implemented.
* Default-engine exclusion logic exists (`--engines` / `--exclude`), multiprocessing pool with per-engine isolation.

**Appears broken / stale:**

* `darksearchio` — `darksearch.io` NXDOMAIN on 2026-12-12; the only clearnet engine, dead.
* `notevil`, `onionsearchengine`, `tordex`, `tormax`, `multivac`, `evosearch`, `deeplink`, `torgle1` — all use
  16-character (v2) onion addresses, retired by Tor in 2021; several carry `# Offline?` in source.
* `ahmia` — code targets only the onion v3 endpoint and parses the pre-2022 non-JS HTML (`li.result h4`,
  `redirect_url=`); live clearnet Ahmia now 302s search to a JS-only page, so the selector path is stale.
* README engine count (16) mismatches code (17); README example references nonexistent engine `candle`.
* `--continuous_write` cannot be set to false (`type=bool` bug); `--limit` overrides rather than caps page counts;
  `--fields` can duplicate columns.

**Unverified (not confirmable without Tor / a live engine):**

* Whether `onionland`, `phobos`, `tor66`, `haystack`, `torgle`, `darksearchenginer`, `onionsearchserver` still answer
  and still match their selectors.
* PR #46's claim that exactly 10 engines are offline and that `torch` works.
* Any claim about result quality, completeness, or indexing coverage of these engines.
* Stars/dates beyond the API snapshot above (no historical star curve was reconstructed).

## Lessons for Umbraseek

| Lesson | What OnionSearch shows | Umbraseek implication |
|---|---|---|
| Engine adapters must be declarative and independently testable | One 967-line file with 17 hard-coded functions and an if-chain parser; a selector change silently returns `[]` | Define each engine as a config/plugin (URL template, method, JSON/HTML extractor, health flag) and unit-test extractors against saved fixtures |
| Health-check engines, don't ship dead defaults | 10+ dead engines remain in the default list years after death; no way to know without reading comments | Keep a per-engine `status` (alive/degraded/dead) + `last_verified` date; skip dead engines by default; expose `--check-engines` |
| Always set request timeouts and bound the run | No timeout, 100-page defaults, whole run blocked by one slow onion | Global deadline + per-request timeout + max results/pages budget; report partial results with reasons |
| Fail loudly per source, not silently | `except Exception: print(...)` returns `[]` indistinguishable from "no results" | Structured per-source outcome (`ok`, `http_error`, `parse_error`, `timeout`, `skipped`) surfaced to the user and stored in DB |
| Validate and canonicalize links before persisting | Raw third-party strings into CSV; CSV formula injection possible; no scheme check | Parse with `urllib`, allow only http/https (+`.onion` policy), dedupe on canonical host+path, neutralize spreadsheet formulas |
| Remote DNS via `socks5h` is the right Tor default | Good choice in `core.py:101` | Keep `socks5h`, add stream isolation (per-engine SOCKS auth or separate ports) and optional Tor control-port NEWNYM |
| Don't parse HTML when an API exists; when parsing, isolate it | Only `darksearchio` used a JSON API; everything else regex/CSS-matched to volatile markup | Prefer documented APIs; where scraping, keep selectors in one file with fixtures and version them |
| Packaging/import hygiene matters for a library | argparse at import time, dead deps, no pyproject/CI | Clean import, typed query/result objects, pyproject, pinned deps, CI tests, JSON/DB output |
| Licensing discipline | GPLv3 copyleft | Do not copy `core.py` code into Umbraseek; re-implement; credit the project in docs |
| Query model should be richer than a string | Quote-and-interpolate only; no operators, no per-engine syntax | Typed `Query` object with terms/operators/time filters and per-adapter serialization |
| Persist provenance, not just rows | CSV only; no timestamps, engine version, or raw response | Store source engine, fetched-at, query, raw-response hash/snippet for passive verification |
