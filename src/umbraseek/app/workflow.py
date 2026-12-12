"""Research workflows.

These functions are the product's business logic. The TUI, the CLI and the web
dashboard all call them; none of them re-implements search.

The full workflow is:
  generate variations -> federated search -> normalize -> deduplicate ->
  validate addresses -> passive availability checks -> extract metadata ->
  score relevance -> categorize -> persist -> summarize

Every stage reports through the Job object so any subscriber sees real
progress.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse, urlunparse

import httpx

from ..config.settings import Settings
from ..database.db import Database
from ..jobs.manager import EventKind, Job, JobEvent
from ..providers.base import BaseProvider, ProviderError, SearchHit
from ..providers.registry import provider_metadata
from ..topic_intelligence.engine import TopicEngine, normalize
from ..topic_intelligence.lexicon import STOPWORDS as _STOPWORDS
from ..tor.manager import TorManager, TorStatus
from ..verification.verifier import Verifier, VerifyState
from ..verification.onion import validate as validate_onion
from ..core.http import ClearnetOnlyError, build_client


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------

_TRACKING_PARAMS = re.compile(
    r"^(utm_|fbclid|gclid|ref|ref_|source|mc_cid|mc_eid|_ga|yclid|srsltid)", re.IGNORECASE
)


def normalize_url(url: str) -> str:
    """Canonical form used for deduplication.

    Differences we deliberately collapse: case in scheme and host, default
    ports, fragments, and common tracking parameters. Query parameters that may
    address content are preserved.
    """
    url = url.strip()
    if not url:
        return ""
    if not url.lower().startswith(("http://", "https://")):
        url = "http://" + url
    try:
        parsed = urlparse(url)
    except ValueError:
        return url
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        host = f"{host}:{port}"
    path = parsed.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    query_pairs = []
    if parsed.query:
        for pair in parsed.query.split("&"):
            if not pair:
                continue
            key = pair.split("=", 1)[0]
            if _TRACKING_PARAMS.match(key):
                continue
            query_pairs.append(pair)
    query = "&".join(query_pairs)
    return urlunparse((scheme, host, path, "", query, ""))


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


# ---------------------------------------------------------------------------
# Relevance
# ---------------------------------------------------------------------------

@dataclass
class RelevanceBreakdown:
    title_match: float = 0.0
    description_match: float = 0.0
    url_match: float = 0.0
    topic_coverage: float = 0.0
    provider_weight: float = 0.0
    metadata_bonus: float = 0.0
    duplicate_penalty: float = 0.0
    total: float = 0.0
    explanation: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "title_match": round(self.title_match, 3),
            "description_match": round(self.description_match, 3),
            "url_match": round(self.url_match, 3),
            "topic_coverage": round(self.topic_coverage, 3),
            "provider_weight": round(self.provider_weight, 3),
            "metadata_bonus": round(self.metadata_bonus, 3),
            "duplicate_penalty": round(self.duplicate_penalty, 3),
            "total": round(self.total, 3),
            "explanation": self.explanation,
        }


PROVIDER_WEIGHTS = {
    # Directory-style sources match against titles only, so a hit from them is
    # weaker evidence than a full-text index hit.
    "ahmia": 1.0,
    "tor66": 0.8,
    "onionland": 0.9,
}


def _term_present(term: str, text: str) -> bool:
    if not text:
        return False
    if " " in term:
        return term in text
    # Word-bounded so 'art' does not match 'chart' and 'tor' does not match
    # 'restoration'.
    return re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text) is not None


def score_relevance(topic: str, title: str, description: str, url: str,
                    provider: str, *, duplicate_count: int = 0) -> RelevanceBreakdown:
    """Explainable lexical relevance.

    Deliberately not a trust score: it says how well the page text matches the
    research topic, and every component is shown to the user.

    The total is coverage-weighted rather than additive, then raised to a
    power. A page that matches one word of a two word topic therefore lands
    around a third of a full match, instead of scoring near a perfect one.
    """
    b = RelevanceBreakdown()
    terms = [t for t in normalize(topic).split() if len(t) > 2 and t not in _STOPWORDS]
    if not terms:
        terms = [normalize(topic)] if topic.strip() else []
    if not terms:
        b.explanation.append("topic has no scoreable terms")
        return b
    title_l = normalize(title)
    desc_l = normalize(description)
    url_l = normalize(url)

    def coverage(text: str) -> float:
        return sum(1 for t in terms if _term_present(t, text)) / len(terms)

    title_cov = coverage(title_l)
    desc_cov = coverage(desc_l)
    url_cov = coverage(url_l)
    combined = coverage(f"{title_l} {desc_l}")

    weighted = 0.55 * title_cov + 0.25 * desc_cov + 0.20 * combined
    # Exponent below 1 for the raw score would reward partials; above 1 makes
    # coverage matter disproportionately, which is what a topic search wants.
    base = 95.0 * (weighted ** 1.6)

    b.title_match = round(100 * (0.55 * title_cov) ** 1.6, 2)
    b.description_match = round(100 * (0.25 * desc_cov) ** 1.6, 2)
    b.topic_coverage = round(100 * (0.20 * combined) ** 1.6, 2)
    b.url_match = round(5.0 * url_cov, 2)
    b.provider_weight = round(5.0 * (PROVIDER_WEIGHTS.get(provider, 0.7) - 0.5), 2)
    b.metadata_bonus = 2.0 if (title and description) else 0.0
    b.duplicate_penalty = -6.0 * min(duplicate_count, 3)

    b.total = max(0.0, min(100.0, base + b.url_match + b.provider_weight
                         + b.metadata_bonus + b.duplicate_penalty))

    matched = [t for t in terms if _term_present(t, f"{title_l} {desc_l}")]
    missing = [t for t in terms if t not in matched]
    if matched:
        b.explanation.append(f"page text matches {len(matched)} of {len(terms)} topic terms")
    if missing:
        b.explanation.append("topic terms not found on the page: " + ", ".join(missing))
    if not title_cov and not desc_cov:
        b.explanation.append("match comes from the index only; the page itself did not repeat the terms")
    b.explanation.append(f"source weight {PROVIDER_WEIGHTS.get(provider, 0.7):.2f}")
    if duplicate_count:
        b.explanation.append(f"penalised for {duplicate_count} other entries on the same host")
    return b


def categorize(score: float, onion_ok: bool, verified: str | None) -> str:
    if verified == VerifyState.ADDRESS_INVALID.value or verified == VerifyState.CHECKSUM_FAILURE.value:
        return "invalid_address"
    if verified == VerifyState.SKIPPED.value:
        return "unverified"
    if score >= 70:
        return "high_relevance"
    if score >= 40:
        return "relevant"
    if score >= 15:
        return "peripheral"
    return "low_relevance"


# ---------------------------------------------------------------------------
# Workflow
# ---------------------------------------------------------------------------

@dataclass
class WorkflowOptions:
    topic: str
    variations: list[str] = field(default_factory=list)
    providers: list[str] = field(default_factory=list)
    per_provider_limit: int = 20
    max_concurrency: int = 4
    verify: bool = True
    verify_concurrency: int = 5
    follow_redirects: bool = False
    limit_verifications: int = 200
    generate_variations: bool = False
    style: str = "balanced"
    excluded: list[str] = field(default_factory=list)
    language: str = "en"


@dataclass
class WorkflowResult:
    session_id: str
    topic: str
    variations: list[str]
    providers_used: list[str]
    results: list[dict] = field(default_factory=list)
    provider_stats: dict[str, dict] = field(default_factory=dict)
    verification_counts: dict[str, int] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)
    report_paths: dict[str, str] = field(default_factory=dict)


class ResearchRunner:
    def __init__(self, settings: Settings, db: Database, engine: TopicEngine | None = None,
                 tor_status: TorStatus | None = None):
        self.settings = settings
        self.db = db
        self.engine = engine or TopicEngine()
        self.tor_status = tor_status

    def _client(self) -> httpx.AsyncClient:
        return build_client(self.settings, self.tor_status)

    async def run(self, job: Job, options: WorkflowOptions) -> WorkflowResult:
        session_id = job.id
        result = WorkflowResult(session_id=session_id, topic=options.topic,
                                variations=list(options.variations), providers_used=[])
        self._run_client = self._client()
        try:
            return await self._run_stages(job, options, session_id, result)
        except BaseException as exc:
            # A session must never be left marked running. Whatever happened,
            # record it against the session so the UI shows the truth.
            status = "cancelled" if exc.__class__.__name__ == "JobCancelled" else "failed"
            try:
                self.db.update_session(
                    session_id, status=status, finished_at=time.time(),
                    error="" if status == "cancelled" else f"{exc.__class__.__name__}: {exc}",
                    stats_json={"counts": self.db.result_counts(session_id),
                                "aborted_in_stage": job.current_stage},
                )
            except Exception:
                pass
            raise
        finally:
            await self._run_client.aclose()

    async def _run_stages(self, job: Job, options: WorkflowOptions, session_id: str,
                          result: "WorkflowResult") -> "WorkflowResult":
        with job.stage("prepare", "Preparing session"):
            variations = options.variations
            if options.generate_variations or not variations:
                ctx = self.engine.generate(
                    options.topic, language=options.language, excluded=options.excluded,
                    include_questions=False, style=options.style,
                    max_variations=self.settings.search.default_variation_limit,
                )
                variations = ctx.selected_texts
                topic_id = self.db.upsert_topic(options.topic, options.language)
                self.db.save_variations(topic_id, [v.as_dict() for v in ctx.variations])
            if not variations:
                variations = [options.topic]
            result.variations = variations
            if not options.providers:
                options.providers = self._default_providers()
            result.providers_used = list(options.providers)
            self.db.create_session(
                session_id, kind="search_scan", topic=options.topic, mode="full",
                providers=list(options.providers), variations=list(variations),
                config={
                    "per_provider_limit": options.per_provider_limit,
                    "verify": options.verify,
                    "max_concurrency": options.max_concurrency,
                },
            )
            job.log(f"{len(variations)} queries across {len(options.providers)} providers")

        hits: list[SearchHit] = []
        with job.stage("search", "Federated search"):
            hits = await self._search(job, options, variations)

        unique_hits: list[SearchHit] = []
        with job.stage("deduplicate", "Normalize and deduplicate"):
            unique_hits = self._dedupe(job, hits)

        verify_map: dict[str, object] = {}
        if options.verify:
            with job.stage("validate", "Validate addresses"):
                for hit in unique_hits:
                    check = validate_onion(hit.url)
                    if ".onion" in hit.host:
                        if check.is_valid:
                            job.bump("addresses_valid")
                        elif check.status.value not in ("not_onion",):
                            job.bump("addresses_invalid")
            with job.stage("verify", "Check availability"):
                verify_map = await self._verify(job, unique_hits, options)

        with job.stage("persist", "Store findings"):
            self._persist(job, session_id, options, unique_hits, verify_map)

        with job.stage("summarize", "Summarize"):
            result.counts = self.db.result_counts(session_id)
            result.verification_counts = self.db.verification_counts(session_id)
            result.provider_stats = dict(job.providers)
            result.results = self.db.results_for_session(session_id)
        self.db.update_session(
            session_id, status="completed", finished_at=time.time(),
            stats_json={
                "counts": result.counts,
                "verification": result.verification_counts,
                "providers": {k: {kk: vv for kk, vv in v.items() if kk != "errors"}
                              for k, v in job.providers.items()},
            },
        )
        return result

    # ---- pieces ---------------------------------------------------------
    def _default_providers(self) -> list[str]:
        states = {p["name"]: p for p in self.db.providers()}
        enabled = [name for name in self.settings.enabled_providers if states.get(name, {}).get("enabled", True)]
        if enabled:
            return enabled
        return [meta["name"] for meta in provider_metadata() if not meta["requires_tor"] or (self.tor_status and self.tor_status.usable)]

    async def _search(self, job: Job, options: WorkflowOptions, variations: list[str]) -> list[SearchHit]:
        from ..providers.registry import build

        results: list[SearchHit] = []
        semaphore = asyncio.Semaphore(max(1, options.max_concurrency))
        client = self._run_client

        for name in options.providers:
            job.providers[name] = {"status": "pending", "hits": 0, "errors": []}

        async def run_provider(name: str) -> None:
            provider: BaseProvider | None = None
            try:
                provider = build(
                    name, client=client,
                    min_interval=self.settings.search.per_provider_min_interval,
                    timeout=self.settings.search.provider_timeout,
                )
            except KeyError:
                job.providers[name] = {"status": "unknown", "hits": 0, "errors": ["provider not registered"]}
                job.log(f"provider '{name}' is not registered", level="error")
                self.db.set_provider_state(name, health="unavailable", failure_reason="not registered")
                return
            except Exception as exc:
                job.providers[name] = {"status": "error", "hits": 0, "errors": [str(exc)]}
                job.log(f"provider '{name}' failed to initialize: {exc}", level="error")
                return

            if provider.meta.requires_tor and not (self.tor_status and self.tor_status.usable):
                job.providers[name] = {"status": "unavailable", "hits": 0,
                                       "errors": ["requires Tor, which is not available"]}
                job.log(f"skipping '{name}': requires Tor and no connection is available", level="warning")
                self.db.set_provider_state(name, health="unavailable",
                                           failure_reason="Tor connection unavailable")
                return

            job.providers[name]["status"] = "running"
            for variation in variations:
                job.check_cancelled()
                async with semaphore:
                    try:
                        hits = await provider.run_search(
                            variation, limit=options.per_provider_limit,
                            retries=self.settings.search.provider_retries,
                        )
                        job.bump("queries_sent")
                        job.bump("results_found", len(hits))
                        results.extend(hits)
                        job.providers[name]["hits"] = job.providers[name].get("hits", 0) + len(hits)
                        job.emit(JobEvent(
                            EventKind.RESULT_FOUND, job.id, stage="search",
                            message=f"{name}: {len(hits)} results for '{variation[:50]}'",
                            data={"provider": name, "query": variation, "hits": len(hits)},
                        ))
                    except ProviderError as exc:
                        job.providers[name]["errors"].append(str(exc))
                        job.log(f"{name}: {exc}", level="warning")
                        self.db.set_provider_state(name, health="degraded", failure_reason=str(exc)[:300])
                        break
            status = "done" if not job.providers[name].get("errors") else "degraded"
            job.providers[name]["status"] = status
            if status == "done":
                self.db.set_provider_state(name, success=True, failure_reason="")

        tasks = [asyncio.create_task(run_provider(name)) for name in options.providers]
        await asyncio.gather(*tasks)
        return results

    def _dedupe(self, job: Job, hits: list[SearchHit]) -> list[SearchHit]:
        seen: dict[str, SearchHit] = {}
        per_host: dict[str, int] = {}
        for hit in hits:
            key = normalize_url(hit.url)
            if not key:
                continue
            host = host_of(key)
            per_host[host] = per_host.get(host, 0) + 1
            existing = seen.get(key)
            if existing is None:
                hit.url = key
                seen[key] = hit
            else:
                job.bump("duplicates_removed")
                # Keep the richer record: prefer one with a description.
                if not existing.description and hit.description:
                    existing.description = hit.description
                existing.raw.setdefault("also_found_via", []).append(hit.provider)
        unique = list(seen.values())
        job.bump("results_unique", len(unique))
        for hit in unique:
            hit.raw["host_duplicates"] = max(0, per_host.get(host_of(hit.url), 1) - 1)
        job.log(f"{len(hits)} raw results, {len(unique)} unique, {job.counters['duplicates_removed']} duplicates removed")
        return unique

    async def _verify(self, job: Job, hits: list[SearchHit], options: WorkflowOptions) -> dict[str, object]:
        client = self._run_client
        verifier = Verifier(
            client,
            timeout=self.settings.verify.timeout,
            max_redirects=self.settings.verify.max_redirects,
            max_bytes=self.settings.crawl.max_response_bytes,
            tor_available=bool(self.tor_status and self.tor_status.usable),
        )
        semaphore = asyncio.Semaphore(max(1, options.verify_concurrency))
        targets = hits[: options.limit_verifications] if options.limit_verifications else hits
        if len(targets) < len(hits):
            job.log(f"verification limited to the first {len(targets)} of {len(hits)} results "
                    f"(limit_verifications); the rest remain Not Yet Verified", level="warning")
        out: dict[str, object] = {}

        async def one(hit: SearchHit) -> None:
            job.check_cancelled()
            async with semaphore:
                try:
                    verification = await verifier.verify(hit.url, follow_redirects=options.follow_redirects)
                except ClearnetOnlyError as exc:
                    job.bump("verified_skipped")
                    return
                except Exception as exc:
                    job.log(f"verification error for {host_of(hit.url)}: {exc}", level="warning")
                    return
                out[normalize_url(hit.url)] = verification
                state = verification.state
                if state is VerifyState.REACHABLE:
                    job.bump("verified_reachable")
                elif state is VerifyState.SKIPPED:
                    job.bump("verified_skipped")
                else:
                    job.bump("verified_failed")
                job.emit(JobEvent(
                    EventKind.RESULT_VERIFIED, job.id, stage="verify",
                    message=f"{verification.label}: {host_of(hit.url)[:40]}",
                    data={"url": hit.url, "state": state.value, "status_code": verification.status_code},
                ))

        tasks = [asyncio.create_task(one(hit)) for hit in targets]
        await asyncio.gather(*tasks)
        job.log(f"verification complete: {job.counters['verified_reachable']} reachable, "
                f"{job.counters['verified_failed']} not reachable, {job.counters['verified_skipped']} skipped")
        return out

    def _persist(self, job: Job, session_id: str, options: WorkflowOptions,
                 hits: list[SearchHit], verify_map: dict) -> None:
        for hit in hits:
            check = validate_onion(hit.url)
            is_onion = bool(hit.host.endswith(".onion"))
            verification = verify_map.get(normalize_url(hit.url))
            title = hit.title
            description = hit.description
            if verification is not None and getattr(verification, "title", ""):
                title = title or verification.title
                description = description or verification.description
            score = score_relevance(
                options.topic, title, description, hit.url, hit.provider,
                duplicate_count=int(hit.raw.get("host_duplicates", 0)),
            )
            verified_state = verification.state.value if verification is not None else None
            category = categorize(score.total, check.is_valid, verified_state)
            result_id = self.db.add_result(
                session_id=session_id, url=hit.url, host=hit.host, provider=hit.provider,
                title=title, description=description, discovery_query=hit.query,
                onion_status=check.status.value, is_onion=1 if is_onion else 0,
            )
            self.db.update_result(
                result_id,
                title=title, description=description, category=category,
                relevance_score=score.total, relevance_json=score.as_dict(),
                last_checked_at=time.time() if verification else None,
                metadata_json={
                    "raw": {k: v for k, v in hit.raw.items() if k != "also_found_via"},
                    "also_found_via": hit.raw.get("also_found_via", []),
                    "rank": hit.rank,
                },
            )
            if verification is not None:
                self.db.add_verification(
                    result_id, hit.url, verification.state.value,
                    status_code=verification.status_code,
                    final_url=verification.final_url,
                    redirect_chain=verification.redirect_chain,
                    elapsed_ms=verification.elapsed_ms,
                    error_class=verification.error_class,
                    error_detail=verification.error_detail,
                )
        job.log(f"stored {len(hits)} results in session {session_id}")
