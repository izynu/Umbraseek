import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from umbraseek.config.settings import Settings
from umbraseek.dashboard.api import create_app
from umbraseek.database.db import Database
from umbraseek.jobs.manager import JobManager


@pytest.fixture
def client(tmp_path):
    settings = Settings()
    settings.dashboard.host = "127.0.0.1"
    db = Database(tmp_path / "t.db")
    app = create_app(settings, db, JobManager())
    return TestClient(app), db


def test_health(client):
    c, db = client
    r = c.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_index_served(client):
    c, _ = client
    r = c.get("/")
    assert r.status_code == 200
    assert "Umbraseek" in r.text
    assert "app.js" in r.text


def test_static_assets(client):
    c, _ = client
    assert c.get("/static/app.css").status_code == 200
    assert c.get("/static/app.js").status_code == 200
    assert c.get("/static/favicon.svg").status_code == 200


def test_providers_listing(client):
    c, _ = client
    rows = c.get("/api/providers").json()
    names = {r["name"] for r in rows}
    assert {"ahmia", "tor66", "onionland"} <= names
    ahmia = next(r for r in rows if r["name"] == "ahmia")
    assert ahmia["enabled"] is True
    assert ahmia["health"] == "not_tested"
    assert ahmia["requires_tor"] is True


def test_enable_disable(client):
    c, db = client
    c.post("/api/providers/tor66/enable")
    rows = {r["name"]: r for r in c.get("/api/providers").json()}
    assert rows["tor66"]["enabled"] is True
    c.post("/api/providers/tor66/disable")
    rows = {r["name"]: r for r in c.get("/api/providers").json()}
    assert rows["tor66"]["enabled"] is False


def test_unknown_provider_rejected(client):
    c, _ = client
    assert c.post("/api/providers/nope/enable").status_code == 404
    assert c.post("/api/providers/ahmia/explode").status_code == 400


def test_topic_variations(client):
    c, _ = client
    r = c.post("/api/topic/variations", json={"topic": "cybersecurity research", "max_variations": 6})
    assert r.status_code == 200
    body = r.json()
    assert len(body["variations"]) <= 6
    assert all("rationale" in v for v in body["variations"])


def test_topic_validation(client):
    c, _ = client
    assert c.post("/api/topic/variations", json={"topic": ""}).status_code == 422


def test_session_and_results_include_verification(client):
    c, db = client
    db.create_session("s1", "k", "topic", "m", ["ahmia"], [], {})
    rid = db.add_result("s1", "http://a.onion", "a.onion", "ahmia", title="T")
    db.add_verification(rid, "http://a.onion", "reachable", 200)
    r = c.get("/api/results?session=s1")
    assert r.status_code == 200
    rows = r.json()
    assert rows[0]["verification"]["state"] == "reachable"
    detail = c.get("/api/sessions/s1").json()
    assert detail["verification"] == {"reachable": 1}


def test_missing_session_404(client):
    c, _ = client
    assert c.get("/api/sessions/nope").status_code == 404


def test_token_enforced(tmp_path):
    settings = Settings()
    db = Database(tmp_path / "t.db")
    app = create_app(settings, db, JobManager(), token="secret")
    c = TestClient(app)
    assert c.get("/api/sessions").status_code == 401
    assert c.get("/api/sessions", headers={"x-umbraseek-token": "secret"}).status_code == 200
    assert c.get("/api/sessions?token=secret").status_code == 200
    assert c.get("/api/sessions?token=wrong").status_code == 401
    # Health stays open so uptime checks work without a token.
    assert c.get("/api/health").status_code == 200


def test_export_endpoint(client):
    c, db = client
    db.create_session("s1", "k", "topic", "m", [], [], {})
    db.add_result("s1", "http://a.onion", "a.onion", "p", title="T")
    r = c.post("/api/export/s1/json")
    assert r.status_code == 200
    path = Path(r.json()["path"])
    assert path.exists()
    assert c.post("/api/export/nope/json").status_code == 404
    assert c.post("/api/export/s1/exe").status_code == 400


def test_cancel_unknown_job(client):
    c, _ = client
    assert c.post("/api/jobs/nope/cancel").status_code == 404
