"""Local dashboard API.

The dashboard is a view over the same Database and JobManager the TUI uses. It
adds no search logic of its own: every mutation goes through the workflow
functions in `umbraseek.app.workflow`.

Access model: binds to 127.0.0.1 by default. If a token is configured, all API
routes require it. Remote binding is opt-in and prints a warning.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..config.settings import APP_VERSION, Settings
from ..database.db import Database
from ..jobs.manager import EventKind, JobEvent, JobManager
from ..providers.registry import provider_metadata
from ..topic_intelligence.engine import TopicEngine
from ..tor.manager import TorManager


STATIC_DIR = Path(__file__).parent / "static"


class SearchRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=400)
    variations: list[str] = []
    providers: list[str] = []
    limit: int = Field(default=10, ge=1, le=100)
    verify: bool = True


class TopicRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=400)
    max_variations: int = Field(default=20, ge=1, le=60)
    include_questions: bool = True
    excluded: list[str] = []


class CreateResponse(BaseModel):
    job_id: str


def create_app(settings: Settings | None = None, db: Database | None = None,
               jobs: JobManager | None = None, token: str = "") -> FastAPI:
    settings = settings or Settings.load()
    settings.ensure_dirs()
    db = db or Database(settings.db_path)
    jobs = jobs or JobManager()
    engine = TopicEngine()
    tor_holder: dict[str, Any] = {"status": None}

    app = FastAPI(
        title="Umbraseek dashboard",
        version=APP_VERSION,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )
    app.state.settings = settings
    app.state.db = db
    app.state.jobs = jobs
    app.state.token = token or settings.dashboard.token
    app.state.tor_status = None

    def require_token(request: Request) -> None:
        expected = app.state.token
        if not expected:
            return
        provided = request.headers.get("x-umbraseek-token") or request.query_params.get("token")
        if provided != expected:
            raise HTTPException(status_code=401, detail="invalid or missing token")

    async def ensure_tor():
        if app.state.tor_status is None:
            manager = TorManager(settings)
            app.state.tor_status = await manager.ensure()
        return app.state.tor_status

    @app.get("/api/health")
    async def health():
        ok, detail = db.integrity_check()
        return {
            "status": "ok" if ok else "degraded",
            "version": APP_VERSION,
            "database": detail,
            "counts": db.counts(),
        }

    @app.get("/api/sessions", dependencies=[Depends(require_token)])
    async def list_sessions(status: str | None = None, limit: int = 50):
        sessions = db.list_sessions(status=status, limit=limit)
        return [
            {
                "id": s.id, "kind": s.kind, "topic": s.topic, "status": s.status,
                "started_at": s.started_at, "finished_at": s.finished_at,
                "providers": s.providers,
                "counts": db.result_counts(s.id),
            }
            for s in sessions
        ]

    @app.get("/api/sessions/{session_id}", dependencies=[Depends(require_token)])
    async def get_session(session_id: str):
        session = db.get_session(session_id)
        if session is None:
            raise HTTPException(404, "no such session")
        return {
            "id": session.id, "kind": session.kind, "topic": session.topic,
            "status": session.status, "started_at": session.started_at,
            "finished_at": session.finished_at, "providers": session.providers,
            "variations": session.variations, "stats": session.stats,
            "counts": db.result_counts(session_id),
            "verification": db.verification_counts(session_id),
            "results": _with_verification(db, session_id),
        }

    @app.post("/api/topic/variations", dependencies=[Depends(require_token)])
    async def topic_variations(body: TopicRequest):
        ctx = engine.generate(
            body.topic, max_variations=body.max_variations,
            include_questions=body.include_questions, excluded=body.excluded,
        )
        return {"topic": ctx.topic, "variations": [v.as_dict() for v in ctx.variations]}

    @app.get("/api/providers", dependencies=[Depends(require_token)])
    async def providers():
        rows = {p["name"]: p for p in db.providers()}
        out = []
        for meta in provider_metadata():
            row = rows.get(meta["name"], {})
            out.append({
                **meta,
                "enabled": bool(row.get("enabled")),
                "health": row.get("health", "not_tested"),
                "last_checked_at": row.get("last_checked_at"),
                "failure_reason": row.get("failure_reason", ""),
            })
        return out

    @app.post("/api/providers/{name}/{action}", dependencies=[Depends(require_token)])
    async def provider_action(name: str, action: str):
        if name not in {m["name"] for m in provider_metadata()}:
            raise HTTPException(404, "unknown provider")
        if action == "enable":
            db.set_provider_state(name, enabled=True)
            db.conn.execute("UPDATE providers SET health='not_tested' WHERE name=?", (name,))
            db.conn.commit()
        elif action == "disable":
            db.set_provider_state(name, enabled=False)
            db.conn.execute("UPDATE providers SET health='disabled' WHERE name=?", (name,))
            db.conn.commit()
        else:
            raise HTTPException(400, "action must be enable or disable")
        return {"name": name, "action": action}

    @app.post("/api/search", response_model=CreateResponse, dependencies=[Depends(require_token)])
    async def start_search(body: SearchRequest):
        from ..app.workflow import ResearchRunner, WorkflowOptions

        status = await ensure_tor()
        providers = body.providers or [p["name"] for p in db.providers() if p["enabled"]]
        if not providers:
            raise HTTPException(400, "no providers enabled")
        job = jobs.create("dashboard", body.topic)
        options = WorkflowOptions(
            topic=body.topic, variations=body.variations, providers=providers,
            per_provider_limit=body.limit, verify=body.verify,
            generate_variations=not body.variations,
        )
        runner = ResearchRunner(settings, db, tor_status=status)

        async def run():
            await jobs.run(job, lambda j: runner.run(j, options))

        asyncio.create_task(run())
        return {"job_id": job.id}

    @app.get("/api/jobs/{job_id}", dependencies=[Depends(require_token)])
    async def job_status(job_id: str):
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "no such job")
        return job.summary()

    @app.get("/api/jobs/{job_id}/events", dependencies=[Depends(require_token)])
    async def job_events(job_id: str):
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "no such job")

        queue: asyncio.Queue[JobEvent | None] = asyncio.Queue()

        def listener(event: JobEvent) -> None:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        job.subscribe(listener)

        async def stream():
            # Replay what already happened so a late subscriber is not blind.
            for stage in job.stages:
                yield _sse({"kind": "stage_replay", "stage": stage.name, "label": stage.label,
                            "status": stage.status})
            yield _sse({"kind": "snapshot", "summary": job.summary()})
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                yield _sse({
                    "kind": event.kind.value, "stage": event.stage,
                    "message": event.message, "level": event.level, "data": event.data,
                    "at": event.at,
                })
                if event.kind in (EventKind.JOB_FINISHED, EventKind.JOB_CANCELLED):
                    break

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/api/jobs/{job_id}/cancel", dependencies=[Depends(require_token)])
    async def cancel_job(job_id: str):
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "no such job")
        job.cancel()
        return {"job_id": job_id, "cancelled": True}

    @app.get("/api/results", dependencies=[Depends(require_token)])
    async def results(session: str | None = None, limit: int = 200):
        if session:
            rows = db.results_for_session(session)
            latest = db.latest_verification_map(session)
            for row in rows:
                obs = latest.get(row["id"])
                row["verification"] = {
                    "state": obs["state"],
                    "status_code": obs["status_code"],
                    "checked_at": obs["checked_at"],
                } if obs else None
        else:
            rows = db.all_results(limit)
            for row in rows:
                row["verification"] = None
        return rows[:limit]

    @app.get("/api/verification/{session_id}", dependencies=[Depends(require_token)])
    async def verification(session_id: str):
        return db.verification_counts(session_id)

    @app.post("/api/export/{session_id}/{fmt}", dependencies=[Depends(require_token)])
    async def export(session_id: str, fmt: str):
        from ..exports import export_session

        if db.get_session(session_id) is None:
            raise HTTPException(404, "no such session")
        if fmt not in ("json", "csv", "markdown", "html"):
            raise HTTPException(400, "unsupported format")
        path = export_session(db, session_id, fmt, settings.exports_dir)
        return {"path": str(path), "bytes": path.stat().st_size}

    @app.get("/api/logs", dependencies=[Depends(require_token)])
    async def logs(limit: int = 100):
        return db.events(limit=limit)

    @app.get("/api/settings", dependencies=[Depends(require_token)])
    async def get_settings():
        data = settings.to_dict()
        data["home"] = str(settings.home)
        data["db_path"] = str(settings.db_path)
        return data

    @app.get("/")
    async def index():
        target = STATIC_DIR / "index.html"
        if not target.exists():
            return JSONResponse({"detail": "dashboard assets not installed", "api": "/api/health"}, status_code=503)
        return FileResponse(target)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    return app


def _with_verification(db, session_id: str) -> list[dict[str, Any]]:
    rows = db.results_for_session(session_id)
    latest = db.latest_verification_map(session_id)
    for row in rows:
        obs = latest.get(row["id"])
        row["verification"] = {
            "state": obs["state"], "status_code": obs["status_code"],
            "checked_at": obs["checked_at"],
        } if obs else None
    return rows


def _sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def serve(host: str = "127.0.0.1", port: int = 8731, token: str = "") -> None:
    import uvicorn

    settings = Settings.load()
    app = create_app(settings, token=token)
    if host not in ("127.0.0.1", "localhost", "::1") and not (token or settings.dashboard.token):
        raise SystemExit(
            "refusing to bind the dashboard to a non-local address without a token.\n"
            "set dashboard.token in the configuration, or pass --token."
        )
    uvicorn.run(app, host=host, port=port, log_level="warning")
