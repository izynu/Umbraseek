"""Integration tests: providers, the full workflow, exports and the dashboard,
with network replaced by deterministic fakes."""

import json
import tempfile
from pathlib import Path

import httpx
import pytest
import pytest_asyncio

from umbraseek.app.workflow import ResearchRunner, WorkflowOptions
from umbraseek.config.settings import Settings
from umbraseek.database.db import Database
from umbraseek.exports import export_csv, export_html, export_json, export_markdown
from umbraseek.jobs.manager import EventKind, JobManager
from umbraseek.providers.ahmia import AhmiaProvider
from umbraseek.providers.onionland import OnionLandProvider
from umbraseek.providers.tor66 import Tor66Provider
from umbraseek.verification.onion import build_address

ONION_A = build_address(bytes(range(32)))
ONION_B = build_address(bytes(range(1, 33)))
ONION_C = build_address(bytes(range(2, 34)))

AHMIA_HOME = """<html><body><form action="/search/">
<input name="q"><input name="tok123" value="secret"></form></body></html>"""

AHMIA_RESULTS = f"""<html><body><ol>
<li class="result"><h4><a href="/search/redirect?redirect_url=http://{ONION_A}/x">Alpha title</a></h4>
<p>Alpha description</p></li>
<li class="result"><h4><a href="/search/redirect?redirect_url=http://{ONION_B}/y">Beta title</a></h4>
<p>Beta description</p></li>
</ol></body></html>"""

TOR66_RESULTS = f"""<html><body><div class="sresults">
<b><a href="http://{ONION_A}/">{ONION_A[:12]} alpha</a></b>
<br>Alpha description
<br><a href="/serviceinfo/?dom=x">info</a>
<hr>
<b><a href="http://{ONION_C}/">gamma entry</a></b>
<br>Gamma description
<hr>
</div></body></html>"""

ONIONLAND_RESULTS = f"""<html><body>
<div class="result-block"><a href="/ads/click?s=xx">Paid advert</a></div>
<div class="result-block"><a href="/r?s=abc">Wrapped result</a><br>wrapped description</div>
<div class="result-block"><a href="http://{ONION_B}/direct">Direct result</a><br>direct description</div>
</body></html>"""


def make_handler(routes):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for pattern, response in routes.items():
            if pattern in url:
                return response(request) if callable(response) else response
        return httpx.Response(404, text="unrouted")
    return handler


class FakeTor:
    """Stand-in for TorStatus so workflow tests can exercise Tor providers
    without a live daemon. The providers themselves are mocked at the
    transport layer; this only satisfies the 'is Tor available' check."""
    usable = True
    state = "external_ok"
    detail = "fake"
    bootstrapped = True
    socks_host = "127.0.0.1"
    socks_port = 9050
    version = "0.4.9-fake"
    proxy_url = "socks5://127.0.0.1:9050"

    def describe(self):
        return "fake tor"


FAKE_TOR = FakeTor()


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.search.per_provider_min_interval = 0.0
    s.verify.timeout = 2.0
    return s


@pytest_asyncio.fixture
async def ahmia_client():
    handler = make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
    })
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        yield client


@pytest.mark.asyncio
async def test_ahmia_uses_form_token_then_returns_hits(ahmia_client):
    provider = AhmiaProvider(client=ahmia_client, min_interval=0)
    hits = await provider.run_search("alpha", limit=10)
    assert [h.title for h in hits] == ["Alpha title", "Beta title"]
    assert all(h.url.startswith("http://") for h in hits)
    assert hits[0].raw["onion_valid"] is True


@pytest.mark.asyncio
async def test_ahmia_health_fails_when_form_missing():
    handler = make_handler({"/": httpx.Response(200, text="<html>no form</html>")})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = AhmiaProvider(client=client, min_interval=0)
        health = await provider.probe()
        assert health.value == "unavailable"
        assert "form" in provider.last_error.lower()


@pytest.mark.asyncio
async def test_tor66_parses_directory_entries():
    handler = make_handler({"search": httpx.Response(200, text=TOR66_RESULTS)})
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        provider = Tor66Provider(client=client, min_interval=0)
        hits = await provider.run_search("alpha", limit=10)
        assert len(hits) == 2
        assert hits[0].raw["scope"] == "directory"
        assert "description" in hits[0].description.lower() or hits[0].description


@pytest.mark.asyncio
async def test_onionland_skips_ads_and_resolves_wrappers():
    def resolve(request):
        return httpx.Response(302, headers={"location": f"http://{ONION_A}/resolved"})

    handler = make_handler({
        "/r?s=": resolve,
        "search": httpx.Response(200, text=ONIONLAND_RESULTS),
    })
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
        provider = OnionLandProvider(client=client, min_interval=0)
        hits = await provider.run_search("alpha", limit=10)
        urls = [h.url for h in hits]
        assert all("ads/click" not in u for u in urls)
        assert f"http://{ONION_A}/resolved" in urls
        assert f"http://{ONION_B}/direct" in urls


@pytest.mark.asyncio
async def test_provider_error_does_not_stop_others(monkeypatch, settings, tmp_path):
    """A failing provider must not take the run down with it."""
    db = Database(tmp_path / "t.db")
    db.create_session("seed", "k", "t", "m", [], [], {})
    jobs = JobManager()
    job = jobs.create("run", "alpha")
    runner = ResearchRunner(settings, db, tor_status=FAKE_TOR)
    # Inject a transport client that serves both provider shapes.
    client = httpx.AsyncClient(transport=httpx.MockTransport(make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
        "search": httpx.Response(200, text=TOR66_RESULTS),
    })))
    monkeypatch.setattr(runner, "_client", lambda: client)
    opts = WorkflowOptions(topic="alpha", variations=["alpha"], providers=["ahmia", "tor66", "ghost"],
                           verify=False)
    await jobs.run(job, lambda j: runner.run(j, opts))
    assert job.status.value == "completed"
    assert job.providers["ahmia"]["status"] == "done"
    assert job.providers["ghost"]["status"] in ("unknown", "error")
    db.close()


@pytest.mark.asyncio
async def test_full_workflow_persists_and_dedupes(monkeypatch, settings, tmp_path):
    db = Database(tmp_path / "t.db")
    jobs = JobManager()
    job = jobs.create("run", "alpha")
    runner = ResearchRunner(settings, db, tor_status=FAKE_TOR)
    client = httpx.AsyncClient(transport=httpx.MockTransport(make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
        "search": httpx.Response(200, text=TOR66_RESULTS),
    })))
    monkeypatch.setattr(runner, "_client", lambda: client)
    opts = WorkflowOptions(topic="alpha", variations=["alpha", "beta"],
                           providers=["ahmia", "tor66"], verify=False)
    await jobs.run(job, lambda j: runner.run(j, opts))

    assert job.status.value == "completed"
    results = db.results_for_session(job.id)
    urls = {r["url"] for r in results}
    # ONION_A appears in both providers and both queries, but is stored once.
    assert len(urls) == len(results)
    assert f"http://{ONION_A}/x" in urls or f"http://{ONION_A}/" in urls
    assert job.counters["duplicates_removed"] >= 1
    session = db.get_session(job.id)
    assert session.status == "completed"
    assert session.finished_at is not None


@pytest.mark.asyncio
async def test_workflow_records_verification_states(monkeypatch, settings, tmp_path):
    db = Database(tmp_path / "t.db")
    jobs = JobManager()
    job = jobs.create("run", "alpha")
    runner = ResearchRunner(settings, db, tor_status=FAKE_TOR)

    def page(request):
        # Any target page on the test onions answers; this isolates the
        # verification state classification from provider parsing.
        url = str(request.url)
        if any(onion in url for onion in (ONION_A, ONION_B, ONION_C)):
            return httpx.Response(200, text="<title>Alpha</title>", headers={"content-type": "text/html"})
        return httpx.Response(500)

    client = httpx.AsyncClient(transport=httpx.MockTransport(make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
        "search": httpx.Response(200, text=TOR66_RESULTS),
    })))
    # _client() is used for both provider access and verification, so one
    # patched factory covers the whole run.
    monkeypatch.setattr(runner, "_client", lambda: client)
    opts = WorkflowOptions(topic="alpha", variations=["alpha"], providers=["ahmia"], verify=True)
    await jobs.run(job, lambda j: runner.run(j, opts))
    counts = db.verification_counts(job.id)
    assert counts.get("reachable", 0) >= 1
    assert job.counters["verified_reachable"] >= 1
    db.close()


@pytest.mark.asyncio
async def test_cancelled_workflow_leaves_session_cancelled(monkeypatch, settings, tmp_path):
    db = Database(tmp_path / "t.db")
    jobs = JobManager()
    job = jobs.create("run", "alpha")
    runner = ResearchRunner(settings, db, tor_status=FAKE_TOR)
    client = httpx.AsyncClient(transport=httpx.MockTransport(make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
    })))
    monkeypatch.setattr(runner, "_client", lambda: client)
    original = runner._search

    async def slow_search(j, options, variations):
        job.cancel()
        return await original(j, options, variations)

    monkeypatch.setattr(runner, "_search", slow_search)
    opts = WorkflowOptions(topic="alpha", variations=["alpha"], providers=["ahmia"], verify=False)
    await jobs.run(job, lambda j: runner.run(j, opts))
    assert job.status.value == "cancelled"
    assert db.get_session(job.id).status == "cancelled"
    db.close()


@pytest.mark.asyncio
async def test_workflow_emits_ordered_stage_events(monkeypatch, settings, tmp_path):
    db = Database(tmp_path / "t.db")
    jobs = JobManager()
    job = jobs.create("run", "alpha")
    events = []
    job.subscribe(lambda e: events.append(e))
    runner = ResearchRunner(settings, db, tor_status=FAKE_TOR)
    client = httpx.AsyncClient(transport=httpx.MockTransport(make_handler({
        "/search/?": httpx.Response(200, text=AHMIA_RESULTS),
        "/": httpx.Response(200, text=AHMIA_HOME),
    })))
    monkeypatch.setattr(runner, "_client", lambda: client)
    opts = WorkflowOptions(topic="alpha", variations=["alpha"], providers=["ahmia"], verify=False)
    await jobs.run(job, lambda j: runner.run(j, opts))
    stages = [e.stage for e in events if e.kind is EventKind.STAGE_STARTED]
    assert stages == ["prepare", "search", "deduplicate", "persist", "summarize"]
    assert any(e.kind is EventKind.JOB_FINISHED for e in events)
    db.close()


# ---- exports ---------------------------------------------------------------

def _seed(db, session_id="s1"):
    db.create_session(session_id, "search_scan", "cybersecurity research", "full",
                      ["ahmia"], ["q1"], {})
    rid = db.add_result(session_id, f"http://{ONION_A}/x", f"{ONION_A}", "ahmia",
                        title="Alpha", description="description", onion_status="valid", is_onion=1)
    db.update_result(rid, relevance_score=71.5, category="high_relevance",
                     relevance_json={"total": 71.5, "explanation": ["why"]})
    db.add_verification(rid, f"http://{ONION_A}/x", "reachable", 200, elapsed_ms=120)
    return rid


@pytest.mark.parametrize("exporter,suffix", [
    (export_json, "json"), (export_csv, "csv"),
    (export_markdown, "md"), (export_html, "html"),
])
def test_exporters_write_expected_content(tmp_path, exporter, suffix):
    db = Database(tmp_path / "t.db")
    _seed(db)
    path = exporter(db, "s1", tmp_path / f"out.{suffix}")
    assert path.exists() and path.stat().st_size > 0
    text = path.read_text(encoding="utf-8")
    assert "Alpha" in text or "alpha" in text
    if suffix == "json":
        data = json.loads(text)
        assert data["session"]["topic"] == "cybersecurity research"
        assert data["results"][0]["verification"]["state"] == "reachable"
    if suffix == "csv":
        assert text.splitlines()[0].startswith("url,")
        assert "Alpha" in text
    if suffix == "html":
        assert text.startswith("<!doctype html>")
        assert "<script" not in text.lower()
    db.close()


def test_exports_escape_html(tmp_path):
    db = Database(tmp_path / "t.db")
    db.create_session("s1", "k", "<script>alert(1)</script>", "m", [], [], {})
    db.add_result("s1", "http://a.onion", "a.onion", "p", title="<img src=x onerror=alert(1)>")
    path = export_html(db, "s1", tmp_path / "x.html")
    text = path.read_text()
    assert "<script>alert(1)</script>" not in text
    assert "&lt;img" in text or "&lt;script&gt;" in text
    db.close()
