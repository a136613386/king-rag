from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
import os
from socket import gethostname
from threading import Event, Lock, Thread
import time
from uuid import uuid4

from app.auth.service import initialize_auth
from app.core.config import get_settings
from app.db.session import get_session_factory
from app.documents.indexing import (
    DEFAULT_BACKOFF_SECONDS,
    DEFAULT_LOCK_SECONDS,
    JobRunResult,
    claim_next_index_job,
    run_claimed_index_job,
)
from app.documents.stage_handlers import (
    chunk_split_stage,
    clean_content_stage,
    embedding_stage,
    harness_eval_stage,
    metadata_build_stage,
    milvus_index_stage,
    mysql_commit_stage,
    ocr_recognize_stage,
    parse_document_stage,
    section_struct_stage,
)
from app.documents.worker_runtime import write_worker_status

HEARTBEAT_INTERVAL_SECONDS = 3.0
IDLE_POLL_INTERVAL_SECONDS = 2.0


def build_index_stage_handlers():
    return {
        "PARSE_DOCUMENT": parse_document_stage,
        "OCR_RECOGNIZE": ocr_recognize_stage,
        "CONTENT_CLEAN": clean_content_stage,
        "SECTION_STRUCT": section_struct_stage,
        "CHUNK_SPLIT": chunk_split_stage,
        "METADATA_BUILD": metadata_build_stage,
        "EMBEDDING": embedding_stage,
        "MILVUS_INDEX": milvus_index_stage,
        "MYSQL_COMMIT": mysql_commit_stage,
        "HARNESS_EVAL": harness_eval_stage,
    }


@dataclass(slots=True)
class WorkerHeartbeatReporter:
    worker_id: str
    interval_seconds: float = HEARTBEAT_INTERVAL_SECONDS
    _snapshot: dict[str, object] = field(default_factory=dict)
    _lock: Lock = field(default_factory=Lock)
    _stop_event: Event = field(default_factory=Event)
    _thread: Thread | None = None

    def start(self) -> None:
        self._thread = Thread(target=self._run, name=f"{self.worker_id}-heartbeat", daemon=True)
        self._thread.start()

    def update(self, **fields: object) -> None:
        with self._lock:
            self._snapshot.update(fields)

    def stop(self, **fields: object) -> None:
        self.update(**fields)
        self._stop_event.set()
        self._flush()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval_seconds):
            self._flush()

    def _flush(self) -> None:
        with self._lock:
            snapshot = dict(self._snapshot)
        write_worker_status(snapshot)


def default_worker_id() -> str:
    return f"index-worker-{gethostname()}-{os.getpid()}-{uuid4().hex[:8]}"


def run_index_worker(
    *,
    worker_id: str | None = None,
    idle_poll_interval_seconds: float = IDLE_POLL_INTERVAL_SECONDS,
    lock_seconds: int = DEFAULT_LOCK_SECONDS,
    backoff_base_seconds: int = DEFAULT_BACKOFF_SECONDS,
) -> None:
    settings = get_settings()
    initialize_auth(settings)

    resolved_worker_id = worker_id or default_worker_id()
    reporter = WorkerHeartbeatReporter(resolved_worker_id)
    reporter.update(
        worker_id=resolved_worker_id,
        pid=os.getpid(),
        hostname=gethostname(),
        state="IDLE",
        current_job_id="",
        current_stage="",
        last_result_status="",
        last_error="",
    )
    reporter.start()

    session_factory = get_session_factory()
    stage_handlers = build_index_stage_handlers()
    wrapped_stage_handlers = {
        stage_name: _wrap_stage_handler(stage_name, handler, reporter) for stage_name, handler in stage_handlers.items()
    }

    try:
        while True:
            with session_factory() as db:
                job = claim_next_index_job(
                    db,
                    worker_id=resolved_worker_id,
                    lock_seconds=lock_seconds,
                )

                if job is None:
                    reporter.update(state="IDLE", current_job_id="", current_stage="")
                    time.sleep(idle_poll_interval_seconds)
                    continue

                reporter.update(
                    state="BUSY",
                    current_job_id=job.job_id,
                    current_stage=job.current_stage,
                    last_error="",
                )
                result = run_claimed_index_job(
                    db,
                    job_id=job.id,
                    worker_id=resolved_worker_id,
                    stage_handlers=wrapped_stage_handlers,
                    lock_seconds=lock_seconds,
                    backoff_base_seconds=backoff_base_seconds,
                )
                reporter.update(
                    state="IDLE",
                    current_job_id="",
                    current_stage=result.current_stage,
                    last_result_status=result.status,
                    last_error=result.error_code,
                )
    except KeyboardInterrupt:
        reporter.stop(state="STOPPED", current_job_id="", current_stage="")
    except Exception as exc:
        reporter.stop(state="ERROR", last_error=str(exc))
        raise
    else:
        reporter.stop(state="STOPPED", current_job_id="", current_stage="")


def _wrap_stage_handler(
    stage_name: str,
    handler: Callable,
    reporter: WorkerHeartbeatReporter,
):
    def wrapped(db, job, version):
        reporter.update(
            state="BUSY",
            current_job_id=job.job_id,
            current_stage=stage_name,
        )
        return handler(db, job, version)

    return wrapped
