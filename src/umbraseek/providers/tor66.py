"""Tor66 adapter.

Tor66 is a directory rather than a full text index: it matches a query against
site titles and its own tags. That is still useful for topic discovery, but the
adapter labels results with `scope=directory` so ranking can be honest about
what the source actually does.

Verified markup: inside `div.sresults` each entry is a `<b><a href="...">Title</a></b>`
followed by a description line, an info icon and a plain-text URL anchor.
"""

from __future__ import annotations

from urllib.parse import quote

from bs4 import BeautifulSoup

from .base import BaseProvider, ProviderCategory, ProviderHealth, ProviderMeta, ProviderUnavailable, SearchHit

TOR66_ONION = "http://tor66sewebgixwhcqfnp5inzp5x5uohhdy3kvtnyfxc2e5mxiuh34iid.onion"


class Tor66Provider(BaseProvider):
    meta = ProviderMeta(
        name="tor66",
        display_name="Tor66",
        category=ProviderCategory.ONION_INDEX,
        requires_tor=True,
        docs_url="",
        source_url="",
        integration="html",
        attribution="Tor66 onion directory. Results are directory listings, not full-text matches.",
        notes="Directory style matching against titles and tags. No API.",
        capabilities=["onion_directory", "keyword_search"],
    )

    def __init__(self, base_url: str = TOR66_ONION, **kwargs):
        super().__init__(**kwargs)
        self.base_url = base_url.rstrip("/")

    async def search(self, query: str, limit: int = 20) -> list[SearchHit]:
        resp = await self.fetch(f"{self.base_url}/search?q={quote(query)}")
        soup = BeautifulSoup(resp.text, "lxml")
        container = soup.select_one("div.sresults")
        if container is None:
            raise ProviderUnavailable("Tor66: results container missing (layout may have changed)")

        hits: list[SearchHit] = []
        seen: set[str] = set()
        for bold in container.find_all("b"):
            anchor = bold.find("a", href=True)
            if not anchor:
                continue
            url = anchor["href"]
            if not url.startswith("http") or url in seen:
                continue
            seen.add(url)
            description = ""
            # The entry's description follows the <b> as loose text and <br>
            # siblings, up to the next entry's <b> or the <hr> separator.
            parts = []
            for sibling in bold.next_siblings:
                name = getattr(sibling, "name", None)
                if name == "b":
                    break
                if name == "hr":
                    break
                text = sibling.get_text(" ", strip=True) if hasattr(sibling, "get_text") else str(sibling).strip()
                if text and text != "ⓘ" and not text.startswith("http"):
                    parts.append(text)
                if len(parts) >= 2:
                    break
            description = " ".join(parts).strip()
            hits.append(SearchHit(
                url=url,
                title=anchor.get_text(" ", strip=True),
                description=description,
                raw={"scope": "directory"},
            ))
            if len(hits) >= limit:
                break
        if not hits:
            raise ProviderUnavailable("Tor66: no parseable entries in response")
        return hits

    async def probe(self) -> ProviderHealth:
        try:
            resp = await self.fetch(f"{self.base_url}/")
            self.last_health = ProviderHealth.OPERATIONAL if resp.status_code == 200 else ProviderHealth.DEGRADED
        except Exception as exc:
            self.last_error = str(exc)
            self.last_health = ProviderHealth.UNAVAILABLE
        return self.last_health
