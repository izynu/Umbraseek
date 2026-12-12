"""Passive link verification.

This module answers one question per URL: can a single, ordinary HTTP GET to
the address be completed, and what did the service say? It does not probe
ports, guess credentials, enumerate paths, or follow redirects beyond the
configured limit. A negative result is recorded as "not reachable now", never
as "this service is gone", because onion services come and go with their
operators' uptime.

Every state is derived from a real observation. There is no placeholder state
that looks like success.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .onion import OnionStatus, validate


class VerifyState(str, Enum):
    ADDRESS_VALID = "address_valid"
    ADDRESS_INVALID = "address_invalid"
    CHECKSUM_FAILURE = "checksum_failure"
    REACHABLE = "reachable"
    NOT_REACHABLE = "not_reachable"
    CONNECTION_TIMEOUT = "connection_timeout"
    CONNECTION_REFUSED = "connection_refused"
    HTTP_ERROR = "http_error"
    REDIRECT = "redirect"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    NOT_YET_VERIFIED = "not_yet_verified"
    SKIPPED = "skipped"


REACHABLE_STATES = {VerifyState.REACHABLE}
FAILED_STATES = {
    VerifyState.NOT_REACHABLE, VerifyState.CONNECTION_TIMEOUT,
    VerifyState.CONNECTION_REFUSED, VerifyState.HTTP_ERROR,
}


@dataclass
class Verification:
    url: str
    state: VerifyState
    status_code: int | None = None
    final_url: str | None = None
    redirect_chain: list[str] = field(default_factory=list)
    elapsed_ms: int | None = None
    error_class: str | None = None
    error_detail: str | None = None
    title: str = ""
    description: str = ""
    content_type: str = ""
    server: str = ""
    bytes_read: int = 0
    checked_at: float = 0.0

    @property
    def label(self) -> str:
        return STATE_LABELS.get(self.state, self.state.value)

    def as_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "state": self.state.value,
            "label": self.label,
            "status_code": self.status_code,
            "final_url": self.final_url,
            "redirect_chain": self.redirect_chain,
            "elapsed_ms": self.elapsed_ms,
            "error_class": self.error_class,
            "error_detail": self.error_detail,
            "title": self.title,
            "description": self.description,
            "content_type": self.content_type,
            "server": self.server,
            "bytes_read": self.bytes_read,
            "checked_at": self.checked_at,
        }


STATE_LABELS = {
    VerifyState.ADDRESS_VALID: "Address Valid",
    VerifyState.ADDRESS_INVALID: "Address Invalid",
    VerifyState.CHECKSUM_FAILURE: "Checksum Failure",
    VerifyState.REACHABLE: "Reachable",
    VerifyState.NOT_REACHABLE: "Not Reachable",
    VerifyState.CONNECTION_TIMEOUT: "Connection Timeout",
    VerifyState.CONNECTION_REFUSED: "Connection Refused",
    VerifyState.HTTP_ERROR: "HTTP Error",
    VerifyState.REDIRECT: "Redirect",
    VerifyState.TEMPORARILY_UNAVAILABLE: "Temporarily Unavailable",
    VerifyState.NOT_YET_VERIFIED: "Not Yet Verified",
    VerifyState.SKIPPED: "Skipped",
}

_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_META_DESC = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', re.IGNORECASE | re.DOTALL
)


def precheck(url: str) -> Verification | None:
    """Cheap address validation before any network request is made."""
    check = validate(url)
    if check.status is OnionStatus.VALID:
        return None
    if check.status is OnionStatus.NOT_ONION:
        return None
    state = VerifyState.CHECKSUM_FAILURE if check.status is OnionStatus.CHECKSUM_MISMATCH else VerifyState.ADDRESS_INVALID
    return Verification(
        url=url, state=state, error_class=check.status.value, error_detail=check.detail,
        checked_at=time.time(),
    )


class Verifier:
    def __init__(self, client: httpx.AsyncClient, *, timeout: float = 20.0,
                 max_redirects: int = 3, max_bytes: int = 1_000_000,
                 tor_available: bool = True):
        self.client = client
        self.timeout = timeout
        self.max_redirects = max_redirects
        self.max_bytes = max_bytes
        self.tor_available = tor_available

    async def verify(self, url: str, *, follow_redirects: bool = True) -> Verification:
        pre = precheck(url)
        if pre is not None:
            return pre
        is_onion = ".onion" in url
        if is_onion and not self.tor_available:
            return Verification(
                url=url, state=VerifyState.SKIPPED,
                error_class="tor_required",
                error_detail="onion address requires a Tor connection; skipped",
                checked_at=time.time(),
            )

        started = time.monotonic()
        chain: list[str] = []
        current = url
        hops = 0
        try:
            while True:
                resp = await self.client.get(current, timeout=self.timeout)
                if resp.status_code in (301, 302, 303, 307, 308):
                    location = resp.headers.get("location", "")
                    if not location:
                        return self._http_error(url, resp, started, "redirect without Location")
                    chain.append(current)
                    hops += 1
                    if not follow_redirects or hops > self.max_redirects:
                        return Verification(
                            url=url, state=VerifyState.REDIRECT, status_code=resp.status_code,
                            final_url=location, redirect_chain=chain + [location],
                            elapsed_ms=int((time.monotonic() - started) * 1000),
                            title="", checked_at=time.time(),
                        )
                    current = str(httpx.URL(current).join(location))
                    continue
                if resp.status_code == 429:
                    return Verification(
                        url=url, state=VerifyState.TEMPORARILY_UNAVAILABLE,
                        status_code=429, redirect_chain=chain,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        error_class="rate_limited", error_detail="service asked clients to slow down",
                        checked_at=time.time(),
                    )
                if resp.status_code in (503, 502, 504):
                    return Verification(
                        url=url, state=VerifyState.TEMPORARILY_UNAVAILABLE,
                        status_code=resp.status_code, redirect_chain=chain,
                        elapsed_ms=int((time.monotonic() - started) * 1000),
                        error_class=f"http_{resp.status_code}",
                        error_detail="service reported temporary unavailability",
                        checked_at=time.time(),
                    )
                if resp.status_code >= 400:
                    return self._http_error(url, resp, started, f"HTTP {resp.status_code}", chain)
                return self._success(url, resp, started, chain, current)
        except httpx.ConnectTimeout:
            return Verification(
                url=url, state=VerifyState.CONNECTION_TIMEOUT, redirect_chain=chain,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_class="connect_timeout", error_detail="the connection did not complete before the timeout",
                checked_at=time.time(),
            )
        except httpx.ReadTimeout:
            return Verification(
                url=url, state=VerifyState.CONNECTION_TIMEOUT, redirect_chain=chain,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_class="read_timeout", error_detail="the service accepted the connection but did not respond in time",
                checked_at=time.time(),
            )
        except (httpx.ConnectError, httpx.ProxyError, httpx.NetworkError) as exc:
            detail = str(exc)
            state = VerifyState.CONNECTION_REFUSED if "refused" in detail.lower() else VerifyState.NOT_REACHABLE
            return Verification(
                url=url, state=state, redirect_chain=chain,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_class=exc.__class__.__name__, error_detail=detail[:400],
                checked_at=time.time(),
            )
        except httpx.HTTPError as exc:
            return Verification(
                url=url, state=VerifyState.NOT_REACHABLE, redirect_chain=chain,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_class=exc.__class__.__name__, error_detail=str(exc)[:400],
                checked_at=time.time(),
            )
        except Exception as exc:
            return Verification(
                url=url, state=VerifyState.NOT_REACHABLE, redirect_chain=chain,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                error_class=exc.__class__.__name__, error_detail=str(exc)[:400],
                checked_at=time.time(),
            )

    def _http_error(self, url: str, resp: httpx.Response, started: float,
                    detail: str, chain: list[str] | None = None) -> Verification:
        return Verification(
            url=url, state=VerifyState.HTTP_ERROR, status_code=resp.status_code,
            redirect_chain=chain or [], final_url=str(resp.url),
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error_class=f"http_{resp.status_code}", error_detail=detail,
            checked_at=time.time(),
        )

    def _success(self, url: str, resp: httpx.Response, started: float,
                 chain: list[str], final: str) -> Verification:
        content_type = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        body = b""
        truncated = False
        try:
            for chunk in resp.iter_bytes():
                remaining = self.max_bytes - len(body)
                if remaining <= 0:
                    truncated = True
                    break
                if len(chunk) > remaining:
                    body += chunk[:remaining]
                    truncated = True
                    break
                body += chunk
        except Exception:
            truncated = True
        title = ""
        description = ""
        if content_type in ("text/html", "application/xhtml+xml") or content_type == "":
            text = body.decode(resp.encoding or "utf-8", errors="replace")
            soup = BeautifulSoup(text, "lxml")
            if soup.title and soup.title.string:
                title = soup.title.string.strip()[:200]
            meta = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
            if meta and meta.get("content"):
                description = meta["content"].strip()[:400]
        return Verification(
            url=url, state=VerifyState.REACHABLE, status_code=resp.status_code,
            final_url=final, redirect_chain=chain,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            title=title, description=description, content_type=content_type,
            server=resp.headers.get("server", "")[:100], bytes_read=len(body),
            error_detail="response truncated at the configured byte limit" if truncated else None,
            checked_at=time.time(),
        )
