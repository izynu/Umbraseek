# darkdump — Source-Level Research Report

Repository: https://github.com/josh0xA/darkdump
Research snapshot: 2026-12-12. Cloned shallow (`--depth 1`) to `/tmp/umb-research/darkdump`.
Method: read all source, ran the CLI and the Flask app against live endpoints (clearnet and, where required, the local Tor SOCKS proxy on `127.0.0.1:9050`), replayed every parser against captured live HTML. One or two bounded requests per engine; no CAPTCHA solving, no logins, no install script execution.

---

## Overview

Darkdump is a Python onion-search CLI with a bundled Flask web UI. The README describes it as "an open-source OSINT tool for deep web investigation" that fetches results from multiple dark-web search engines, optionally deep-scrapes each result for emails/metadata/keywords/documents/images, and filters everything against Ahmia's public abuse blacklist. It was originally a single-engine (Ahmia) scraper; the current tree (v4) has six engine adapters, a breach-intelligence mode, and a local browser UI.

| Fact | Value | Evidence |
|---|---|---|
| Repo | `josh0xA/darkdump` | clone |
| License | MIT (`LICENSE`) | `/tmp/umb-research/darkdump/LICENSE` |
| Primary language | Python 3 (no version pin) | headers, `requirements.txt` |
| Stars / forks | 1,839 / 336 (GitHub API, 2026-12-12) | REST `repos/josh0xA/darkdump` |
| Created | 2021-02-11 | GitHub API |
| Last push | 2026-04-08T03:11:37Z | GitHub API |
| Last commit | `59912f6` "Update README.md", 2026-04-07 23:11:37 -0400 | `git log -1` |
| Open issues | 6 | GitHub API |
| Archived | no | GitHub API |
| Repo size | 2,055 KB | GitHub API |
| Tests / CI / packaging | none (no `.github/`, no tests, no `setup.py`/`pyproject.toml`) | tree listing |
| Version | `__version__ = 4`; banner prints "v4" | `darkdump.py:24`, `banner/banner.py` |

The README's headline claims are only partly borne out: the clearnet Ahmia path and the Tor-based Tor66/TorDex paths work, but four of the six engine adapters return zero or only advertising links on live pages because their selectors or query parameters are stale.

---

## Repository structure

```
darkdump/
├── darkdump.py                 # 1,646 lines — CLI, Configuration, all engine adapters, scrapers, ResultSaver, breach mode
├── darkdump-web/
│   ├── app.py                  # 545 lines — Flask SSE web UI, imports classes from ../darkdump.py
│   ├── requirements.txt        # flask>=3, requests, bs4, html5lib, nltk, textblob, PySocks
│   └── templates/index.html    # 573 lines — single-page UI, client-side render + export
├── headers/agents.py           # 183 desktop User-Agent strings (Chrome 17–41 era, ~2013–2015)
├── banner/banner.py            # ASCII banner (termcolor)
├── install.sh                  # pip install + generates /usr/local/bin/{darkdump,darkdump-cli} launchers
├── uninstall.sh
├── requirements.txt            # pinned: requests 2.32.3, bs4 4.12.3, nltk 3.9.1, textblob 0.18.0.post0, PySocks 1.7.1, ...
├── imgs/                       # README screenshots
├── LICENSE                     # MIT, "Copyright (c) 2021 Josh Schiavone"
└── README.md
```

There is no package layout, no dependency injection, and no separation between the CLI and the web app: `darkdump-web/app.py` locates the repo root by walking up for `darkdump.py` and then imports the CLI module (`app.py:19-47`). Breach-query generation and severity classification are duplicated between `darkdump.py` and `app.py` rather than shared.

---

## Architecture

Monolithic, procedural, synchronous.

| Layer | Implementation | Location |
|---|---|---|
| Engine registry | `Configuration.SEARCH_ENGINES` dict, one entry per engine with `base`, `api`, `onion`, `tor_required`, `filtered`, `result_tag`, `needs_nonce`, `parser` | `darkdump.py:245-315` |
| Dispatch | `if/elif` chain on engine key in both `crawl()` and `breach_intel()` and again in the web app | `darkdump.py:1024-1036`, `darkdump.py:1345-1357`, `app.py:151-163` |
| Fetch | one `_fetch_<engine>()` method per engine; `requests.get` with a random UA, optional `proxies=` | `darkdump.py:495-901` |
| Scrape | `_scrape_site()` — one GET per result, BeautifulSoup `html.parser`, extracts meta tags, links, regex emails, document extensions, optional image gallery | `darkdump.py:903-958` |
| Filter | `AhmiaBlacklist` — downloads MD5 hashes of banned onion hosts, checks each result host | `darkdump.py:365-414` |
| Output | `ResultSaver` (JSON/CSV/TXT) | `darkdump.py:70-194` |
| UI | Flask, `text/event-stream` SSE, threaded worker + `queue.Queue`, client-side rendering/export | `app.py:82-531` |

Notable properties:

- **No async, no connection pooling, no per-host rate limiter** (except the opt-in `--breach-delay`). The CLI's own comments advertise "indexing is viable, skipping dead onions", but nothing is indexed or cached.
- **No pagination.** Each adapter takes only page 1 (`onionland` has `&page=1` hardcoded) and truncates to `amount`.
- **Dead helpers.** `clean_text`, `extract_keywords`, `analyze_text` (NLTK/TextBlob) are never called from the crawl path; `import socket` and `import nltk` are unused. This is why `nltk`/`textblob` can be imported without downloading any corpus.
- **No persistent store.** Despite the "OSINT tool" framing, nothing is stored between runs; outputs are files the user names.

---

## Sources / engines (with verified status)

Each engine was probed once on 2026-12-12, and the repo's own parser function was executed against the captured HTML.

| Key | URL used by code | Transport | Live result | Parser outcome | Status |
|---|---|---|---|---|---|
| `ahmia` | `https://ahmia.fi/search/?q={q}` + nonce; onion addr unused | clearnet (even with `-p`) | HTTP 200 after nonce; 100 `<li class="result">` | Correct — 3/3 results, title+desc+host | **Working** |
| `notevil` | `notevil2ebbr…onion` with `/search?q=`, `/?q=`, `/index.php?q=`, `/search?phrase=` | Tor | All four return HTTP 200 but **empty** result sets; the site's real form parameter is `search` (`/search?search=…` → 10 `.custom-result-item`) | Expects `li.result`; fallback returns an ad link or nothing. 1 bogus result in test | **Broken (stale param + markup)** |
| `tordex` | clearnet `https://tordex.cc/search?query={q}`; onion `/search?query=` | Tor (onion) / clearnet | Onion 200 → 55 `.container h5 a`, 3/3 parsed. Clearnet **HTTP 404** | Onion parser correct | **Partially working** (Tor only) |
| `tor66` | `tor66seweb…onion/search?q={q}&sorttype=rel` | Tor | HTTP 200, 21 `<hr>`/`<b>` blocks | Correct — 3/3 with descriptions | **Working** |
| `onionland` | `3bbad7f…onion/search?q={q}&page=1` | Tor | HTTP 200, 24 `.result-block` (4 ads, 20 organic) | Expects `?l=` double-encoded param; site now uses `/r?s=<base64>` (and `/ads/click?s=`). **0 results** | **Broken (stale redirect format)** |
| `excavator` | `2fd6cemt…onion` + `/search?q=`, `/search?query=`, `/?q=`, `/index.php?q=` | Tor | `/search?q=` 302→`/`; `/search?query=` 200 with ~24 results wrapped as `/out/<base64>` inside `div.mx-auto` | Expects `div.result` with direct `.onion` hrefs; fallback excludes engine-host links and `/out/` links are all engine-host. **0 results** | **Broken (selectors + redirect indirection)** |

Details that matter:

- **Ahmia** genuinely needs the hidden nonce. `_fetch_ahmia()` GETs the homepage, reads `#searchForm input[type=hidden]`, appends `&<name>=<value>` to the search URL (`darkdump.py:506-516`). Verified live: without the nonce `/search/?q=privacy` returns `302 → /`; with it, HTTP 200 and `id="ahmiaResultsPage"`. The configured onion URL is dead code — under `-p` the code still fetches the **clearnet** `api` URL, and the onion `/search/?q=` path itself 302-redirects to `/`.
- **Not Evil** results today are `<div class="custom-result-item">` with `custom-result-title`, `custom-result-url`, `custom-result-description`; the search form's input is `name="search"` (`/tmp/umb-research/notevil2.html`). The `?q=` variants return the page shell with no results and one sponsored banner link, so the "fallback: scan for .onion links" branch turns an ad into a fake result.
- **TorDex** the clearnet site is now a WordPress marketing page (`<title>TorDex – The uncensored anonymous Tor Search Engine</title>`). `/search?query=` → 404; `/search/privacy` and `/?query=` render marketing copy with zero result anchors. Only the onion endpoint is a real search engine.
- **OnionLand** redirector changed from `?l=<double-encoded URL>` to `/r?s=<base64 blob>`; the code's `parse_qs(...).get('l')` yields `''` for every organic result and it skips all ads. Reproduced: 0 parseable results from 24 blocks.
- **Excavator** also has a real CSAM-filtering problem in addition to being broken: the single `/search?query=privacy` probe returned sponsored listings that openly advertised child sexual abuse material (titles redacted here). Its `filtered: False` flag is accurate, and the Ahmia blacklist cannot help because the hrefs point at the engine's `/out/` redirect, not at a `.onion` host.

### Engine list vs README

The README table matches the code's six entries exactly, including the `filtered` and `tor_required` flags for Ahmia. What the README does **not** say is that four of the six adapters return nothing usable. "Six engines are available via `-e`" is true at the registry level, misleading at the functional level.

---

## Query handling

| Aspect | Behaviour | Location |
|---|---|---|
| URL construction | `str.format(query=...)` for all engines | `darkdump.py:249, 272, 285, 297, 516, 630, 687, 761` |
| Encoding | `requests.utils.quote(query)` for notevil, tordex, tor66, onionland, excavator | e.g. `darkdump.py:554, 627, 687, 761, 833` |
| **Ahmia** | **No encoding** — raw query interpolated into `https://ahmia.fi/search/?q={query}` | `darkdump.py:516` |
| Result cap | `amount` slices the parsed list; no pagination | e.g. `darkdump.py:530, 657` |
| Dedupe | exact `site_url` always; `-u` adds normalised title+description fingerprint | `darkdump.py:1059-1076` |
| Empty results | printed as "No results returned", exit 0 | `darkdump.py:1043-1045` |

The Ahmia path is a genuine query-injection bug: `requests` percent-encodes spaces but not reserved delimiters. Verified with `requests.Request(...).prepare()`: a query containing `#` truncates the URL at the fragment and `&` starts a new parameter. A query such as `foo&amount=999` becomes part of the request string. The `-a/--amount` value is not capped in the CLI; the web UI caps at 50 but `int()` on a non-numeric `amount` raises and returns HTTP 500 (verified: `GET /search?q=privacy&amount=abc` → 500, `app.py:111`).

Breach mode builds 16 queries for an email target (8 direct, 3 domain-scoped, 3 username-variant, 4 hash/paste hints) or 15 for a domain (`darkdump.py:1159-1222`), runs them serially with a default 1.5 s delay, and reuses the same engine adapter each time. For Ahmia that means **two HTTP requests per query** (homepage nonce + search) — 32 requests for a default email scan, with no global budget and no per-host limiter. Severity is a substring heuristic over title/description/URL (`CRITICAL` if "config", "combo", "fullz", etc. appear anywhere). In a live run, a page titled "The Main Configuration File" was classified CRITICAL solely because of the word "config" — a false positive that an analyst would have to discard manually.

---

## Tor integration

- Proxy is a hardcoded class constant: `socks5h://localhost:9050` (`darkdump.py:214`), applied to both `http` and `https` keys in a `proxies` dict (`darkdump.py:972-975`). `socks5h` is the correct choice — hostname resolution happens at the exit node, so `.onion` names resolve.
- `PySocks==1.7.1` is pinned, which `requests` needs for SOCKS.
- Connectivity check: `GET https://check.torproject.org/api/ip`, asserts `IsTor` (`darkdump.py:348-362`). Verified live both directions (direct → `IsTor:false`; via `127.0.0.1:9050` → `IsTor:true`, exit `185.129.62.62`).
- Tor-only engines auto-enable the proxy when `-p` is omitted, with a warning (`darkdump.py:977-987`). Good.
- The README instructs the user to enable `ControlPort 9051` and a `HashedControlPassword`. **The code never touches 9051 or the Tor control protocol** (`grep -rn "9051|ControlPort"` → no hits). That setup step is unnecessary and misleads users into opening an authenticated control port.
- `-p` is rejected unless `-s` or `--breach` is also present (`darkdump.py:1575-1579`). Two documented examples (`-e notevil -p`, `-e onionland -p` with no `-s`) therefore exit with a usage error — verified. The web UI does not share this restriction and forces the proxy for `tor_required` engines.
- `-s` without `-p` triggers `check_tor_connection({})`, sees "not through Tor", and **silently aborts the whole crawl** (`darkdump.py:1015-1017`). Verified: `-q privacy -s` printed "Connection successful but not through Tor." and exited before searching.

---

## Storage

There is no database and no schema. Storage is entirely file output:

- `ResultSaver` (`darkdump.py:70-194`) infers format from extension and writes `.json` (query/engine/timestamp/result_count/results), `.csv` (union of field names, list/dict flattened through `json.dumps`), or `.txt`. Verified live: a 3-result JSON file has the documented envelope and per-result `title`/`description`/`url`.
- Image scraping writes `dd_scrape_image_dump/<sanitized-url>.html` in the **current working directory**, containing `<img src="{url}">` with the URL interpolated unescaped (`darkdump.py:452-462`).
- Breach mode writes a richer JSON with `severity_summary`, `category_summary`, and per-hit `artefacts`; verified live (24 results, 16 queries, `CRITICAL=5 HIGH=7 MEDIUM=3 INFO=9`).
- The web app stores nothing server-side: SSE events stream to the browser, and `/export` accepts a client-supplied JSON array and re-serialises it as a download (`app.py:461-531`). That endpoint is a reflector with no size or schema check, but it is loopback-only.

For Umbraseek this is the clearest design gap to avoid: darkdump discards provenance, raw HTML, and fetch timestamps, so a parser regression cannot be re-processed — it has to be re-scraped.

---

## Interface

**CLI** — argparse, flags documented in README (`-q -a -e -p -s -i -u -d -o --breach --breach-deep --breach-delay`). Coloured terminal output, banner, OS descriptor. The `--help` engine text enumerates all six engines (`darkdump.py:1511-1519`). Exit codes: 0 on "no results" or engine exception (errors are printed, not propagated), making scripted use unreliable.

**Web** — Flask on `127.0.0.1:50001`, `threaded=True` (`app.py:545`). Routes: `/` (engine dropdown from the registry), `/tor-status` (live exit IP), `/search` (SSE), `/breach` (SSE), `/export` (POST → file download). Verified by booting the app: `/` → 200 with engine names, `/tor-status` → 200 `{"tor":…,"ip":…}`, `/search?q=privacy&amount=3` → `text/event-stream` emitting `count`, three `result` events, `done`, `/export` → 200 with `Content-Disposition: attachment`. Result cards are built with `innerHTML` but every interpolated field passes through `esc()` (`index.html:379-384, 428-435`), so the obvious stored-XSS vector is closed.

Interface inconsistencies:
- `install.sh:133` tells the user to open **port 5000**; the app binds **50001** (README and `app.py:544` agree on 50001). Verified in the script text.
- `app.py:5` docstring also says 5000.
- The app can fail to start if `index.html` is not found on the template search path — in my import test via `importlib` (CWD outside the repo) `GET /` raised `TemplateNotFound: index.html`; booting the file normally from the repo works, because Flask's template root is derived from the app module location. Worth noting as a fragile launch assumption, not a user-facing bug.

---

## Installation

`install.sh` is a bash script that (1) finds `python3`/`pip3`, (2) `pip install --quiet -r requirements.txt` and the web requirements **into the ambient environment** (no venv), (3) writes two launcher scripts into `/usr/local/bin` or `~/.local/bin` that `exec` the absolute python path against the repo files. `uninstall.sh` removes those launchers only.

Requirements are fully pinned in the root file (`beautifulsoup4==4.12.3`, `requests==2.32.3`, `PySocks==1.7.1`, `nltk==3.9.1`, `textblob==0.18.0.post0`, `html5lib`, `certifi`, `charset-normalizer`, `click`, `idna`, `joblib`, `regex`, `soupsieve`, `termcolor`, `tqdm`, `urllib3`). The web file uses loose `>=` bounds, so the two can disagree. No `nltk.download()` call exists and no corpus is needed on the crawl path.

I did **not** run `install.sh` (per the method's "no install scripts" rule). What is verified is that the source imports and runs under Python 3.13 with `requests`, `bs4`, `html5lib`, `nltk`, `textblob`, `termcolor`, `PySocks`, `flask` installed, and that `python darkdump.py` from the repo root works end to end. Whether the launcher generation and PATH handling work on a clean system is **(unverified)**.

---

## Maintenance

- Single maintainer (Josh Schiavone), last content commit 2026-04-07 (README-only); the substantive engine work predates it.
- No test suite, no CI, no fixtures, no packaging metadata. Every engine selector is a hand-tuned guess that has silently decayed — exactly the failure that fixture-based tests would catch.
- 6 open issues, 336 forks, 1.8k stars: enough attention that breakage is likely to be reported, but there is no release/tag process visible (`git tag` empty after the one shallow commit; version is a hand-edited constant).
- The `headers/agents.py` UA list (Chrome 17–41, IE 8–10) is roughly a decade old and is itself a fingerprinting signal — a modern WAF may block these more readily than a current UA.

---

## Security limitations

1. **Abuse filtering is partial and fails open.** `AhmiaBlacklist.load()` swallows every exception and leaves the hash set empty, and `is_banned()` returns `False` when the set is empty (`darkdump.py:377-404`). A DNS hiccup or Ahmia outage silently disables CSAM filtering for the run. The live list was fetched successfully (HTTP 200, 60,564 32-hex entries, 2.0 MB), and the MD5-of-host logic matches Ahmia's documented scheme.
2. **Redirect wrappers bypass the blacklist.** Only hrefs whose `urlparse().hostname` ends in `.onion` are hashed. OnionLand `/r?s=…`, Excavator `/out/…`, and TorDex clearnet results are never checked. Since two of those adapters are broken anyway, the practical filter coverage is narrower than the README's "All results are automatically filtered… regardless of which engine is used".
3. **Engine hosts themselves appear on the blacklist.** `md5(tor66seweb…onion)`, `md5(3bbad7f…onion)` and `md5(2fd6cemt…onion)` are all present in the current Ahmia list (verified by hashing the hosts against the downloaded file). This is odd but mostly harmless because adapters exclude their own host; it does mean the blacklist is a blunt instrument and cannot be treated as "this site is illegal".
4. **Unfiltered engines serve illegal advertising.** The Excavator probe returned sponsored listings that openly advertised child sexual abuse material; TorDex and Tor66 are also "unfiltered" by design. A tool that prints titles/descriptions verbatim to a terminal (and a web UI) will surface that material regardless of intent. The confirmation prompt is a fig leaf, not a control.
5. **Query injection on Ahmia** (see Query handling): unencoded query in a URL string.
6. **Arbitrary outbound fetching.** Every result URL is fetched during `-s`/`--breach-deep` with no destination restrictions. Under the Tor proxy, `http://127.0.0.1` resolves at the exit node rather than the user's host, which limits local SSRF, but a result pointing at internal RFC1918 space or a cloud metadata address would still be requested if the proxy is off (and `-s` without `-p` aborts before this, so the risky combination is narrow).
7. **Output injection surface.** The image-gallery HTML is written with unescaped `<img src="{url}">`; opening the generated file executes whatever the target page supplied as an image URL. Low severity, local file.
8. **No auth on the web UI** (loopback-bound), and `/export` accepts arbitrary JSON to re-serve as an attachment. Not exploitable remotely, but it is an unnecessary reflector.
9. **Breach mode is an enumeration engine.** It systematically queries credential-leak terms for a target with only a 1.5 s delay; that is both a legal/ethical exposure and a way to get the exit node banned quickly.

---

## Working vs broken vs unverified

**Verified working (code read + live check):**

- Repo reachable; MIT license file present.
- Six engine entries in the registry with per-engine metadata; CLI `-e` choices match.
- Ahmia adapter end to end: nonce fetch, search, parse `<li class="result">`, output. CLI returned 3 real .onion results; web SSE streamed 3 results.
- Ahmia blacklist download and MD5 host check; live list 60,564 entries; caching TTL logic.
- Tor66 adapter: live onion page parsed into 3 results with real titles/descriptions.
- TorDex onion adapter: live onion page parsed into 3 results (55 anchors available).
- Not Evil and OnionLand and Excavator onion hosts answer HTTP 200 at their base (connectivity only).
- SOCKS5h proxy wiring works; `check.torproject.org` detection works both directions.
- ResultSaver JSON/CSV/TXT and the JSON envelope.
- Breach mode runs 16 queries, classifies, prints summary, writes JSON.
- Flask routes `/`, `/tor-status`, `/search` (SSE), `/export` respond as intended when the app is launched normally.

**Appears broken (dead/stale endpoints or selectors):**

- `tordex` clearnet URL `https://tordex.cc/search?query=` → 404; site is a WordPress marketing page with no search form.
- `onionland` parser expects `?l=` double-encoded URL; live site uses `/r?s=<base64>` → 0 results.
- `notevil` parser expects `li.result` and `q`/`phrase` params; live form uses `search` and `.custom-result-item` → 0 real results (ad link only).
- `excavator` parser expects `div.result` + direct `.onion` hrefs; live results are `/out/<base64>` links inside `div.mx-auto`, and the first probe path 302s to the homepage and is accepted as 200 → 0 results.
- Ahmia's configured `.onion` search URL is dead code (clearnet API used even with `-p`); the onion path itself 302s to `/`.
- `-p` without `-s`/`--breach` is rejected, contradicting two README examples.
- Web `/search` with non-numeric `amount` → HTTP 500.
- `install.sh` advertises port 5000; app binds 50001.

**Unverified claims / cannot confirm:**

- That `install.sh` and the generated launchers work on a clean Linux/macOS host (script not executed, per method).
- That Not Evil is "an Ahmia fork with partial content filtering" or that Ahmia is "Tor Project-endorsed since 2014" — these are docstring/README assertions, not verifiable from this repo.
- README's "All results are automatically filtered against Ahmia's public abuse blacklist regardless of which engine is used" — true only for direct `.onion` hrefs; false for redirect/clearnet results (so, overstated).
- README's implication that all six engines are usable — four return nothing usable in live testing.
- That breach-mode severity/category classification is meaningful — it is a substring heuristic and produced obvious false CRITICALs.
- Exact star/fork counts will drift; the numbers above are the API values on 2026-12-12.

---

## Lessons for Umbraseek

**Adopt**

1. **Registry-driven adapters are the right shape.** `SEARCH_ENGINES` with `filtered`/`tor_required`/`needs_nonce` metadata is a clean, inspectable design. Umbraseek should keep it and extend it with `health_status`, `last_verified`, `fixture`, and `parser_version`.
2. **Nonce/CSRF handling as a first-class concept.** The Ahmia hidden-input flow is a real-world requirement; model it as `needs_nonce` + a per-engine "prepare" hook rather than as an exception in one fetcher.
3. **`socks5h` is the correct choice** for `.onion`; resolve at the exit node. Do not depend on the Tor control port unless you actually use it.
4. **An abuse blocklist as one signal** (hash the onion host, fail *closed*, log when the list is stale or missing).
5. **Client-side escaping** is done right in darkdump's UI (`esc()` on every field). Keep that discipline in any Umbraseek web view.

**Avoid / harden**

6. **Never string-interpolate a raw query into a URL.** Build with `params={...}` or `quote()` uniformly; add a test with `&`, `#`, `%`, and a 4 KB string.
7. **Filter on the resolved destination, not the href.** Decode redirect wrappers (`/r?s=`, `/out/…`, `?l=`) before hashing the host, and re-apply the blocklist after redirect resolution. Fail closed for CSAM-filtering: if the list cannot be loaded, warn loudly and refuse unfiltered engines rather than proceeding.
8. **Health-check adapters, don't assume them.** darkdump's four broken engines are all "selectors silently changed" failures. Umbraseek needs captured-HTML fixtures per engine, a parser contract test, and a scheduled (or on-demand) canary that flags an adapter as stale instead of printing "No results".
9. **Passive verification, not aggressive scraping.** Darkdump fetches every result by default when `-s` is set, with no concurrency cap, no robots.txt handling, and a 20 s timeout. Umbraseek's "passive link verification" should default to HEAD/GET with a per-host rate limit, a global request budget, and a jittered delay.
10. **Persist provenance.** Store engine, query, fetch timestamp, HTTP status, final URL, response hash and (optionally) raw HTML. Then a selector fix can re-parse history instead of re-hitting the network — the single biggest thing darkdump cannot do.
11. **No duplicated business logic.** The same 16-query breach generator and severity classifier exist twice in darkdump (`darkdump.py` and `app.py`). Put core in one module; CLI and UI are thin adapters.
12. **Classification must be evidence-based.** A severity label should carry the matched pattern and its location (`{"severity":"CRITICAL","because":"combolist in title"}`), not a bare colour. Otherwise "config" makes any page CRITICAL, as happened in the live test.
13. **Fail loudly and with an exit code.** darkdump prints engine exceptions and returns 0. For automation, distinguish `no_results`, `engine_unavailable`, `tor_down`, `blocked`.
14. **Trim the dependency surface.** `nltk` and `textblob` are imported and pinned but the only functions that use them are dead. Umbraseek should not ship a multi-hundred-MB NLP stack for nothing; if keyword extraction is needed, use a small local implementation.
15. **Packaging and config.** `pyproject.toml`, optional `[web]` extra, a `--proxy`/`TOR_SOCKS` setting instead of a class constant, and a stated minimum Python version.
16. **Legal/ethical posture.** Unfiltered engines are not a feature to advertise casually; a confirmation prompt does not make printing illegal advertising safe. Umbraseek should consider an allowlist/denylist policy layer, redaction of clearly illegal ad text, and a documented `--unsafe` opt-in that is off by default.

**License note**

darkdump is MIT. If any of its code or parser logic is copied into Umbraseek, retain:

> "MIT License / Copyright (c) 2021 Josh Schiavone" — plus the full permission notice ("The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software."). Per-file headers also carry "Copyright (c) 2024 Josh Schiavone" (`headers/agents.py`) and "Copyright (c) 2026 Josh Schiavone" (`darkdump.py`, `banner/banner.py`). The software is provided "AS IS", without warranty of any kind.

---

### Evidence index

- `/tmp/umb-research/darkdump/darkdump.py` — engine registry (245-315), fetchers (495-901), scraper (903-958), blacklist (365-414), Tor check (348-362), crawl/proxy logic (960-1101), breach (1104-1498), argparse (1502-1643).
- `/tmp/umb-research/darkdump/darkdump-web/app.py` — import shim (19-47), SSE search (103-246), breach (249-458), export (461-531), bind `127.0.0.1:50001` (534-545).
- `/tmp/umb-research/darkdump/darkdump-web/templates/index.html` — `esc()` (379-384), card render (428-435).
- `/tmp/umb-research/darkdump/install.sh` — pip install (lines ~60-75), launchers, port-5000 message (133).
- `/tmp/umb-research/darkdump/headers/agents.py` — 183 UA strings.
- Live captures in `/tmp/umb-research/`: `ahmia_home.html` (nonce `b0d9eb=75e3fb`), `ahmia_s3.html` (100 results), `ahmia_bl.txt` (60,564 hashes), `tordex_onion.html`, `tordex_root.html`, `tor66.html`, `onionland.html`, `notevil2.html`, `ex__search_query_privacy.html`, `ex_q_follow.html`, `breach_run.log`, `out.json`.
- Parser replay harness: `/tmp/umb-tools/parse_test.py`; venv `/tmp/umb-tools/ddvenv`.
