"""Ahmia adapter.

Ahmia serves two surfaces:
  * a clearnet site at ahmia.fi, which returns a 302 to the front page for
    automated requests and sets `Disallow: /search/` in robots.txt;
  * an onion service which does serve search results, behind a per-session
    form token.

We use the onion surface over Tor. The adapter performs the documented
two-step flow: GET the search form to obtain the session token, then GET the
results page with that token. It never attempts to defeat the token; if the
token flow changes, the adapter reports unhealthy instead of guessing.

Result markup, verified against a live response:
    <li class="result">
      <h4><a href="/search/redirect?redirect_url=http://....onion/...">Title</a></h4>
      <p>Description</p>
    </li>
"""

from __future__ import annotations

from urllib.parse import parse_qs, quote, urlparse

from bs4 import BeautifulSoup

from .base import BaseProvider, ProviderCategory, ProviderHealth, ProviderMeta, ProviderUnavailable, SearchHit
from ..verification.onion import validate

AHMIA_ONION = "http://juhanurmihxlp77nkq76byazcldy2hlmovfu2epvl5ankdibsot4csyd.onion"


def _real_url(href: str) -> str:
    """Ahmia wraps target links in /search/redirect?redirect_url=..."""
    if "redirect_url=" in href:
        parsed = urlparse(href)
        values = parse_qs(parsed.query).get("redirect_url")
        if values:
            return values[0]
    return href


class AhmiaProvider(BaseProvider):
    """Ahmia onion search."""

    meta = ProviderMeta(
        name="ahmia",
        display_name="Ahmia",
        category=ProviderCategory.ONION_INDEX,
        requires_tor=True,
        docs_url="https://ahmia.fi/documentation/",
        source_url="https://github.com/ahmia/ahmia-site",
        integration="html",
        attribution="Ahmia, https://ahmia.fi/. Results are subject to Ahmia's terms of service.",
        notes="Requires Tor. Uses the search form token issued on each session.",
        capabilities=["onion_search", "keyword_search", "pagination"],
    )

    def __init__(self, base_url: str = AHMIA_ONION, **kwargs):
        super().__init__(**kwargs)
        self.base_url = base_url.rstrip("/")
        self._token_name: str | None = None
        self._token_value: str | None = None

    async def _ensure_token(self) -> None:
        resp = await self.fetch(f"{self.base_url}/")
        soup = BeautifulSoup(resp.text, "lxml")
        form = soup.find("form")
        if form is None:
            raise ProviderUnavailable("Ahmia: search form not found on landing page")
        for field in form.find_all("input"):
            name = field.get("name")
            if name and name != "q" and field.get("type") != "submit" and field.get("value"):
                self._token_name = name
                self._token_value = field.get("value")
                return
        raise ProviderUnavailable("Ahmia: could not locate the session token field")

    async def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        if not self._token_name:
            await self._ensure_token()
        params = f"q={quote(query)}&{self._token_name}={quote(self._token_value or '')}"
        resp = await self.fetch(f"{self.base_url}/search/?{params}")
        soup = BeautifulSoup(resp.text, "lxml")
        hits: list[SearchHit] = []
        for li in soup.select("li.result"):
            anchor = li.select_one("h4 a")
            if not anchor or not anchor.get("href"):
                continue
            url = _real_url(anchor["href"])
            if not url.startswith(("http://", "https://")):
                continue
            desc_el = li.select_one("p")
            hits.append(SearchHit(
                url=url,
                title=anchor.get_text(" ", strip=True),
                description=(desc_el.get_text(" ", strip=True) if desc_el else ""),
                raw={"ahmia_href": anchor["href"], "onion_valid": validate(url).is_valid},
            ))
            if len(hits) >= limit:
                break
        if not hits:
            raise ProviderUnavailable("Ahmia: response contained no parseable results (layout may have changed)")
        return hits

    async def probe(self) -> ProviderHealth:
        try:
            await self._ensure_token()
            self.last_health = ProviderHealth.OPERATIONAL
        except Exception as exc:
            self.last_error = str(exc)
            self.last_health = ProviderHealth.UNAVAILABLE
        return self.last_health
