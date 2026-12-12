import json
import sqlite3
import tempfile
from pathlib import Path

import pytest

from umbraseek.database.db import SCHEMA_VERSION, Database


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()


def test_schema_created(db):
    ok, detail = db.integrity_check()
    assert ok, detail
    tables = {r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for expected in ("sessions", "results", "verification", "topics", "topic_variations",
                     "crawl_nodes", "providers", "events", "reports"):
        assert expected in tables


def test_providers_seeded_with_only_ahmia_enabled(db):
    rows = {r["name"]: r for r in db.providers()}
    assert "ahmia" in rows
    assert rows["ahmia"]["enabled"] is True
    for name, row in rows.items():
        if name != "ahmia":
            assert row["enabled"] is False
        # Health is never invented at seed time.
        assert row["health"] == "not_tested"


def test_topic_upsert_is_idempotent(db):
    a = db.upsert_topic("Cybersecurity Research")
    b = db.upsert_topic("  cybersecurity   research ")
    assert a == b
    assert db.conn.execute("SELECT COUNT(*) FROM topics").fetchone()[0] == 1


def test_variations_are_deduplicated(db):
    tid = db.upsert_topic("topic")
    db.save_variations(tid, [{"text": "a", "category": "synonym", "rationale": "r"}])
    db.save_variations(tid, [{"text": "a", "category": "narrower", "rationale": "r2"}])
    rows = db.variations_for_topic(tid)
    assert len(rows) == 1
    assert rows[0]["category"] == "narrower"


def test_profile_round_trip(db):
    db.save_profile("p1", "topic", ["a", "b"], ["skip"], ["en", "de"])
    profiles = db.list_profiles()
    assert profiles[0]["name"] == "p1"
    assert profiles[0]["variations"] == ["a", "b"]
    assert profiles[0]["excluded"] == ["skip"]


def test_session_lifecycle(db):
    db.create_session("s1", "search_scan", "topic", "full", ["ahmia"], ["q1"], {})
    session = db.get_session("s1")
    assert session.status == "running"
    db.update_session("s1", status="completed", finished_at=1.0, stats_json={"n": 1})
    session = db.get_session("s1")
    assert session.status == "completed"
    assert session.stats == {"n": 1}


def test_update_session_rejects_unknown_field(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    with pytest.raises(ValueError):
        db.update_session("s1", not_a_column="x")


def test_result_insert_is_idempotent_and_merges(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    id1 = db.add_result("s1", "http://a.onion", "a.onion", "ahmia", title="First")
    id2 = db.add_result("s1", "http://a.onion", "a.onion", "ahmia", title="Second", description="d")
    assert id1 == id2
    rows = db.results_for_session("s1")
    assert len(rows) == 1
    assert rows[0]["title"] == "Second"
    assert rows[0]["description"] == "d"


def test_results_isolated_per_session(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    db.create_session("s2", "k", "t", "m", [], [], {})
    db.add_result("s1", "http://a.onion", "a.onion", "p")
    db.add_result("s2", "http://a.onion", "a.onion", "p")
    assert db.result_counts("s1")["total"] == 1
    assert db.result_counts("s2")["total"] == 1


def test_verification_history_append_only(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    rid = db.add_result("s1", "http://a.onion", "a.onion", "p")
    db.add_verification(rid, "http://a.onion", "reachable", 200)
    db.add_verification(rid, "http://a.onion", "timeout")
    history = db.verification_for_result(rid)
    assert len(history) == 2
    latest = db.latest_verification_map("s1")[rid]
    assert latest["state"] == "timeout"
    assert db.verification_counts("s1") == {"timeout": 1}


def test_result_counts(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    db.add_result("s1", "http://a.onion", "a.onion", "p", is_onion=1)
    db.add_result("s1", "http://b.com", "b.com", "p")
    counts = db.result_counts("s1")
    assert counts == {"total": 2, "onions": 1, "duplicates": 0}


def test_cascade_delete(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    rid = db.add_result("s1", "http://a.onion", "a.onion", "p")
    db.add_verification(rid, "http://a.onion", "reachable", 200)
    db.delete_session("s1")
    assert db.get_session("s1") is None
    assert db.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0] == 0
    assert db.conn.execute("SELECT COUNT(*) FROM verification").fetchone()[0] == 0


def test_crawl_nodes_and_edges(db):
    db.create_session("s1", "k", "t", "m", [], [], {})
    assert db.add_crawl_node("s1", "http://a.onion", None, 0) is True
    assert db.add_crawl_node("s1", "http://a.onion", None, 0) is False
    db.mark_crawl_node("s1", "http://a.onion", "fetched", title="T", topic_hits=2)
    nodes = db.crawl_nodes("s1")
    assert nodes[0]["state"] == "fetched"
    assert nodes[0]["topic_hits"] == 2


def test_backup_produces_usable_copy(db, tmp_path):
    db.create_session("s1", "k", "t", "m", [], [], {})
    target = tmp_path / "backup.db"
    db.backup(target)
    copy = sqlite3.connect(target)
    try:
        assert copy.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    finally:
        copy.close()


def test_schema_version_recorded(db):
    row = db.conn.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    assert int(row[0]) == SCHEMA_VERSION


def test_refuses_newer_schema(tmp_path):
    path = tmp_path / "future.db"
    Database(path).close()
    conn = sqlite3.connect(path)
    conn.execute("UPDATE meta SET value='999' WHERE key='schema_version'")
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError):
        Database(path)


def test_threaded_access_is_safe(db):
    import threading

    db.create_session("s1", "k", "t", "m", [], [], {})
    errors = []

    def writer(n):
        try:
            db.add_result("s1", f"http://h{n}.onion", f"h{n}.onion", "p")
            db.add_verification(None, f"http://h{n}.onion", "reachable", 200)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert db.result_counts("s1")["total"] == 20
