"""Event-driven job manager.

A Job owns a workflow run: its stages, its counters, its event stream and its
cancellation. The TUI and the web dashboard both subscribe to the same job
events; neither contains search logic of its own.

Events are plain dataclasses so a subscriber can be a Textual widget, an SSE
writer, or a test recorder without adaptation. Every counter shown in the UI
is updated from a real event, never from an estimate.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable


class EventKind(str, Enum):
    JOB_STARTED = "job_started"
    STAGE_STARTED = "stage_started"
    STAGE_FINISHED = "stage_finished"
    PROVIDER_STARTED = "provider_started"
    PROVIDER_FINISHED = "provider_finished"
    PROVIDER_FAILED = "provider_failed"
    ITEM_STARTED = "item_started"
    ITEM_FINISHED = "item_finished"
    RESULT_FOUND = "result_found"
    RESULT_VERIFIED = "result_verified"
    PROGRESS = "progress"
    WARNING = "warning"
    ERROR = "error"
    LOG = "log"
    JOB_FINISHED = "job_finished"
    JOB_CANCELLED = "job_cancelled"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class JobEvent:
    kind: EventKind
    job_id: str
    at: float = field(default_factory=time.time)
    stage: str = ""
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    level: str = "info"


@dataclass
class StageRecord:
    name: str
    label: str
    started_at: float
    finished_at: float | None = None
    status: str = "running"
    detail: str = ""

    @property
    def elapsed(self) -> float:
        return (self.finished_at or time.time()) - self.started_at


class Job:
    def __init__(self, job_id: str, kind: str, topic: str = ""):
        self.id = job_id
        self.kind = kind
        self.topic = topic
        self.status = JobStatus.PENDING
        self.created_at = time.time()
        self.started_at: float | None = None
        self.finished_at: float | None = None
        self.stages: list[StageRecord] = []
        self.counters: dict[str, int] = {
            "queries_sent": 0,
            "results_found": 0,
            "results_unique": 0,
            "duplicates_removed": 0,
            "addresses_valid": 0,
            "addresses_invalid": 0,
            "verified_reachable": 0,
            "verified_failed": 0,
            "verified_skipped": 0,
            "pages_crawled": 0,
        }
        self.providers: dict[str, dict[str, Any]] = {}
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.current_stage: str = ""
        self.subscribers: list[Callable[[JobEvent], Any]] = []
        self._cancel = asyncio.Event()
        self.result: Any = None
        self.meta: dict[str, Any] = {}

    # ---- lifecycle ----------------------------------------------------
    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        self._cancel.set()
        self.emit(JobEvent(EventKind.WARNING, self.id, stage=self.current_stage,
                           message="cancellation requested"))

    def check_cancelled(self) -> None:
        if self.cancelled:
            raise JobCancelled(f"job {self.id} cancelled")

    async def wait_if_cancelled(self) -> None:
        if self.cancelled:
            raise JobCancelled(f"job {self.id} cancelled")

    def subscribe(self, callback: Callable[[JobEvent], Any]) -> None:
        self.subscribers.append(callback)

    def emit(self, event: JobEvent) -> None:
        for callback in list(self.subscribers):
            try:
                result = callback(event)
                if asyncio.iscoroutine(result):
                    asyncio.create_task(result)
            except Exception:
                # A broken subscriber must never break the job.
                continue

    def log(self, message: str, *, stage: str = "", level: str = "info", data: dict | None = None) -> None:
        kind = {"warning": EventKind.WARNING, "error": EventKind.ERROR}.get(level, EventKind.LOG)
        self.emit(JobEvent(kind, self.id, stage=stage or self.current_stage, message=message, level=level, data=data or {}))
        if level == "error":
            self.errors.append(message)
        elif level == "warning":
            self.warnings.append(message)

    # ---- stages --------------------------------------------------------
    def stage(self, name: str, label: str = "") -> "StageScope":
        return StageScope(self, name, label or name.replace("_", " ").title())

    def _begin_stage(self, name: str, label: str) -> StageRecord:
        record = StageRecord(name=name, label=label, started_at=time.time())
        self.stages.append(record)
        self.current_stage = name
        self.emit(JobEvent(EventKind.STAGE_STARTED, self.id, stage=name, message=label))
        return record

    def _end_stage(self, record: StageRecord, status: str = "done", detail: str = "") -> None:
        record.finished_at = time.time()
        record.status = status
        record.detail = detail
        self.emit(JobEvent(EventKind.STAGE_FINISHED, self.id, stage=record.name,
                           message=detail or record.label,
                           data={"status": status, "elapsed": round(record.elapsed, 3)}))

    def progress(self, *, completed: int | None = None, total: int | None = None, label: str = "") -> None:
        self.emit(JobEvent(EventKind.PROGRESS, self.id, stage=self.current_stage, message=label,
                           data={"completed": completed, "total": total}))

    def bump(self, counter: str, amount: int = 1) -> None:
        self.counters[counter] = self.counters.get(counter, 0) + amount

    # ---- summary -------------------------------------------------------
    def summary(self) -> dict[str, Any]:
        return {
            "job_id": self.id,
            "kind": self.kind,
            "topic": self.topic,
            "status": self.status.value,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed": round((self.finished_at or time.time()) - self.started_at, 2) if self.started_at else 0,
            "counters": dict(self.counters),
            "providers": dict(self.providers),
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "stages": [
                {"name": s.name, "label": s.label, "status": s.status,
                 "elapsed": round(s.elapsed, 2), "detail": s.detail}
                for s in self.stages
            ],
            "meta": dict(self.meta),
        }


class StageScope:
    """Context manager that emits stage boundaries even when the body raises."""

    def __init__(self, job: Job, name: str, label: str):
        self.job = job
        self.record: StageRecord | None = None
        self.name = name
        self.label = label

    def __enter__(self) -> "StageScope":
        self.record = self.job._begin_stage(self.name, self.label)
        return self

    def set_detail(self, detail: str) -> None:
        if self.record:
            self.record.detail = detail

    def __exit__(self, exc_type, exc, tb) -> bool:
        if self.record is None:
            return False
        if exc_type is None:
            self.job._end_stage(self.record, "done", self.record.detail)
        elif exc_type is JobCancelled:
            self.job._end_stage(self.record, "cancelled", "cancelled by user")
        else:
            self.job._end_stage(self.record, "failed", f"{exc_type.__name__}: {exc}")
        return False


class JobCancelled(Exception):
    pass


class JobManager:
    """Tracks concurrently running jobs."""

    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}

    def create(self, kind: str, topic: str = "", job_id: str | None = None) -> Job:
        jid = job_id or self._new_id(kind)
        job = Job(jid, kind, topic)
        self.jobs[jid] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def active(self) -> list[Job]:
        return [j for j in self.jobs.values() if j.status is JobStatus.RUNNING]

    def _new_id(self, kind: str) -> str:
        # Time-ordered, human readable, collision-free within a process.
        stamp = time.strftime("%Y%m%d-%H%M%S")
        seq = len([j for j in self.jobs if j.startswith(f"{kind}-{stamp}")])
        return f"{kind}-{stamp}-{seq:02d}"

    async def run(self, job: Job, coro_factory: Callable[[Job], Awaitable[Any]]) -> Job:
        job.status = JobStatus.RUNNING
        job.started_at = time.time()
        job.emit(JobEvent(EventKind.JOB_STARTED, job.id, message=f"{job.kind} started", data={"topic": job.topic}))
        try:
            job.result = await coro_factory(job)
            job.status = JobStatus.COMPLETED
        except JobCancelled:
            job.status = JobStatus.CANCELLED
            job.emit(JobEvent(EventKind.JOB_CANCELLED, job.id, message="job cancelled"))
        except Exception as exc:
            job.status = JobStatus.FAILED
            job.errors.append(f"{exc.__class__.__name__}: {exc}")
            job.emit(JobEvent(EventKind.ERROR, job.id, message=f"{exc.__class__.__name__}: {exc}"))
        finally:
            job.finished_at = time.time()
            job.emit(JobEvent(EventKind.JOB_FINISHED, job.id, message=job.status.value,
                              data={"summary": job.summary()}))
        return job


MANAGER = JobManager()
