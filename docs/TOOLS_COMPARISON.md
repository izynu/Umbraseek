# Tools comparison

How Umbraseek compares with the tools whose source was studied. Facts come from
the per-project notes in `docs/research/` and from direct testing during the
1.0.0 cycle. Cells marked (unverified) were not confirmed.

## Matrix

| Tool | Language | Maintained | Provider model | Tor handling | Storage | Interface | Verification | Export | License |
|---|---|---|---|---|---|---|---|---|---|
| OnionSearch | Python | stagnant | hardcoded engine dict | global socks proxy | none | CLI | none | CSV/TXT | none in tree |
| OnionSearcher | C# | abandoned (2017) | built-in crawler | Tor browser bundle | SQL Server | Windows GUI | crawler-only | DB | GPL-3.0 |
| darkdump | Python | active | six adapters | PySocks | none | CLI + Flask | link checks | JSON/TXT | MIT |
| OnionScan | Go | stale | single-site probe | Tor proxy | JSON | CLI | active probes | JSON | NOASSERTION |
| Onioff | Python | stale (2022) | single URL | Tor SOCKS | none | CLI | alive/dead | none | MIT |
| AIL Framework | Python | active | modular collectors | Tor proxy | Redis/Elasticsearch | web | analysis pipeline | mixed | AGPL-3.0 |
| docker-onion-nmap | Shell | abandoned | nmap | Docker + Tor | none | CLI | active scan | nmap | none in tree |
| **Umbraseek** | **Python** | **new** | **independent adapters** | **SOCKS with proxy DNS** | **SQLite** | **TUI + web** | **passive, classified** | **JSON/CSV/MD/HTML** | **MIT** |

## Strengths and weaknesses

### OnionSearch

**Strengths:** parallel scraping, simple model, recognises many historical
engines.

**Weaknesses:** the engine dictionary ages silently. Several hosts no longer
resolve, and several selectors no longer match. There is no health signal when a
parser breaks, so an empty result is indistinguishable from a dead engine.

**What Umbraseek adopts:** parallel provider querying. **What it avoids:** a
static engine list with no health. Each adapter here is individually tested and
reports unhealthy when its layout changes.

### OnionSearcher

**Strengths:** separates crawler, searcher and manager storage. A clean domain
model for its era.

**Weaknesses:** Windows-only, abandoned since 2017, and built around an engine
set that no longer exists.

**What Umbraseek adopts:** separation of crawl graph from query results. **What
it avoids:** coupling to a platform and to a fixed engine list.

### darkdump

**Strengths:** actively maintained, multiple adapters, and it filters results
against Ahmia's abuse blacklist. Its Flask UI demonstrates a reasonable live
progress pattern.

**Weaknesses:** several adapters return zero or only advertising links at the
snapshot because selectors drifted. Deep-scrape features go well beyond passive
research.

**What Umbraseek adopts:** ad filtering as a requirement, live progress as a
first-class feature. **What it avoids:** deep-scraping endpoints and breach
modes, which are outside a passive research scope.

### OnionScan

**Strengths:** thorough metadata collection with a clear report format.

**Weaknesses:** most checks are active probes against a single service. It is a
scanner, not a research tool.

**What Umbraseek adopts:** the passive metadata subset. **What it avoids:**
active scanning entirely. This boundary is deliberate and documented.

### Onioff

**Strengths:** a clean, small classification vocabulary for alive and dead
addresses.

**Weaknesses:** single-URL scope and stale since 2022.

**What Umbraseek adopts:** the classification vocabulary, extended with redirect
and rate-limit states. **What it avoids:** treating a single failed check as
proof a service is gone.

### AIL Framework

**Strengths:** production architecture with modular collectors, an event-driven
ingestion model and typed storage.

**Weaknesses:** heavy dependencies (Redis, Elasticsearch) and an analysis scope
far larger than topic discovery.

**What Umbraseek adopts:** the event-driven model, scaled down to dataclass
events over an asyncio queue. **What it avoids:** the operational weight.

### docker-onion-nmap

**Strengths:** a working recipe for proxying traffic through Tor inside a
container.

**Weaknesses:** it is an active network scanner.

**What Umbraseek adopts:** nothing at runtime. It is cited so the exclusion is
explicit, not implied.

## Capability gaps Umbraseek addresses

1. **A hierarchical interface.** Every studied CLI takes arguments and prints
   output. None offers a navigable application with consistent keys and
   contextual help.
2. **Auditable query generation.** No studied tool explains why a particular
   query was sent. Umbraseek records the rule behind every variation.
3. **Explainable ranking.** Existing tools either list results unfiltered or
   sort by an opaque score. Umbraseek shows every component.
4. **Honest provider health.** Existing tools have no per-provider state. Health
   here is an observation with a timestamp.
5. **Session persistence and resume.** Most tools write files. Umbraseek stores
   sessions, results and verification history so a run can be inspected,
   compared and resumed.
6. **Local-first privacy.** No studied tool offers a local dashboard over the
   same data as its CLI. Umbraseek shares one backend between both.
