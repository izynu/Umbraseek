# OnionSearcher (`.OnionSearcher`) — Source-Level Research

> Research target: `https://github.com/OnionSearcher/.OnionSearcher`
> Method: shallow clone (`git clone --depth 1`) into `/tmp/umb-research/onionsearcher`, full read of README, project files, C# source, Tor configs, and SQL schema; GitHub API metadata; one bounded `curl -m 15` to the project's clearnet-inaccessible `.onion` homepage.
> Research date: 2026-12-12. All file paths below are relative to the repo root unless absolute.

---

## Overview

**`.OnionSearcher` is not a meta-search tool and has no list of external search engines.** It is a self-contained **Tor hidden-service crawler + indexer + search engine**: worker roles crawl `.onion` pages through private Tor instances, persist extracted text into Microsoft SQL Server with a full-text index, and a web role serves a Google-style search UI over that local index. Grepping the entire tree for `google|bing|ahmia|torch|duckduckgo|searx|startpage|api\.` returned **no hits** (`grep -rniE ... --include=*.cs --include=*.sql --include=*.cshtml`). So for Umbraseek's "engine list" concern, this repo has **zero external engines** — its "sources" are the `.onion` sites it discovers by following links.

- **Language:** C# (~119,700 bytes, primary) + T-SQL/PLSQL (~29,500), with JavaScript, PowerShell, Batchfile, ASP. Confirmed via `GET /languages` → `{"C#":119712,"PLSQL":29474,"JavaScript":1346,"PowerShell":1150,"Batchfile":901,"ASP":117}`.
- **Platform:** .NET Framework 4.6.2, ASP.NET MVC 5.2.3, Azure Cloud Services (classic web + worker roles), SQL Server with full-text search.
- **License:** **GPL-3.0** (`LICENSE`, 35,141 bytes; GitHub API `license.spdx_id = "gpl-3.0"`). Copyleft — see *License & attribution* below.
- **Abandoned:** last commit `f643761` dated **2017-10-31**; `pushed_at = 2017-10-31T18:54:57Z`. Repo created 2017-06-16. **32 total commits**, single author. No tags, no releases. One open issue from 2018-01-08 ("regarding onion links"). Effectively unmaintained for ~9 years.

| Metadata | Value (source: GitHub REST API `/repos/OnionSearcher/.OnionSearcher`) |
|---|---|
| Stars / forks / watchers | 11 / 6 / 11 |
| Created / last pushed | 2017-06-16 / 2017-10-31 |
| Size | 169 KB (API `size`); 928 KB on-disk incl. `.git` |
| Open issues | 1 (since 2018-01-08) |
| Archived | `false` (but dead) |
| Default branch | `master` |

## Repository structure

```
.OnionSearcher/
├── README.md                      # feature list, TOFIX/TODO, build requirements
├── LICENSE                        # GPL-3.0 verbatim
├── OnionSearcher.sln              # 5 projects + external BetterHttpClient
├── CreateDataBase.sql             # base schema: tables, full-text catalog/stoplist
├── CreateDataBase.Crawler.sql     # crawler stored procs (enqueue/dequeue/guard)
├── CreateDataBase.Searcher.sql    # search procs (Search2, SearchTitle, …) + TrimTextSearch
├── CreateDataBase.Manager.sql     # ranking/purge/stat procs
├── CreateDataBase.Admin.sql       # SQL Agent jobs, logins, maintenance queries
├── WebSearcherCommon/             # shared lib: SQL, URI, Tor process, models
│   ├── RotManager.cs              # spawns/kills "rot.exe" (renamed tor)
│   ├── SqlManager.cs              # all DB access
│   ├── UriManager.cs              # .onion URL normalization/validation
│   ├── CommonRole.cs              # Azure role lifecycle base
│   ├── Model/{PageEntity,PageResultEntity,SearchResultEntity}.cs
│   └── ExpertBundle/Data/rotrc-defaults
├── WebSearcherWebRole/            # ASP.NET MVC 5 front-end
│   ├── Controllers/HomeController.cs
│   ├── Views/{Home,Shared}/*.cshtml
│   ├── WebRole.cs                 # launches 3 Tor instances to publish own .onion
│   ├── ExpertBundle/Data/rotrc{0,1,2}   # Tor configs WITH HiddenServiceDir
│   └── Web.config (connectionString="TBD")
├── WebSearcherWorkerRole/         # crawler
│   ├── WorkerRole.cs              # task pool of 40 crawlers
│   ├── CrawlerManager.cs          # fetch + HTML parse + extract
│   ├── ProxyManager.cs            # SOCKS client per Tor instance
│   └── ExpertBundle/Data/rotrc0..rotrc49   # 50 Tor configs, ports = "TBD00"…"TBD49"
├── AzureSearcherWebRole/          # Azure Cloud Service packaging (*.ccproj, *.csdef)
└── AzureSearcherWorkerRole/       # Azure Cloud Service packaging
```

`WebSearcherCommon/ExpertBundle/Rot/*` (rot.exe + DLLs), GeoIP files `Data/g`, `Data/g6`, and per-instance onion keys are **gitignored** (`.gitignore` lines 292–306) — the Tor binary is *not* in the repo.

## Architecture

Two-tier Azure Cloud Services deployment sharing one SQL Server database.

```
                  ┌─────────────────────────────────────────────┐
  Tor network ──► │ WorkerRole ×N (Standard_A1_v2, 3 instances) │
                  │  └─ 40 task slots, each:                    │
                  │      RotManager(i) → rot.exe rotrc{i}       │
                  │           SocksPort  → ProxyManager         │
                  │      → CrawleOneAsync(url)                  │
                  │        fetch → HtmlAgilityPack parse        │
                  │        → extract Title/Heading/InnerText    │
                  │        → extract <a> links (inner/outer)    │
                  │        → SqlManager MERGE Pages + enqueue   │
                  └──────────────────────┬──────────────────────┘
                                         │ SQL
                  ┌──────────────────────▼──────────────────────┐
                  │ SQL Server DB "websearcher-sql"             │
                  │  Pages + FULLTEXT INDEX (SearchCatalog)     │
                  │  CrawleRequest (priority queue)             │
                  │  HiddenServices / Mirrors / Links (ranking) │
                  │  SQL Agent jobs: rank, purge, stats         │
                  └──────────────────────▲──────────────────────┘
                                         │ SQL
                  ┌──────────────────────┴──────────────────────┐
                  │ WebRole (Standard_A2_v2) ASP.NET MVC 5       │
                  │  HomeController: q → stored proc → View      │
                  │  + 3 own Tor hidden services (rot 0,1,2)     │
                  └─────────────────────────────────────────────┘
```

Evidence paths:
- Crawl loop: `WebSearcherWorkerRole/WorkerRole.cs:42-71` (main loop), `:86-126` (`RunTask`, 40 slots, `maxCallPerTask=50`).
- Fetch/parse: `WebSearcherWorkerRole/CrawlerManager.cs:22-286`.
- SOCKS client: `WebSearcherWorkerRole/ProxyManager.cs:40-73`.
- Tor process: `WebSearcherCommon/RotManager.cs:83-113`.
- Search dispatch: `WebSearcherWebRole/Controllers/HomeController.cs:57-269`.
- Schema: `CreateDataBase.sql:5-246`.

Concurrency model is a fixed pool of `NbCrawlersPerInstance = 40` tasks; each task owns one Tor process (`RotManager(i)`), one SOCKS `HttpClient`, and one `SqlConnection`, and pulls URLs from a DB-backed priority queue until `MaxCallPerTask = 50` then recycles. GC/LargeObjectHeap compaction is forced every `GCFullCollectMin = 30` minutes (`WorkerRole.cs:63-70`). A scheduled `FullRestart.cmd` reboots the VM every 4h (worker) / 2 weeks (web) (`WebSearcherWorkerRole/FullRestart.cmd`, `WebSearcherWebRole/FullRestart.cmd`).

## Sources / engines (verified status)

There is **no engine/provider registry**. The "source" is the Tor network itself, seeded from user submissions and link-following. Component inventory with verification:

| Component | File / evidence | Verified working? |
|---|---|---|
| User-submitted URL intake | `HomeController.cs:277-315` (`Add()` → `CrawleRequestEnqueue(url)`) | Yes — code present |
| Link discovery (inner/outer `.onion` links) | `CrawlerManager.cs:206-259` | Yes — code present |
| Priority queue (DB) | `CreateDataBase.Crawler.sql:40-120` | Yes — procs present |
| HTML fetch over SOCKS | `ProxyManager.cs:42-58` | Yes — wired to `127.0.0.1:12345+i` |
| Text extraction (Title/Heading/H1-3/Body) | `CrawlerManager.cs:143-204` | Yes |
| Content-Type filter (html only) | `ProxyManager.cs:27-29, 59-72` | Yes — cancels non-`text/html` |
| Redirect following → re-enqueue | `CrawlerManager.cs:52-76` | Yes |
| Search index | `CreateDataBase.sql:153-161` + `CreateDataBase.Searcher.sql` | Yes — procs present |
| Ranking (page + hidden-service) | `CreateDataBase.Manager.sql:94-220` | Yes — procs present |
| Mirror detection | `CreateDataBase.Manager.sql:19-86` | Yes — proc present |

**No external engines are implemented** (0 grep hits). Any claim of "supports N engines" does not apply to this repo.

### Tor endpoint liveness

The one live check permitted was the project's own advertised homepage (README/About): `http://onicoyceokzquk4i.onion/`. Fetched from a clearnet host:
```
curl -s -m 15 -o /dev/null -w "http_code=%{http_code} exit=%{exitcode}\n" http://onicoyceokzquk4i.onion/
→ http_code=000 exit=6   (exit 6 = "Couldn't resolve host")
```
This is **expected** (`.onion` is not resolvable without Tor) and confirms only that the address is not a clearnet host — it does **not** prove the hidden service is alive or dead. Its liveness behind Tor is **unverified**.

## Query handling

Entry point `HomeController.Index()` (`WebSearcherWebRole/Controllers/HomeController.cs:57-269`).

1. `q` query string; empty → index page. `p` = 1-based page (default 1). `f=1` = group results by domain.
2. Split on spaces; drop tokens found in the SQL Server full-text **stoplist** (`GetStopWords`, `SqlManager.cs:225-241`; stopword list is a curated T-SQL list, `CreateDataBase.sql:7-127`). If any removed → warning banner.
3. **Query capped at 64 chars** (`if (q.Length > 64) q = q.Substring(0, 64)`, `:101-105`).
4. **Operator parsing only inspects `keywords[0]`** (the first token) via `Contains(':')`, then a chain of `StartsWith` checks (`:114-191`):

| Operator (first token only) | Dispatched proc | Notes |
|---|---|---|
| `site:<onion>` | `SearchSite` | resolves `HiddenService`, lists its pages |
| `cache:<url>` | `SearchCached` | returns stored `InnerText` of one URL |
| `intitle:` / `allintitle:` | `SearchTitle` | `FREETEXTTABLE(Pages, Title, …)` |
| `intext:` / `allintext:` | `SearchInnerText` | `FREETEXTTABLE(Pages, InnerText, …)` |
| `inurl:` / `allinurl:` | `SearchUrl` | substring match on URL |
| anything else / plain | `Search2` | combined Title+Heading+InnerText |

5. Ranking (`CreateDataBase.Searcher.sql:27-79`): `FREETEXTTABLE` on `(Title,Heading)` at weight 1.0 plus `InnerText` at weight 0.5, then `+ @FreeTextTable_Weighting(500) * Pages.Rank`. `Pages.Rank` is precomputed by `UpdatePageRankTask` (root-page boost, depth decay, crawl-error penalty; `CreateDataBase.Manager.sql:162-220`). 10 results/page; `OFFSET/FETCH` paging.

`sql.GetSearchResult` binds `@Keywords` as `NVarChar(64)` (`SqlManager.cs:99`), so the DB truncation matches the controller cap.

## Tor integration

- **Process model:** `RotManager` launches `ExpertBundle\Rot\rot.exe` — a renamed Tor binary — with `-f ExpertBundle\Data\rotrc{i} --defaults-torrc ExpertBundle\Data\rotrc-defaults` (`RotManager.cs:98-99`). One process per crawler slot; web role launches 3 (indices 0–2) to publish its own hidden service(s) (`WebSearcherWebRole/WebRole.cs:33-40`).
- **SOCKS wiring:** `ProxyManager` builds `HttpClient(new Proxy("127.0.0.1", RotManager.Rotrc0Port + i, ProxyTypeEnum.Socks))` where `Rotrc0Port = 12345` (`ProxyManager.cs:42`, `RotManager.cs:14`). So slot `i` expects a SOCKS listener on `12345+i`.
- **Per-instance Tor config:** `ExpertBundle/Data/rotrc0..rotrc49` (50 files in worker, 3 in web). Each sets `SocksPort`, `ControlPort`, `DataDirectory ./ExpertBundle/Data/{i}`, isolation flag `KeepAliveIsolateSOCKSAuth`. Web-role configs additionally declare `HiddenServiceDir`/`HiddenServicePort 80 PRIVATEIP:TBD`.
- **No circuit rotation:** `ControlPort` is configured in every `rotrc*` but **never used** — grepping `.cs` for `ControlPort|NEWNYM|signal` returns nothing. Isolation is only via distinct SocksPort per slot.
- **TLS validation disabled:** `ValidateServerCertificateSocksProxy = false` (`ProxyManager.cs:48`).
- **Missing binary:** `rot.exe` and its DLLs are gitignored; user must download the Tor Expert Bundle (README "Contributing").
- **⚠️ Tor configs are unsubstituted placeholders:** literally `SocksPort TBD00`, `ControlPort TBD00` (`WebSearcherWorkerRole/ExpertBundle/Data/rotrc0`), `SocksPort TBD0`…`TBD49`. Grepping all source for any code that rewrites `TBD` → port found **nothing**. Tor cannot parse `TBD00` as a port, so out-of-the-box the crawler **cannot start Tor** without manually editing 50 files. This is a genuine reproducibility break.

## Storage

SQL Server database **`websearcher-sql`** (hardcoded in SQL Agent jobs). Schema in `CreateDataBase.sql`:

| Table | Purpose | Key columns |
|---|---|---|
| `Pages` | crawled documents + full-text index | `Url` PK, `HiddenService`, `Title`, `Heading`, `InnerText NVARCHAR(MAX)`, `Rank`, `CrawleError` |
| `HiddenServices` | per-service aggregate rank | `HiddenService` PK, `IndexedPages`, `Rank` |
| `HiddenServiceMirrors` | alias → main service mapping | `HiddenService`, `HiddenServiceMain` |
| `HiddenServiceLinks` | link graph (service → service) | `HiddenService`, `HiddenServiceTarget` |
| `CrawleRequest` | crawl priority queue | `Url` PK, `Priority TINYINT`, `ExpireDate` |
| `BannedUrl` / `BannedUrlQuery` | denylist (URL LIKE patterns / bad query params) | — |
| `ContactMessages` | user messages | — |
| `DbRowStats` | periodic size/stat snapshots | — |

- Full-text: `CREATE FULLTEXT CATALOG SearchCatalog WITH ACCENT_SENSITIVITY=OFF` + `CREATE FULLTEXT INDEX ON Pages (Title, Heading, InnerText)` (`CreateDataBase.sql:5,153-161`).
- Limits in code: `MaxSqlHd=37` (2-char-prefix v2 onion + host), `MaxSqlIndex=450`, `MaxSqlText=1 MiB` (`SqlManager.cs:20-22`).
- Ranking + purge run as **SQL Agent jobs** (`CreateDataBase.Admin.sql`: `ManagerTaskFast` every 15 min, `ManagerTaskLong` — SelfPing, MirrorsDetectTask, PagesPurgeTask, CrawleRequest purge, DbRowStats).
- **Schema bug:** `BannedUrlQuery` defines column `Query`, but its PK is declared on `UrlLike` — a column that does not exist in that table (`CreateDataBase.sql:172-179`). This DDL fails as written.
- SQL scripts are **Windows-1252 encoded**, not UTF-8 (the reader warned; stoplist lines contain non-UTF-8 bytes at `CreateDataBase.sql:9-15`).

## Interface

ASP.NET MVC 5 (Razor) web UI, Bootstrap 3.3.7 + jQuery 3.2.1, bundled to `/r.js` + `/r.css` via gulp (`WebSearcherWebRole/gulpfile.js`); in Release the CSS is inlined on the fast index page (`_Layout.cshtml` head).

- Views: `Views/Home/{Index,Result,Add,Contact,About,Error}.cshtml` + `Views/Shared/_Layout.cshtml`.
- Screens toggled client-side by a `move()` JS function; the search itself is a plain `GET /?q=…` form, so basic search works without JS. However the nav and the advanced-operator help links use JS (`document.write`) — so "no-script friendly" is only partially true.
- Routes: single route `{action}` → `HomeController` (`App_Start/RouteConfig.cs`).
- `robots.txt` disallows `/?*` (keeps search-result pages out of the crawl).
- Redirect endpoints: `/?url=<target>` issues `Redirect(q)`; `Add()` and `Contact()` handle POST forms.
- Output cache: 7 days in Release, 5 s in Debug (`HomeController.cs:14-18`).

## Installation

Requirements (README "Contributing"): **Visual Studio 2017** with ASP.NET/Azure/Data modules, a **SQL Server** instance, the **Tor Expert Bundle** copied into `WebSearcherCommon\ExpertBundle`, and the sibling **BetterHttpClient** repo checked out to `..\BetterHttpClient`.

Reconstruction steps implied by the code:
1. Run `CreateDataBase.sql`, then `.Crawler/.Searcher/.Manager`, then `.Admin` (logins `sqlManager/sqlReader/sqlWriter`, Agent jobs) against a SQL Server.
2. Put `rot.exe` + DLLs in `WebSearcherCommon/ExpertBundle/Rot/`, GeoIP in `.../Data/g`,`g6`.
3. **Manually replace every `TBD`** in `rotrc0..rotrc49` (worker) and `rotrc0..2` (web) with real ports, and `PRIVATEIP:TBD` with the VM's private IP.
4. Set `connectionString="TBD"` in `WebSearcherWebRole/Web.config:88` and `WebSearcherWorkerRole/app.config:21`.
5. Publish to Azure Cloud Services (classic) — or adapt, since classic Cloud Services are retired by Microsoft.

`BetterHttpClient` is external: `https://github.com/OnionSearcher/BetterHttpClient` (last push 2017-10-31, 1 star, C#, reachable HTTP 200). It is referenced by the solution (`OnionSearcher.sln`, project GUID `{FBC5F420-…}`).

The provided `TBD` placeholders plus the gitignored Tor binary mean **the repo does not build-and-run as-is** — it is a template, not a deployable release.

## Maintenance

- **Abandoned.** 32 commits total, all by `Onion Searcher <OnionSearcher@users.noreply.github.com>`, last 2017-10-31. No releases, no tags, no CI config.
- One open issue since 2018-01-08 asking whether it discovers new onions or requires manual submission — never answered.
- README's own TOFIX/TODO lists admit poor result/ranking quality, UTF-16 display bugs, SSL errors, URL-reencoding breakage, and wishlist items (Elasticsearch, .NET Core 2, Bootstrap 4) never done.
- The single commit message ("… improved managment of url vulnerability scanner") references a **URL vulnerability scanner** — I searched all `.cs`/`.sql` and found **no scanner implementation in this repo** (only the generic word "scan" in `CrawleRequest` comments). That feature is either in another repo or was never committed here → **unverified**.

## Security limitations

| Issue | Location | Notes |
|---|---|---|
| **Open redirect** | `HomeController.cs:243-248` (`return Redirect(q)` on `?url=`) | Unvalidated redirect to any scheme/host; phishing/SSRF-ish leverage. |
| **DOM XSS via search-term highlighting** | `Views/Home/Result.cshtml:101-107` | Reads `#qNotIndex` value, then writes `"<b …>" + keywords[i] + "</b>"` into `innerHTML` without escaping the keyword → injected HTML in `?q=` executes. (Reflected DOM XSS; needs a live confirmation to rule out browser-side sanitization — **plausible**.) |
| **SQL built by string concatenation** | `SqlManager.cs:377` (`string.Join("' UNION SELECT @f,'", page.OuterHdLinks)`) | Molds a `UNION SELECT` literal into a MERGE source; only lightly guarded by `hd.Length <= 37` and a forbidden-char blacklist (`CrawlerManager.cs:227`). Fragile; injection would require control of an onion hostname string. |
| **TLS certificate validation disabled** | `ProxyManager.cs:48` `ValidateServerCertificateSocksProxy = false` | MitM/host-spoofing of crawled content; content integrity not guaranteed. |
| **No circuit isolation per request** | `ControlPort` unused | All requests per slot share one circuit for the process lifetime; fingerprintable and reduces anonymity. |
| **No authentication on any endpoint** | Web role config/controllers | Expected for a public search engine, but the `Contact` and `Add` endpoints are unauthenticated write paths (abuse/DoS surface, mitigated only by length caps). |
| **Hardcoded internal onion addresses** | `Global.asax.cs:64-72`, `Admin.sql` SelfPing | Reveals the project's own v2 onion aliases; also locks rotation logic to specific addresses. |
| **PII-ish retention** | `Pages.InnerText` stores full page text up to 1 MiB | A crawler-side archive by design — relevant precedent for Umbraseek's research DB retention policy. |

## Working vs broken vs unverified

**Verified working (in code):**
- Crawler pipeline: HTML fetch → HtmlAgilityPack parse → extract Title/H1-3/Body → link extraction → `MERGE` into `Pages` → enqueue links (`CrawlerManager.cs`, `SqlManager.cs:340-424`).
- DB-backed priority queue with `ExpireDate` TTLs (`CreateDataBase.Crawler.sql:40-120`).
- Full-text search procs `Search2/SearchTitle/SearchInnerText/SearchUrl/SearchSite/SearchCached` and `TrimTextSearch` (`CreateDataBase.Searcher.sql`).
- Ranking procs (page & hidden-service) + mirror detection (`CreateDataBase.Manager.sql`).
- SOCKS client wired to `127.0.0.1:12345+i` (`ProxyManager.cs:42`).
- Tor process spawn loop, start-detection via "Tor has successfully opened a circuit" (`RotManager.cs:63,115-122`).
- Operator parsing for `site:`, `cache:`, `intitle:`, `intext:`, `inurl:` (`HomeController.cs:114-191`).
- Pagination math and result formatting (`HomeController.cs:196-233`, `SqlManager.cs:46-90`).
- Partial no-script operation (GET search form).

**Appears broken / dead:**
- **`TBD` placeholders in all 50+ `rotrc*` Tor configs and both `connectionString`s** — no substitution code exists; Tor port parse would fail; connections impossible without manual edit.
- **v2-only onion validation** — `IsTorUri` requires `DnsSafeHost.Length == 22` (`UriManager.cs:101-106`), i.e. 16-char v2 label + `.onion`. v3 addresses (56-char label) are **rejected**. Tor removed v2 onion support in 2021, so the address model is obsolete. No v3/`56`/`ed25519` handling anywhere (grep: 0 hits).
- **BannedUrlQuery PK on non-existent column** `UrlLike` (`CreateDataBase.sql:178`) — DDL will error.
- **Heading/Title assignment bug** — `if (page.Heading.Length > MaxSqlIndex) page.Title = page.Heading.Substring(...)` assigns to `Title` instead of `Heading` (`SqlManager.cs:347`).
- **Fragment-strip off-by-one** — `absoluteHref.Substring(0, iPos - 1)` drops one char before `#` (`UriManager.cs:65`).
- **ControlPort configured but never used** — no `NEWNYM`/circuit rotation.
- **Tor binary + GeoIP files missing from repo** (gitignored).
- Azure **Cloud Services (classic)** target is retired by Microsoft.

**Unverified claims:**
- README "Advanced search function: cache: site: intitle: intext: inurl:" — the operator *parsing* exists, but end-to-end result correctness depends on a populated DB and cannot be checked without running a full stack. Marked unverified at the *behavioral* level (code path exists).
- "url vulnerability scanner" (last commit message) — no implementation found; unverified.
- "anonymous / no trackers / ads free" — plausible by inspection (no analytics, no cookies set), but not independently audited; unverified.
- Whether the public hidden service is still online — unverified (`.onion` unreachable from clearnet by definition).
- Result/ranking quality — cannot verify without live data.

## License & attribution (verbatim)

The repo `LICENSE` is the **GNU General Public License, Version 3, 29 June 2007** (full verbatim text copied in the file; file begins):
> ```
>                     GNU GENERAL PUBLIC LICENSE
>                        Version 3, 29 June 2007
>
>  Copyright (C) 2007 Free Software Foundation, Inc. <http://fsf.org/>
>  Everyone is permitted to copy and distribute verbatim copies
>  of this license document, but changing it is not allowed.
> ```

`AssemblyInfoGlobal.cs` states `AssemblyCopyright("Copyright ©  2017")`, product `WebSearcher`, version `1.0.15.*`. **No per-author attribution line is present beyond the GPL notice.** GPLv3 §5 (Conveying Modified Source Versions) applies verbatim to any derivative:
> ```
>   5. Conveying Modified Source Versions.
>
>   You may convey a work based on the Program, or the modifications to
> produce it from the Program, in the form of source code under the
> terms of section 4, provided that you also meet all of these conditions:
>
>     a) The work must carry prominent notices stating that you modified
>     it, and giving a relevant date.
>
>     b) The work must carry prominent notices stating that it is
>     released under this License and any conditions added under section
>     7.  This requirement modifies the requirement in section 4 to
>     "keep intact all notices".
>
>     c) You must license the entire work, as a whole, under this
>     License to anyone who comes into possession of a copy.  This
>     License will therefore apply, along with any applicable section 7
>     additional terms, to the whole of the work, and all its parts,
>     regardless of how they are packaged.  This License gives no
>     permission to license the work in any other way, but it does not
>     invalidate such permission if you have separately received it.
>
>     d) If the work has interactive user interfaces, each must display
>     Appropriate Legal Notices; however, if the Program has interactive
>     interfaces that do not display Appropriate Legal Notices, your
>     work need not make them do so.
> ```
**Implication for Umbraseek:** copying any code from this repo taints the derivative under GPL-3.0 (whole-work copyleft). If Umbraseek is to use a permissive license, do **not** copy source — reimplement concepts independently.

## Lessons for Umbraseek

Umbraseek is a *Python OSINT tool* for *topic-based search*, *passive link verification*, and a *local research DB*. This repo is the inverse (heavyweight self-hosted crawl+index), so most lessons are cautionary:

1. **Do not self-host a crawl+index stack to "verify" links.** OnionSearcher needed Azure worker roles, 40 Tor processes/instance, SQL Server full-text, and SQL Agent jobs just to index. Umbraseek's passive verification should make *bounded* HEAD/GET probes (or reuse cached evidence), never a crawler fleet.
2. **Never ship `TBD` placeholders.** The single biggest reason this repo is unrunnable is unsubstituted `TBD` ports/connection strings. Umbraseek needs a working example config plus a `umbraseek self-check` that fails loudly on unresolved values.
3. **Support v3 onions from day one.** `IsTorUri`'s hard `Length == 22` check (v2-only) makes the whole tool obsolete today. Parse `.onion` generically: accept 56-char v3 (base32) labels; treat 16-char v2 as legacy/unsupported.
4. **SQLite FTS5 for a local research DB, not SQL Server.** The repo's value is all in SQL Server FREETEXTTABLE + Agent jobs — a non-portable, ops-heavy choice. For a desktop/local Python tool, SQLite FTS5 gives the same full-text search with zero infra. Mirror their good idea: a *stoplist*, a *banned-query* table, and a *retention/purge* task.
5. **Tokenize operators across the whole query, not just token[0].** OnionSearcher only recognizes `site:`/`intitle:`/etc. if the **first** word contains `:`. A real query parser should detect operators anywhere and compose filters.
6. **Treat user-supplied URLs as hostile.** `return Redirect(q)` (`HomeController.cs:247`) is a straight open redirect. Umbraseek must validate scheme + host (allow `http/https`, and for onion only valid `.onion` hosts) before any redirect or fetch, to avoid SSRF and open-redirect classes.
7. **Scope TLS relaxation, don't disable it globally.** `ValidateServerCertificateSocksProxy=false` weakens all crawled content. If verifying self-signed `.onion` certs, pin to the specific host and record the cert, rather than blanket-disabling validation.
8. **Isolate Tor circuits per request and record the exit.** `ControlPort` was configured but unused — no `NEWNYM`. Umbraseek should use `IsolateSOCKSAuth`/per-request SOCKS auth or `NEWNYM` between probes, and log which circuit served each verification (provenance for the research DB).
9. **Check Content-Type / size *before* downloading.** The repo's `ProxyManager` inspects `Content-Type` during download and cancels non-HTML (`ProxyManager.cs:27-29`) — a good pattern. Umbraseek should `HEAD` first, cap response size, and refuse non-text.
10. **Provenance and freshness are first-class.** OnionSearcher stores `FirstCrawle`, `LastCrawle`, `CrawleError`, `RankDate` per page and shows "Online N hours ago" — exactly the fields a *passive verification* research DB needs to state *when* and *how* a link was last confirmed. Copy the data model, not the crawler.
11. **Model the address/path splitting explicitly.** `GetHiddenService`/`IsHiddenService` split at `IndexOf('/', 29)` — a hack that only works for 16-char v2 hosts. Umbraseek should parse onion hosts with a proper URL parser that works for v2 and v3.
12. **Accept abandonment risk in old OSINT tools.** This repo's engines/address model dead-ended with no migration. Umbraseek should keep network assumptions (address formats, Tor behavior) in one adapter layer so a future v4-ish change is a one-file edit.
