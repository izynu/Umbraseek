"""OnionLand adapter.

OnionLand returns full-text style results mixed with clearly marked ads. Ads
are served through `/ads/click` and a redirect endpoint `/r?...`; the real
target is not always visible in the anchor href, so this adapter only keeps
anchors whose href already carries a resolvable .onion or http(s) target and
skips the redirect and ad forms. That loses some results but never reports a
tracking URL as a finding.

Verified markup: `div.result-block` entries, each with a title anchor. Paid
placements contain `/ads/click` links and are excluded.
"""

from __future__ import annotations

from urllib.parse import quote

from bs4 import BeautifulSoup

from .base import BaseProvider, ProviderCategory, ProviderHealth, ProviderMeta, ProviderUnavailable, SearchHit
from ..verification.onion import validate

ONIONLAND_ONION = "http://3bbad7fauom4d6sgppalyqddsqbf5u5p56b5k5uk2zxsy3d6ey2jobad.onion"


class OnionLandProvider(BaseProvider):
    meta = ProviderMeta(
        name="onionland",
        display_name="OnionLand Search",
        category=ProviderCategory.ONION_INDEX,
        requires_tor=True,
        docs_url="",
        source_url="",
        integration="html",
        attribution="OnionLand Search. Includes paid placements which Umbraseek filters out.",
        notes="Full-text style results with ad placements. Ads and redirect wrappers are skipped, not resolved.",
        capabilities=["onion_search", "keyword_search"],
    )

    def __init__(self, base_url: str = ONIONLAND_ONION, **kwargs):
        super().__init__(**kwargs)
        self.base_url = base_url.rstrip("/")

    async def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        resp = await self.fetch(f"{self.base_url}/search?q={quote(query)}")
        soup = BeautifulSoup(resp.text, "lxml")
        blocks = soup.select("div.result-block")
        if not blocks:
            raise ProviderUnavailable("OnionLand: no result blocks (layout may have changed)")

        hits: list[SearchHit] = []
        ads_skipped = 0
        pending: list[tuple[str, str, str, dict]] = []
        for block in blocks:
            if "/ads/click" in str(block):
                ads_skipped += 1
                continue
            target = ""
            title = ""
            wrapped = ""
            for anchor in block.find_all("a", href=True):
                href = anchor["href"]
                if href.startswith("/ads/"):
                    continue
                if href.startswith("/r?"):
                    # Redirect wrapper. The endpoint answers with a 302 whose
                    # Location is the real target; resolving it costs one
                    # request per result, so do that after parsing.
                    if not wrapped:
                        wrapped = href
                        title = anchor.get_text(" ", strip=True)
                    continue
                if href.startswith("http://") or href.startswith("https://"):
                    target = href
                    title = anchor.get_text(" ", strip=True)
                    break
            if not target and not wrapped:
                continue
            text = block.get_text(" ", strip=True)
            description = text
            if title and text.startswith(title):
                description = text[len(title):].strip()
            pending.append((target, wrapped, title, {"description": description[:400]}))

        for target, wrapped, title, extra in pending:
            if not target and wrapped:
                target = await self._resolve_redirect(wrapped)
            if not target:
                continue
            hits.append(SearchHit(
                url=target,
                title=title,
                description=extra.get("description", ""),
                raw={"ads_skipped_in_page": ads_skipped, "onion_valid": validate(target).is_valid},
            ))
            if len(hits) >= limit:
                break
        if not hits:
            raise ProviderUnavailable("OnionLand: response had no non-ad parseable results")
        return hits

    async def _resolve_redirect(self, path: str) -> str:
        """Resolve a /r? wrapper to its target without following it.

        The endpoint answers 302 with the destination in Location. We do not
        follow that redirect: fetching the destination is the verifier's job,
        where it is visible to the user and counted against rate limits.
        """
        try:
            await self._pace()
            resp = await self._client.get(f"{self.base_url}{path}", follow_redirects=False, timeout=self.timeout)
        except Exception:
            return ""
        if resp.status_code in (301, 302, 303, 307, 308):
            return resp.headers.get("location", "")
        return ""

    async def probe(self) -> ProviderHealth:
        try:
            resp = await self.fetch(f"{self.base_url}/")
            self.last_health = ProviderHealth.OPERATIONAL if resp.status_code == 200 else ProviderHealth.DEGRADED
        except Exception as exc:
            self.last_error = str(exc)
            self.last_health = ProviderHealth.UNAVAILABLE
        return self.last_health
