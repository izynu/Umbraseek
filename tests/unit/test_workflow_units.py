import httpx
import pytest

from umbraseek.app.workflow import categorize, normalize_url, score_relevance
from umbraseek.verification.verifier import Verifier, VerifyState
from umbraseek.verification.onion import build_address
import os as _os

# One valid v3 address reused across verifier tests. A syntactically invalid
# host would be rejected before the transport is reached, which would test the
# wrong thing.
_ONION = build_address(bytes(range(32)))
def onion_url(path=""):
    return f"http://{_ONION}/{path.lstrip('/')}"


def test_normalize_url_collapses_equivalent_forms():
    variants = [
        "HTTP://Example.COM/path/",
        "http://example.com/path",
        "http://example.com:80/path",
        "http://example.com/path#fragment",
        "http://example.com/path?utm_source=x",
    ]
    normalized = {normalize_url(v) for v in variants}
    assert normalized == {"http://example.com/path"}


def test_normalize_preserves_meaningful_query():
    assert normalize_url("http://x.onion/a?id=5&utm_medium=email") == "http://x.onion/a?id=5"


def test_normalize_adds_scheme():
    assert normalize_url("example.com/x") == "http://example.com/x"


def test_relevance_full_match_scores_high():
    b = score_relevance("cybersecurity research", "Cybersecurity Research", "a research index",
                        "http://x.onion/", "ahmia")
    assert b.total >= 70
    assert b.explanation


def test_relevance_partial_match_scores_low():
    b = score_relevance("cybersecurity research", "Research Chemicals", "shop", "http://y.onion/", "ahmia")
    assert b.total < 40


def test_relevance_missing_topic_terms_is_penalised():
    b = score_relevance("cybersecurity research", "", "", "http://z.onion/", "tor66")
    assert b.total < 10
    assert any("index only" in line for line in b.explanation)


def test_relevance_duplicate_penalty():
    base = score_relevance("cybersecurity research", "Cybersecurity Research", "", "http://a.onion/", "ahmia")
    penalised = score_relevance("cybersecurity research", "Cybersecurity Research", "", "http://a.onion/",
                                "ahmia", duplicate_count=2)
    assert penalised.total < base.total


def test_relevance_is_bounded():
    b = score_relevance("a", "a", "a", "http://a.onion/a", "ahmia", duplicate_count=99)
    assert 0 <= b.total <= 100


def test_categorize_thresholds():
    assert categorize(80, True, "reachable") == "high_relevance"
    assert categorize(50, True, "reachable") == "relevant"
    assert categorize(20, True, "reachable") == "peripheral"
    assert categorize(5, True, "reachable") == "low_relevance"
    assert categorize(80, False, "address_invalid") == "invalid_address"
    assert categorize(80, True, "skipped") == "unverified"


# ---- verifier with a mocked transport -------------------------------------

def _client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_verifier_success_extracts_metadata():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/html"},
                              text="<html><head><title>Hello</title>"
                                   '<meta name="description" content="Desc"></head></html>')
    async with _client(handler) as client:
        v = Verifier(client, tor_available=True)
        result = await v.verify(onion_url(""))
        assert result.state is VerifyState.REACHABLE
        assert result.title == "Hello"
        assert result.description == "Desc"


@pytest.mark.asyncio
async def test_verifier_redirect_reported_when_not_followed():
    def handler(request):
        if str(request.url).endswith("/start"):
            return httpx.Response(302, headers={"location": onion_url("next")})
        return httpx.Response(200, text="<title>End</title>", headers={"content-type": "text/html"})
    async with _client(handler) as client:
        v = Verifier(client, max_redirects=2, tor_available=True)
        result = await v.verify(onion_url("start"), follow_redirects=False)
        assert result.state is VerifyState.REDIRECT
        assert result.final_url == onion_url("next")


@pytest.mark.asyncio
async def test_verifier_follows_redirect_chain():
    def handler(request):
        path = request.url.path
        if path == "/a":
            return httpx.Response(301, headers={"location": "/b"})
        if path == "/b":
            return httpx.Response(302, headers={"location": "/c"})
        return httpx.Response(200, text="<title>Done</title>", headers={"content-type": "text/html"})
    async with _client(handler) as client:
        v = Verifier(client, max_redirects=5, tor_available=True)
        result = await v.verify(onion_url("a"), follow_redirects=True)
        assert result.state is VerifyState.REACHABLE
        assert result.title == "Done"
        assert len(result.redirect_chain) == 2


@pytest.mark.asyncio
async def test_verifier_redirect_loop_is_bounded():
    def handler(request):
        return httpx.Response(302, headers={"location": "/loop"})
    async with _client(handler) as client:
        v = Verifier(client, max_redirects=3, tor_available=True)
        result = await v.verify(onion_url("loop"), follow_redirects=True)
        assert result.state is VerifyState.REDIRECT
        assert len(result.redirect_chain) <= 5


@pytest.mark.asyncio
async def test_verifier_http_errors():
    def handler(request):
        return httpx.Response(404, text="nope")
    async with _client(handler) as client:
        result = await Verifier(client).verify(onion_url("missing"))
        assert result.state is VerifyState.HTTP_ERROR
        assert result.status_code == 404


@pytest.mark.asyncio
async def test_verifier_rate_limit_is_temporary():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "30"})
    async with _client(handler) as client:
        result = await Verifier(client).verify(onion_url(""))
        assert result.state is VerifyState.TEMPORARILY_UNAVAILABLE
        assert result.error_class == "rate_limited"


@pytest.mark.asyncio
async def test_verifier_5xx_is_temporary():
    def handler(request):
        return httpx.Response(503)
    async with _client(handler) as client:
        result = await Verifier(client).verify(onion_url(""))
        assert result.state is VerifyState.TEMPORARILY_UNAVAILABLE


@pytest.mark.asyncio
async def test_verifier_timeout_classified():
    def handler(request):
        raise httpx.ConnectTimeout("timed out")
    async with _client(handler) as client:
        result = await Verifier(client).verify(onion_url(""))
        assert result.state is VerifyState.CONNECTION_TIMEOUT


@pytest.mark.asyncio
async def test_verifier_connection_refused_classified():
    def handler(request):
        raise httpx.ConnectError("connection refused")
    async with _client(handler) as client:
        result = await Verifier(client).verify(onion_url(""))
        assert result.state is VerifyState.CONNECTION_REFUSED


@pytest.mark.asyncio
async def test_verifier_skips_onion_without_tor():
    def handler(request):  # pragma: no cover - must not be called
        raise AssertionError("network should not be touched")
    async with _client(handler) as client:
        result = await Verifier(client, tor_available=False).verify(onion_url(""))
        assert result.state is VerifyState.SKIPPED
        assert result.error_class == "tor_required"


@pytest.mark.asyncio
async def test_verifier_rejects_bad_address_without_network():
    def handler(request):  # pragma: no cover
        raise AssertionError("network should not be touched")
    async with _client(handler) as client:
        result = await Verifier(client).verify("http://shortname.onion/")
        assert result.state is VerifyState.ADDRESS_INVALID


@pytest.mark.asyncio
async def test_verifier_caps_response_size():
    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/plain"},
                              content=b"x" * 5000)
    async with _client(handler) as client:
        result = await Verifier(client, max_bytes=1000).verify(onion_url(""))
        assert result.state is VerifyState.REACHABLE
        assert result.bytes_read <= 1024
