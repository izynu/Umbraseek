"""SQLite storage for topics, sessions, results, verification and settings.

The schema is intentionally normalized enough to answer research questions
(per session, per provider, per verification state) without duplicating rows.
All writes are idempotent: results are keyed on (session_id, url) and
verification history is append-only with a monotonic timestamp.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1

DDL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    normalized TEXT NOT NULL UNIQUE,
    language TEXT NOT NULL DEFAULT 'en',
    created_at REAL NOT NULL,
    last_used_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS topic_variations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id INTEGER NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    category TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    query_syntax TEXT NOT NULL DEFAULT 'plain',
    confidence REAL NOT NULL DEFAULT 1.0,
    selected INTEGER NOT NULL DEFAULT 1,
    origin TEXT NOT NULL DEFAULT 'generated',
    UNIQUE(topic_id, text)
);

CREATE TABLE IF NOT EXISTS topic_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    topic_text TEXT NOT NULL,
    variations_json TEXT NOT NULL,
    excluded_json TEXT NOT NULL DEFAULT '[]',
    languages_json TEXT NOT NULL DEFAULT '["en"]',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    topic TEXT NOT NULL,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at REAL NOT NULL,
    finished_at REAL,
    providers_json TEXT NOT NULL DEFAULT '[]',
    variations_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT NOT NULL DEFAULT '{}',
    stats_json TEXT NOT NULL DEFAULT '{}',
    error TEXT,
    notes TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sessions_status ON sessions(status, started_at DESC);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    host TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL,
    discovery_query TEXT NOT NULL DEFAULT '',
    onion_status TEXT NOT NULL DEFAULT 'not_onion',
    is_onion INTEGER NOT NULL DEFAULT 0,
    category TEXT NOT NULL DEFAULT 'uncategorized',
    relevance_score REAL NOT NULL DEFAULT 0.0,
    relevance_json TEXT NOT NULL DEFAULT '{}',
    first_seen_at REAL NOT NULL,
    last_checked_at REAL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    duplicate_of INTEGER,
    UNIQUE(session_id, url)
);
CREATE INDEX IF NOT EXISTS idx_results_session ON results(session_id);
CREATE INDEX IF NOT EXISTS idx_results_host ON results(host);
CREATE INDEX IF NOT EXISTS idx_results_category ON results(category);

CREATE TABLE IF NOT EXISTS verification (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    result_id INTEGER REFERENCES results(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    state TEXT NOT NULL,
    status_code INTEGER,
    final_url TEXT,
    redirect_chain_json TEXT NOT NULL DEFAULT '[]',
    elapsed_ms INTEGER,
    error_class TEXT,
    error_detail TEXT,
    checked_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_verification_url ON verification(url, checked_at DESC);

CREATE TABLE IF NOT EXISTS crawl_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    origin_url TEXT,
    depth INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'discovered',
    discovered_at REAL NOT NULL,
    fetched_at REAL,
    title TEXT NOT NULL DEFAULT '',
    topic_hits INTEGER NOT NULL DEFAULT 0,
    UNIQUE(session_id, url)
);

CREATE TABLE IF NOT EXISTS crawl_edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    from_url TEXT NOT NULL,
    to_url TEXT NOT NULL,
    UNIQUE(session_id, from_url, to_url)
);

CREATE TABLE IF NOT EXISTS providers (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    health TEXT NOT NULL DEFAULT 'not_tested',
    last_checked_at REAL,
    last_success_at REAL,
    failure_reason TEXT NOT NULL DEFAULT '',
    capabilities_json TEXT NOT NULL DEFAULT '[]',
    config_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    level TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '',
    message TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, at);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    created_at REAL NOT NULL,
    bytes INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def now() -> float:
    return time.time()


@dataclass
class SessionRow:
    id: str
    kind: str
    topic: str
    mode: str
    status: str
    started_at: float
    finished_at: float | None
    providers: list[str]
    variations: list[str]
    config: dict[str, Any]
    stats: dict[str, Any]
    error: str | None
    notes: str


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # One connection is shared by the TUI thread and dashboard worker
        # threads. A re-entrant lock serializes access so a transaction cannot
        # interleave with a read from another thread.
        self._lock = threading.RLock()
        # check_same_thread=False: the FastAPI dashboard calls the same Database
        # from a worker thread while the TUI uses it from the main thread. All
        # access goes through this one connection, and every write is wrapped in
        # an explicit transaction, so the serialization is already in place.
        self._conn = sqlite3.connect(str(self.path), timeout=30.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(DDL)
        self._migrate()
        self._seed()

    def _migrate(self) -> None:
        row = self.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        if row is None:
            self.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
        else:
            version = int(row["value"])
            if version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema {version} is newer than this application ({SCHEMA_VERSION}); update Umbraseek"
                )
        self.execute(
            "INSERT INTO meta(key, value) VALUES('app_version', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ("1.0.0",),
        )
        self.conn.commit()

    def _seed(self) -> None:
        """Ensure every registered provider has a row, without inventing health.

        ahmia is enabled by default: it is the one provider that was verified to
        work and whose index supports full text search. Everything else starts
        disabled so a user turns it on deliberately.
        """
        try:
            from ..providers.registry import all_providers

            names = list(all_providers())
        except Exception:
            names = []
        defaults_on = {"ahmia"}
        for name in names:
            self.execute(
                "INSERT OR IGNORE INTO providers(name, enabled, health) VALUES(?, ?, 'not_tested')",
                (name, 1 if name in defaults_on else 0),
            )
        self.conn.commit()

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # ---- topics -------------------------------------------------------
    def upsert_topic(self, text: str, language: str = "en") -> int:
        normalized = " ".join(text.lower().split())
        ts = now()
        with self.tx() as c:
            row = c.execute("SELECT id FROM topics WHERE normalized=?", (normalized,)).fetchone()
            if row:
                c.execute("UPDATE topics SET last_used_at=? WHERE id=?", (ts, row["id"]))
                return int(row["id"])
            cur = c.execute(
                "INSERT INTO topics(text, normalized, language, created_at, last_used_at) VALUES(?,?,?,?,?)",
                (text.strip(), normalized, language, ts, ts),
            )
            return int(cur.lastrowid)

    def save_variations(self, topic_id: int, variations: list[dict[str, Any]]) -> None:
        with self.tx() as c:
            for v in variations:
                c.execute(
                    "INSERT INTO topic_variations(topic_id, text, category, rationale, query_syntax, confidence, selected, origin)"
                    " VALUES(?,?,?,?,?,?,?,?)"
                    " ON CONFLICT(topic_id, text) DO UPDATE SET category=excluded.category, rationale=excluded.rationale, confidence=excluded.confidence",
                    (
                        topic_id,
                        v["text"],
                        v.get("category", "related"),
                        v.get("rationale", ""),
                        v.get("syntax", "plain"),
                        float(v.get("confidence", 1.0)),
                        1 if v.get("selected", True) else 0,
                        v.get("origin", "generated"),
                    ),
                )

    def variations_for_topic(self, topic_id: int) -> list[dict[str, Any]]:
        rows = self.execute(
            "SELECT * FROM topic_variations WHERE topic_id=? ORDER BY category, id", (topic_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def save_profile(self, name: str, topic_text: str, variations: list[str], excluded: list[str], languages: list[str]) -> int:
        ts = now()
        with self.tx() as c:
            c.execute(
                "INSERT INTO topic_profiles(name, topic_text, variations_json, excluded_json, languages_json, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?)"
                " ON CONFLICT(name) DO UPDATE SET topic_text=excluded.topic_text, variations_json=excluded.variations_json,"
                " excluded_json=excluded.excluded_json, languages_json=excluded.languages_json, updated_at=excluded.updated_at",
                (name, topic_text, json.dumps(variations), json.dumps(excluded), json.dumps(languages), ts, ts),
            )
            row = c.execute("SELECT id FROM topic_profiles WHERE name=?", (name,)).fetchone()
            return int(row["id"])

    def list_profiles(self) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM topic_profiles ORDER BY updated_at DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["variations"] = json.loads(d.pop("variations_json"))
            d["excluded"] = json.loads(d.pop("excluded_json"))
            d["languages"] = json.loads(d.pop("languages_json"))
            out.append(d)
        return out

    # ---- sessions -----------------------------------------------------
    def create_session(self, session_id: str, kind: str, topic: str, mode: str,
                       providers: list[str], variations: list[str], config: dict[str, Any]) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO sessions(id, kind, topic, mode, status, started_at, providers_json, variations_json, config_json)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (session_id, kind, topic, mode, "running", now(), json.dumps(providers), json.dumps(variations), json.dumps(config)),
            )

    def update_session(self, session_id: str, **fields: Any) -> None:
        allowed = {"status", "finished_at", "error", "notes", "stats_json"}
        sets, vals = [], []
        for key, value in fields.items():
            if key not in allowed:
                raise ValueError(f"cannot update session field {key}")
            sets.append(f"{key}=?")
            vals.append(json.dumps(value) if key == "stats_json" else value)
        if not sets:
            return
        vals.append(session_id)
        with self.tx() as c:
            c.execute(f"UPDATE sessions SET {', '.join(sets)} WHERE id=?", vals)

    def get_session(self, session_id: str) -> SessionRow | None:
        r = self.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not r:
            return None
        return SessionRow(
            id=r["id"], kind=r["kind"], topic=r["topic"], mode=r["mode"], status=r["status"],
            started_at=r["started_at"], finished_at=r["finished_at"],
            providers=json.loads(r["providers_json"]), variations=json.loads(r["variations_json"]),
            config=json.loads(r["config_json"] or "{}"), stats=json.loads(r["stats_json"] or "{}"),
            error=r["error"], notes=r["notes"],
        )

    def list_sessions(self, status: str | None = None, limit: int = 100) -> list[SessionRow]:
        if status:
            rows = self.execute("SELECT * FROM sessions WHERE status=? ORDER BY started_at DESC LIMIT ?", (status, limit)).fetchall()
        else:
            rows = self.execute("SELECT * FROM sessions ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            out.append(SessionRow(
                id=r["id"], kind=r["kind"], topic=r["topic"], mode=r["mode"], status=r["status"],
                started_at=r["started_at"], finished_at=r["finished_at"],
                providers=json.loads(r["providers_json"]), variations=json.loads(r["variations_json"]),
                config=json.loads(r["config_json"] or "{}"), stats=json.loads(r["stats_json"] or "{}"),
                error=r["error"], notes=r["notes"],
            ))
        return out

    def delete_session(self, session_id: str) -> bool:
        with self.tx() as c:
            cur = c.execute("DELETE FROM sessions WHERE id=?", (session_id,))
            return cur.rowcount > 0

    # ---- results ------------------------------------------------------
    def add_result(self, session_id: str, url: str, host: str, provider: str,
                   title: str = "", description: str = "", discovery_query: str = "",
                   onion_status: str = "not_onion", is_onion: int = 0, **extra: Any) -> int:
        """Insert a result idempotently; on conflict return the existing id."""
        ts = now()
        with self.tx() as c:
            c.execute(
                "INSERT INTO results(session_id, url, host, title, description, provider, discovery_query, onion_status, is_onion, first_seen_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(session_id, url) DO UPDATE SET"
                "  title=CASE WHEN excluded.title != '' THEN excluded.title ELSE results.title END,"
                "  description=CASE WHEN excluded.description != '' THEN excluded.description ELSE results.description END,"
                "  provider=CASE WHEN results.provider='' THEN excluded.provider ELSE results.provider END",
                (session_id, url, host, title, description, provider, discovery_query, onion_status, is_onion, ts),
            )
            row = c.execute("SELECT id FROM results WHERE session_id=? AND url=?", (session_id, url)).fetchone()
            return int(row["id"])

    def update_result(self, result_id: int, **fields: Any) -> None:
        allowed = {
            "title", "description", "category", "relevance_score", "relevance_json",
            "last_checked_at", "metadata_json", "duplicate_of", "onion_status", "is_onion",
        }
        sets, vals = [], []
        for key, value in fields.items():
            if key not in allowed:
                raise ValueError(f"cannot update result field {key}")
            sets.append(f"{key}=?")
            vals.append(json.dumps(value) if key in {"relevance_json", "metadata_json"} else value)
        if not sets:
            return
        vals.append(result_id)
        with self.tx() as c:
            c.execute(f"UPDATE results SET {', '.join(sets)} WHERE id=?", vals)

    def results_for_session(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM results WHERE session_id=? ORDER BY relevance_score DESC, id", (session_id,)).fetchall()
        return [self._result_dict(r) for r in rows]

    def _result_dict(self, r: sqlite3.Row) -> dict[str, Any]:
        d = dict(r)
        d["relevance"] = json.loads(d.pop("relevance_json") or "{}")
        d["metadata"] = json.loads(d.pop("metadata_json") or "{}")
        return d

    def get_result(self, result_id: int) -> dict[str, Any] | None:
        r = self.execute("SELECT * FROM results WHERE id=?", (result_id,)).fetchone()
        return self._result_dict(r) if r else None

    def all_results(self, limit: int = 500) -> list[dict[str, Any]]:
        rows = self.execute(
            "SELECT r.*, s.topic AS session_topic FROM results r JOIN sessions s ON s.id=r.session_id"
            " ORDER BY r.first_seen_at DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = self._result_dict(r)
            d["session_topic"] = d.pop("session_topic", "")
            out.append(d)
        return out

    def result_counts(self, session_id: str | None = None) -> dict[str, int]:
        where = "WHERE session_id=?" if session_id else ""
        params: tuple[Any, ...] = (session_id,) if session_id else ()
        row = self.execute(
            f"SELECT COUNT(*) AS total, COALESCE(SUM(is_onion), 0) AS onions,"
            f" COALESCE(SUM(CASE WHEN category='duplicate' THEN 1 ELSE 0 END), 0) AS duplicates FROM results {where}",
            params,
        ).fetchone()
        return {"total": row["total"] or 0, "onions": row["onions"] or 0, "duplicates": row["duplicates"] or 0}

    def duplicate_candidates(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.execute(
            "SELECT host, GROUP_CONCAT(url, '|') AS urls, COUNT(*) AS n FROM results"
            " WHERE session_id=? GROUP BY host HAVING n > 1 ORDER BY n DESC", (session_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ---- verification -------------------------------------------------
    def add_verification(self, result_id: int | None, url: str, state: str,
                         status_code: int | None = None, final_url: str | None = None,
                         redirect_chain: list[str] | None = None, elapsed_ms: int | None = None,
                         error_class: str | None = None, error_detail: str | None = None) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO verification(result_id, url, state, status_code, final_url, redirect_chain_json, elapsed_ms, error_class, error_detail, checked_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (result_id, url, state, status_code, final_url, json.dumps(redirect_chain or []), elapsed_ms, error_class, error_detail, now()),
            )
            return int(cur.lastrowid)

    def verification_for_result(self, result_id: int) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM verification WHERE result_id=? ORDER BY checked_at DESC", (result_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["redirect_chain"] = json.loads(d.pop("redirect_chain_json") or "[]")
            out.append(d)
        return out

    def latest_verification_map(self, session_id: str) -> dict[int, dict[str, Any]]:
        rows = self.execute(
            "SELECT v.* FROM verification v"
            " JOIN (SELECT result_id, MAX(id) AS mid FROM verification WHERE result_id IS NOT NULL GROUP BY result_id) m"
            "   ON m.mid = v.id"
            " JOIN results r ON r.id = v.result_id WHERE r.session_id=?",
            (session_id,),
        ).fetchall()
        out: dict[int, dict[str, Any]] = {}
        for r in rows:
            d = dict(r)
            d["redirect_chain"] = json.loads(d.pop("redirect_chain_json") or "[]")
            out[int(d["result_id"])] = d
        return out

    def verification_counts(self, session_id: str) -> dict[str, int]:
        rows = self.execute(
            "SELECT v.state, COUNT(*) AS n FROM verification v"
            " JOIN (SELECT result_id, MAX(id) AS mid FROM verification WHERE result_id IS NOT NULL GROUP BY result_id) m"
            "   ON m.mid = v.id"
            " JOIN results r ON r.id = v.result_id WHERE r.session_id=? GROUP BY v.state",
            (session_id,),
        ).fetchall()
        return {r["state"]: r["n"] for r in rows}

    # ---- crawl --------------------------------------------------------
    def add_crawl_node(self, session_id: str, url: str, origin_url: str | None, depth: int) -> bool:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO crawl_nodes(session_id, url, origin_url, depth, discovered_at) VALUES(?,?,?,?,?)"
                " ON CONFLICT(session_id, url) DO NOTHING",
                (session_id, url, origin_url, depth, now()),
            )
            return cur.rowcount > 0

    def mark_crawl_node(self, session_id: str, url: str, state: str, title: str = "", topic_hits: int = 0) -> None:
        with self.tx() as c:
            c.execute(
                "UPDATE crawl_nodes SET state=?, fetched_at=?, title=?, topic_hits=? WHERE session_id=? AND url=?",
                (state, now(), title, topic_hits, session_id, url),
            )

    def crawl_nodes(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.execute(
            "SELECT * FROM crawl_nodes WHERE session_id=? ORDER BY depth, id", (session_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def add_crawl_edge(self, session_id: str, from_url: str, to_url: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT OR IGNORE INTO crawl_edges(session_id, from_url, to_url) VALUES(?,?,?)",
                (session_id, from_url, to_url),
            )

    # ---- providers ----------------------------------------------------
    def set_provider_state(self, name: str, enabled: bool | None = None, health: str | None = None,
                           failure_reason: str | None = None, success: bool = False,
                           capabilities: list[str] | None = None) -> None:
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO providers(name) VALUES(?)", (name,))
            if enabled is not None:
                c.execute("UPDATE providers SET enabled=? WHERE name=?", (1 if enabled else 0, name))
            if health is not None:
                c.execute("UPDATE providers SET health=?, last_checked_at=? WHERE name=?", (health, now(), name))
            if failure_reason is not None:
                c.execute("UPDATE providers SET failure_reason=? WHERE name=?", (failure_reason, name))
            if success:
                c.execute("UPDATE providers SET last_success_at=?, health='operational', failure_reason='' WHERE name=?", (now(), name))
            if capabilities is not None:
                c.execute("UPDATE providers SET capabilities_json=? WHERE name=?", (json.dumps(capabilities), name))

    def providers(self) -> list[dict[str, Any]]:
        rows = self.execute("SELECT * FROM providers ORDER BY name").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["enabled"] = bool(d["enabled"])
            d["capabilities"] = json.loads(d.pop("capabilities_json") or "[]")
            d["config"] = json.loads(d.pop("config_json") or "{}")
            out.append(d)
        return out

    # ---- events -------------------------------------------------------
    def log_event(self, session_id: str | None, level: str, stage: str, message: str) -> None:
        with self.tx() as c:
            c.execute(
                "INSERT INTO events(session_id, level, stage, message, at) VALUES(?,?,?,?,?)",
                (session_id, level, stage, message, now()),
            )

    def events(self, session_id: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        if session_id:
            rows = self.execute("SELECT * FROM events WHERE session_id=? ORDER BY id DESC LIMIT ?", (session_id, limit)).fetchall()
        else:
            rows = self.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ---- reports ------------------------------------------------------
    def add_report(self, session_id: str, kind: str, path: str, size: int) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO reports(session_id, kind, path, created_at, bytes) VALUES(?,?,?,?,?)",
                (session_id, kind, path, now(), size),
            )
            return int(cur.lastrowid)

    def reports(self, session_id: str | None = None) -> list[dict[str, Any]]:
        if session_id:
            rows = self.execute("SELECT * FROM reports WHERE session_id=? ORDER BY created_at DESC", (session_id,)).fetchall()
        else:
            rows = self.execute("SELECT * FROM reports ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]

    # ---- maintenance --------------------------------------------------
    def integrity_check(self) -> tuple[bool, str]:
        row = self.execute("PRAGMA integrity_check").fetchone()
        return (row[0] == "ok", row[0])

    def backup(self, destination: Path) -> Path:
        destination.parent.mkdir(parents=True, exist_ok=True)
        target = sqlite3.connect(str(destination))
        try:
            self._conn.backup(target)
        finally:
            target.close()
        return destination

    def counts(self) -> dict[str, int]:
        tables = ["topics", "sessions", "results", "verification", "crawl_nodes", "reports", "events"]
        out = {}
        for t in tables:
            out[t] = self.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        return out
