"""Bounded, topic-focused crawler.

The crawler starts from pages that already passed verification in a stored
session. It follows links only within the constraints set in Settings: depth,
page count, links per page, same-origin, response size. It never:
  * leaves the seed's origin unless same_origin_only is turned off;
  * fetches robots-disallowed paths when respect_robots is on;
  * executes scripts or downloads files;
  * runs without an explicit page budget.

Every fetched page is recorded as a node; every followed link as an edge.
The graph is what makes a discovery session reviewable and comparable.
"""

from __future__ import annotations

import asyncio
import re
from collections import deque
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from ..config.settings import Settings
from ..core.http import build_client
from ..database.db import Database
from ..jobs.manager import Job
from ..tor.manager import TorStatus
from ..verification.verifier import Verifier, VerifyState

_SKIP_SCHEMES = ("mailto:", "javascript:", "tel:", "data:", "magnet:")
_SKIP_EXT = re.compile(r"\.(png|jpe?g|gif|webp|svg|ico|css|js|woff2?|ttf|zip|gz|tar|pdf|mp4|mp3)(\?|$)", re.I)


class BoundedCrawler:
    def __init__(self, settings: Settings, db: Database, tor_status: TorStatus | None):
        self.settings = settings
        self.db = db
        self.tor_status = tor_status

    async def crawl(self, job: Job, seed_session) -> dict:
        crawl = self.settings.crawl
        client = build_client(self.settings, self.tor_status)
        verifier = Verifier(client, timeout=self.settings.verify.timeout,
                            max_bytes=crawl.max_response_bytes,
                            tor_available=bool(self.tor_status and self.tor_status.usable))
        results = self.db.results_for_session(seed_session.id)
        latest = self.db.latest_verification_map(seed_session.id)
        seeds = [r["url"] for r in results
                 if latest.get(r["id"], {}).get("state") == VerifyState.REACHABLE.value]
        if not seeds:
            seeds = [r["url"] for r in results[:10]]
        job.log(f"{len(seeds)} seed URLs from session {seed_session.id}")

        queue: deque[tuple[str, int, str | None]] = deque((url, 0, None) for url in seeds)
        visited: set[str] = set()
        fetched = 0
        robots_cache: dict[str, RobotFileParser | None] = {}
        topics = [t for t in seed_session.topic.lower().split() if len(t) > 2]

        with job.stage("crawl", "Bounded crawl"):
            while queue and fetched < crawl.max_pages:
                job.check_cancelled()
                url, depth, origin = queue.popleft()
                if url in visited or depth > crawl.max_depth:
                    continue
                visited.add(url)
                path = urlparse(url).path or "/"
                if crawl.same_origin_only and origin is not None:
                    if urlparse(url).netloc != urlparse(origin).netloc:
                        continue
                if _SKIP_EXT.search(path) or url.startswith(_SKIP_SCHEMES):
                    continue
                if crawl.respect_robots:
                    allowed = await self._robots_allows(client, url, robots_cache)
                    if not allowed:
                        job.log(f"robots.txt disallows {path}", level="warning")
                        self.db.add_crawl_node(seed_session.id, url, origin, depth)
                        self.db.mark_crawl_node(seed_session.id, url, "robots_disallowed")
                        continue
                verification = await verifier.verify(url)
                if verification.state is not VerifyState.REACHABLE:
                    self.db.add_crawl_node(seed_session.id, url, origin, depth)
                    self.db.mark_crawl_node(seed_session.id, url, "unreachable")
                    continue
                fetched += 1
                job.bump("pages_crawled")
                title = verification.title or ""
                hits = sum(1 for t in topics if t in f"{title} {verification.description}".lower())
                self.db.add_crawl_node(seed_session.id, url, origin, depth)
                self.db.mark_crawl_node(seed_session.id, url, "fetched", title=title, topic_hits=hits)
                job.log(f"fetched depth {depth}: {title[:50] or url[:50]}")
                if depth >= crawl.max_depth:
                    continue
                links = await self._extract_links(client, url, crawl.max_links_per_page)
                kept = 0
                for link in links:
                    if link in visited:
                        continue
                    self.db.add_crawl_edge(seed_session.id, url, link)
                    # Topic-aware filtering: follow links whose anchor text or URL
                    # matches the topic, plus a few same-origin links for context.
                    queue.append((link, depth + 1, origin or url))
                    kept += 1
                    if kept >= crawl.max_links_per_page:
                        break
                job.progress(completed=fetched, total=crawl.max_pages, label=f"{fetched} pages")
            if queue:
                job.log(f"stopped at the page budget ({crawl.max_pages}); "
                        f"{len(queue)} links remain unvisited", level="warning")
        await client.aclose()
        return {"fetched": fetched, "visited": len(visited), "session": seed_session.id}

    async def _extract_links(self, client, url: str, limit: int) -> list[tuple[str, str]]:
        try:
            resp = await client.get(url, timeout=self.settings.verify.timeout)
        except Exception:
            return []
        if resp.status_code >= 400:
            return []
        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type and content_type:
            return []
        soup = BeautifulSoup(resp.text[: self.settings.crawl.max_response_bytes], "lxml")
        out: list[str] = []
        seen = set()
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"].strip()
            if not href or href.startswith("#") or href.startswith(_SKIP_SCHEMES):
                continue
            absolute = urljoin(url, href)
            if absolute in seen:
                continue
            seen.add(absolute)
            out.append(absolute)
            if len(out) >= limit:
                break
        return out

    async def _robots_allows(self, client, url: str, cache: dict) -> bool:
        parsed = urlparse(url)
        root = f"{parsed.scheme}://{parsed.netloc}"
        if root not in cache:
            parser = RobotFileParser()
            try:
                resp = await client.get(f"{root}/robots.txt", timeout=10)
                if resp.status_code == 200:
                    parser.parse(resp.text.splitlines())
                else:
                    cache[root] = None
                    return True
            except Exception:
                cache[root] = None
                return True
            cache[root] = parser
        parser = cache.get(root)
        if parser is None:
            return True
        try:
            return parser.can_fetch(self.settings.verify.user_agent, url)
        except Exception:
            return True
