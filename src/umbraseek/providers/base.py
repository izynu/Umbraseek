"""Provider contract.

Every search source is an independent adapter. An adapter owns its own
transport, parsing and rate limiting. It never imports another adapter's
internals, and a failure in one adapter is reported as that adapter's health
only.

Adapters return normalized SearchHit objects. Anything provider specific that
matters later (rank on the source page, engine-specific labels) goes into
`raw` so exports remain faithful without leaking into the schema.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from ..verification.onion import OnionCheck, validate


class ProviderCategory(str, Enum):
    ONION_INDEX = "onion_index"
    CLEARNET_SEARCH = "clearnet_search"
    LEAF_SITE = "leaf_site"
    EXCHANGE = "exchange"


class ProviderHealth(str, Enum):
    OPERATIONAL = "operational"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    DISABLED = "disabled"
    NOT_TESTED = "not_tested"


@dataclass
class ProviderMeta:
    name: str
    display_name: str
    category: ProviderCategory
    requires_tor: bool
    docs_url: str = ""
    source_url: str = ""
    integration: str = "html"  # html | json | rss
    attribution: str = ""
    notes: str = ""
    capabilities: list[str] = field(default_factory=list)


@dataclass
class SearchHit:
    url: str
    title: str = ""
    description: str = ""
    provider: str = ""
    query: str = ""
    rank: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def host(self) -> str:
        from urllib.parse import urlparse

        try:
            return (urlparse(self.url).hostname or "").lower()
        except ValueError:
            return ""

    @property
    def onion(self) -> OnionCheck:
        return validate(self.url)


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool = False, kind: str = "provider_error"):
        super().__init__(message)
        self.retryable = retryable
        self.kind = kind


class RateLimited(ProviderError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message, retryable=True, kind="rate_limited")
        self.retry_after = retry_after


class ProviderUnavailable(ProviderError):
    def __init__(self, message: str):
        super().__init__(message, retryable=False, kind="unavailable")


class BaseProvider:
    """Shared machinery: pacing, one retry, health bookkeeping.

    Subclasses implement `search` and, optionally, `probe` for a cheap health
    check. They must not implement their own transport policy.
    """

    meta: ProviderMeta

    def __init__(self, *, client=None, min_interval: float = 1.0, timeout: float = 30.0):
        self._client = client
        self.min_interval = min_interval
        self.timeout = timeout
        self._last_request = 0.0
        self._lock = asyncio.Lock()
        self.last_health: ProviderHealth = ProviderHealth.NOT_TESTED
        self.last_error: str = ""

    @property
    def name(self) -> str:
        return self.meta.name

    async def _pace(self) -> None:
        """Enforce a minimum interval between requests to one provider."""
        async with self._lock:
            now = time.monotonic()
            wait = self.min_interval - (now - self._last_request)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_request = time.monotonic()

    async def fetch(self, url: str, **kwargs: Any) -> Any:
        if self._client is None:
            raise ProviderUnavailable(f"{self.name}: no HTTP client configured")
        await self._pace()
        try:
            resp = await self._client.get(url, timeout=self.timeout, **kwargs)
        except Exception as exc:  # transport-level failure
            raise ProviderError(f"{exc.__class__.__name__}: {exc}", retryable=True, kind="transport") from exc
        if resp.status_code == 429:
            retry_after = resp.headers.get("retry-after")
            raise RateLimited(f"{self.name} returned 429", float(retry_after) if retry_after and retry_after.isdigit() else None)
        if resp.status_code >= 500:
            raise ProviderError(f"{self.name} returned {resp.status_code}", retryable=True, kind="http_5xx")
        if resp.status_code >= 400:
            raise ProviderUnavailable(f"{self.name} returned {resp.status_code}")
        return resp

    async def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        raise NotImplementedError

    async def probe(self) -> ProviderHealth:
        raise NotImplementedError

    async def run_search(self, query: str, limit: int = 20, retries: int = 1) -> list[SearchHit]:
        attempt = 0
        last_exc: Exception | None = None
        while attempt <= retries:
            try:
                hits = await self.search(query, limit=limit)
                self.last_health = ProviderHealth.OPERATIONAL
                self.last_error = ""
                for idx, hit in enumerate(hits):
                    hit.provider = self.name
                    hit.query = query
                    hit.rank = idx + 1
                return hits
            except RateLimited as exc:
                last_exc = exc
                wait = exc.retry_after or (2.0 * (attempt + 1))
                self.last_health = ProviderHealth.DEGRADED
                self.last_error = str(exc)
                if attempt == retries:
                    break
                await asyncio.sleep(min(wait, 10.0))
                attempt += 1
            except ProviderError as exc:
                last_exc = exc
                self.last_health = ProviderHealth.DEGRADED if exc.retryable else ProviderHealth.UNAVAILABLE
                self.last_error = str(exc)
                if not exc.retryable or attempt == retries:
                    break
                attempt += 1
                await asyncio.sleep(1.0 * attempt)
            except Exception as exc:
                last_exc = exc
                self.last_health = ProviderHealth.UNAVAILABLE
                self.last_error = f"{exc.__class__.__name__}: {exc}"
                break
        raise ProviderError(self.last_error or "unknown provider failure") from last_exc

    def status_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "display_name": self.meta.display_name,
            "category": self.meta.category.value,
            "requires_tor": self.meta.requires_tor,
            "health": self.last_health.value,
            "last_error": self.last_error,
            "docs_url": self.meta.docs_url,
            "source_url": self.meta.source_url,
            "capabilities": list(self.meta.capabilities),
        }


class SearchProvider(Protocol):
    meta: ProviderMeta

    async def search(self, query: str, limit: int = 20) -> list[SearchHit]: ...
