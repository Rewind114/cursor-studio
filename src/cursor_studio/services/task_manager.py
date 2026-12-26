"""
Cooperative background task runner with:
- Real-time progress reporting
- Cooperative cancellation
- P1-7: Per-project mutual exclusion preventing concurrent write jobs from clobbering project state
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, asdict
from typing import Any, Callable, Dict, Optional

from cursor_studio.schema import slugify_name, utc_now_iso


class TaskCancelledError(RuntimeError):
    """Raised cleanly inside background jobs when a cooperative cancellation is requested."""


class ProjectBusyError(RuntimeError):
    """Raised when a concurrent background write task is submitted for a project that already has an active job."""


@dataclass
class JobSnapshot:
    job_id: str
    kind: str
    project_name: str
    status: str  # "queued" | "running" | "completed" | "cancelled" | "failed"
    progress: int = 0
    current: int = 0
    total: int = 1
    step_label: str = ""
    result: Optional[Any] = None
    error: str = ""
    created_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TaskManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, JobSnapshot] = {}
        self._events: Dict[str, threading.Event] = {}
        self._active_by_project: Dict[str, str] = {}

    def active_job_for(self, project_name: str) -> Optional[str]:
        slug = slugify_name(project_name)
        with self._lock:
            return self._active_by_project.get(slug)

    def submit(
        self,
        kind: str,
        project_name: str,
        fn: Callable[[Callable[[int, int, str], None], threading.Event], Any],
    ) -> Dict[str, Any]:
        slug = slugify_name(project_name)
        job_id = uuid.uuid4().hex[:12]
        now = utc_now_iso()
        snap = JobSnapshot(
            job_id=job_id,
            kind=kind,
            project_name=slug,
            status="queued",
            progress=0,
            current=0,
            total=1,
            step_label="Queued",
            created_at=now,
            updated_at=now,
        )
        ev = threading.Event()
        with self._lock:
            existing_id = self._active_by_project.get(slug)
            if existing_id is not None:
                existing = self._jobs.get(existing_id)
                ex_kind = existing.kind if existing else "unknown"
                raise ProjectBusyError(
                    f"Project '{slug}' already has an active write job ({existing_id}: {ex_kind}). "
                    f"Wait for it to finish or cancel it before starting '{kind}'."
                )
            self._jobs[job_id] = snap
            self._events[job_id] = ev
            self._active_by_project[slug] = job_id

        def progress_cb(current: int, total: int, label: str) -> None:
            if ev.is_set():
                raise TaskCancelledError("Cancelled by user")
            with self._lock:
                j = self._jobs[job_id]
                j.current = current
                j.total = max(1, total)
                j.progress = min(100, max(0, int(round(current * 100.0 / max(1, total)))))
                j.step_label = label
                j.updated_at = utc_now_iso()

        def worker() -> None:
            with self._lock:
                self._jobs[job_id].status = "running"
                self._jobs[job_id].updated_at = utc_now_iso()
            try:
                res = fn(progress_cb, ev)
                with self._lock:
                    j = self._jobs[job_id]
                    if ev.is_set():
                        j.status = "cancelled"
                        j.step_label = "Cancelled"
                    else:
                        j.status = "completed"
                        j.progress = 100
                        j.current = j.total
                        j.step_label = "Completed"
                        j.result = res
                    j.updated_at = utc_now_iso()
            except TaskCancelledError:
                with self._lock:
                    j = self._jobs[job_id]
                    j.status = "cancelled"
                    j.step_label = "Cancelled by user"
                    j.updated_at = utc_now_iso()
            except Exception as exc:
                with self._lock:
                    j = self._jobs[job_id]
                    j.status = "failed"
                    j.error = str(exc)
                    j.step_label = "Failed"
                    j.updated_at = utc_now_iso()
            finally:
                with self._lock:
                    if self._active_by_project.get(slug) == job_id:
                        self._active_by_project.pop(slug, None)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        return snap.to_dict()

    def get(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise KeyError(f"Unknown job_id: {job_id}")
            return self._jobs[job_id].to_dict()

    def list_jobs(self) -> list[Dict[str, Any]]:
        with self._lock:
            return [j.to_dict() for j in self._jobs.values()]

    def cancel(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise KeyError(f"Unknown job_id: {job_id}")
            self._events[job_id].set()
            j = self._jobs[job_id]
            if j.status in ("queued", "running"):
                j.step_label = "Cancelling..."
                j.updated_at = utc_now_iso()
            return j.to_dict()
