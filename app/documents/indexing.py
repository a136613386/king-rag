from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json

from sqlalchemy import Select, and_, or_, select, update
from sqlalchemy.orm import Session, selectinload

from app.documents.constants import (
    INDEX_JOB_STAGES,
    JOB_STATUS_DEAD_LETTER,
    JOB_STATUS_FAILED,
    JOB_STATUS_MYSQL_COMMIT_FAILED,
    JOB_STATUS_PENDING,
    JOB_STATUS_RUNNING,
    JOB_STATUS_SUCCEEDED,
    JOB_STATUS_WAITING_REVIEW,
    STAGE_MYSQL_COMMIT,
    STAGE_STATUS_FAILED,
    STAGE_STATUS_PENDING,
    STAGE_STATUS_RUNNING,
    STAGE_STATUS_SKIPPED,
    STAGE_STATUS_SUCCEEDED,
)
from app.documents.models import KnowledgeIndexJob, KnowledgeIndexJobStage
from app.kb.constants import DOCUMENT_VERSION_STATUS_INDEX_FAILED
from app.kb.models import KnowledgeDocumentVersion

DEFAULT_LOCK_SECONDS = 120
DEFAULT_BACKOFF_SECONDS = 30

RUNNABLE_JOB_STATUSES = {
    JOB_STATUS_PENDING,
    JOB_STATUS_FAILED,
    JOB_STATUS_MYSQL_COMMIT_FAILED,
    JOB_STATUS_RUNNING,
}
COMPLETED_STAGE_STATUSES = {STAGE_STATUS_SUCCEEDED, STAGE_STATUS_SKIPPED}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


StageHandler = Callable[[Session, KnowledgeIndexJob, KnowledgeDocumentVersion], dict[str, object] | None]


@dataclass(slots=True)
class JobRunResult:
    job_id: str
    status: str
    current_stage: str
    error_code: str = ""


class StageExecutionError(RuntimeError):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        retriable: bool = True,
        next_status: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retriable = retriable
        self.next_status = next_status
        self.metadata = metadata or {}


def _serialize(payload: dict[str, object] | None) -> str:
    return json.dumps(payload or {}, ensure_ascii=False)


def _job_query() -> Select[tuple[KnowledgeIndexJob]]:
    return select(KnowledgeIndexJob).options(selectinload(KnowledgeIndexJob.stages))


def _runnable_job_predicate(now: datetime):
    return and_(
        KnowledgeIndexJob.status.in_(RUNNABLE_JOB_STATUSES),
        or_(KnowledgeIndexJob.next_run_at.is_(None), KnowledgeIndexJob.next_run_at <= now),
        or_(
            KnowledgeIndexJob.locked_until.is_(None),
            KnowledgeIndexJob.locked_until <= now,
        ),
    )


def _sorted_stages(job: KnowledgeIndexJob) -> list[KnowledgeIndexJobStage]:
    return sorted(job.stages, key=lambda item: INDEX_JOB_STAGES.index(item.stage_name))


def _next_incomplete_stage(job: KnowledgeIndexJob) -> KnowledgeIndexJobStage | None:
    for stage in _sorted_stages(job):
        if stage.status not in COMPLETED_STAGE_STATUSES:
            return stage
    return None


def claim_next_index_job(
    db: Session,
    *,
    worker_id: str,
    now: datetime | None = None,
    lock_seconds: int = DEFAULT_LOCK_SECONDS,
) -> KnowledgeIndexJob | None:
    now = now or utcnow()
    lock_until = now + timedelta(seconds=lock_seconds)

    candidate_ids = list(
        db.scalars(
            select(KnowledgeIndexJob.id)
            .where(_runnable_job_predicate(now))
            .order_by(KnowledgeIndexJob.priority.desc(), KnowledgeIndexJob.created_at.asc())
            .limit(20)
        )
    )
    for candidate_id in candidate_ids:
        result = db.execute(
            update(KnowledgeIndexJob)
            .where(
                KnowledgeIndexJob.id == candidate_id,
                _runnable_job_predicate(now),
            )
            .values(
                status=JOB_STATUS_RUNNING,
                locked_by=worker_id,
                locked_until=lock_until,
                heartbeat_at=now,
                started_at=KnowledgeIndexJob.started_at,
            )
        )
        if result.rowcount != 1:
            db.rollback()
            continue

        job = db.scalar(_job_query().where(KnowledgeIndexJob.id == candidate_id))
        assert job is not None
        next_stage = _next_incomplete_stage(job)
        if next_stage is not None:
            job.current_stage = next_stage.stage_name
        if job.started_at is None:
            job.started_at = now
        db.commit()
        db.refresh(job)
        return job
    return None


def refresh_job_heartbeat(
    db: Session,
    *,
    job_id: int,
    worker_id: str,
    now: datetime | None = None,
    lock_seconds: int = DEFAULT_LOCK_SECONDS,
) -> bool:
    now = now or utcnow()
    lock_until = now + timedelta(seconds=lock_seconds)
    result = db.execute(
        update(KnowledgeIndexJob)
        .where(
            KnowledgeIndexJob.id == job_id,
            KnowledgeIndexJob.locked_by == worker_id,
            KnowledgeIndexJob.status == JOB_STATUS_RUNNING,
        )
        .values(heartbeat_at=now, locked_until=lock_until)
    )
    db.commit()
    return result.rowcount == 1


def _release_job_lock(job: KnowledgeIndexJob) -> None:
    job.locked_by = ""
    job.locked_until = None
    job.heartbeat_at = None


def _fail_job(
    db: Session,
    *,
    job: KnowledgeIndexJob,
    version: KnowledgeDocumentVersion,
    stage: KnowledgeIndexJobStage,
    error: StageExecutionError,
    now: datetime,
    backoff_base_seconds: int,
) -> JobRunResult:
    stage.status = STAGE_STATUS_FAILED
    stage.retry_count += 1
    stage.error_code = error.code
    stage.error_message = error.message
    stage.output_summary = _serialize({"error": error.message, **error.metadata})
    stage.finished_at = now

    job.retry_count += 1
    job.current_stage = stage.stage_name
    job.error_code = error.code
    job.error_message = error.message
    _release_job_lock(job)

    if error.next_status == JOB_STATUS_WAITING_REVIEW:
        job.status = JOB_STATUS_WAITING_REVIEW
        job.next_run_at = None
    elif error.next_status == JOB_STATUS_MYSQL_COMMIT_FAILED:
        job.status = JOB_STATUS_MYSQL_COMMIT_FAILED
        job.next_run_at = now + timedelta(seconds=backoff_base_seconds)
    elif (not error.retriable) or job.retry_count >= job.max_retry:
        job.status = JOB_STATUS_DEAD_LETTER
        job.dead_letter_reason = f"{stage.stage_name}:{error.code}:{error.message}"
        job.finished_at = now
        version.status = DOCUMENT_VERSION_STATUS_INDEX_FAILED
    else:
        delay_seconds = backoff_base_seconds * (2 ** (job.retry_count - 1))
        job.status = JOB_STATUS_FAILED
        job.next_run_at = now + timedelta(seconds=delay_seconds)

    db.commit()
    return JobRunResult(
        job_id=job.job_id,
        status=job.status,
        current_stage=job.current_stage,
        error_code=error.code,
    )


def run_claimed_index_job(
    db: Session,
    *,
    job_id: int,
    worker_id: str,
    stage_handlers: dict[str, StageHandler],
    now: datetime | None = None,
    lock_seconds: int = DEFAULT_LOCK_SECONDS,
    backoff_base_seconds: int = DEFAULT_BACKOFF_SECONDS,
) -> JobRunResult:
    now = now or utcnow()
    job = db.scalar(_job_query().where(KnowledgeIndexJob.id == job_id))
    if job is None:
        raise ValueError(f"Index job {job_id} not found")
    if job.locked_by != worker_id:
        raise ValueError(f"Index job {job.job_id} is not owned by worker {worker_id}")

    version = db.get(KnowledgeDocumentVersion, job.document_version_id)
    if version is None:
        raise ValueError(f"Document version {job.document_version_id} not found")

    for stage in _sorted_stages(job):
        if stage.status in COMPLETED_STAGE_STATUSES:
            continue

        refresh_job_heartbeat(
            db,
            job_id=job.id,
            worker_id=worker_id,
            now=now,
            lock_seconds=lock_seconds,
        )
        stage.status = STAGE_STATUS_RUNNING
        stage.error_code = ""
        stage.error_message = ""
        stage.finished_at = None
        if stage.started_at is None:
            stage.started_at = now
        job.status = JOB_STATUS_RUNNING
        job.current_stage = stage.stage_name
        db.commit()

        handler = stage_handlers.get(stage.stage_name)
        if handler is None:
            return _fail_job(
                db,
                job=job,
                version=version,
                stage=stage,
                error=StageExecutionError(
                    "MISSING_STAGE_HANDLER",
                    f"No stage handler registered for {stage.stage_name}",
                ),
                now=now,
                backoff_base_seconds=backoff_base_seconds,
            )

        try:
            output = handler(db, job, version)
        except StageExecutionError as exc:
            return _fail_job(
                db,
                job=job,
                version=version,
                stage=stage,
                error=exc,
                now=now,
                backoff_base_seconds=backoff_base_seconds,
            )
        except Exception as exc:  # pragma: no cover - guardrail path
            return _fail_job(
                db,
                job=job,
                version=version,
                stage=stage,
                error=StageExecutionError("UNEXPECTED_STAGE_ERROR", str(exc)),
                now=now,
                backoff_base_seconds=backoff_base_seconds,
            )

        output = output or {}
        stage_status = str(output.pop("__stage_status__", STAGE_STATUS_SUCCEEDED))
        stage.status = stage_status
        stage.output_summary = _serialize(output)
        stage.finished_at = now
        stage.error_code = ""
        stage.error_message = ""
        job.current_stage = stage.stage_name
        job.error_code = ""
        job.error_message = ""
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            job = db.scalar(_job_query().where(KnowledgeIndexJob.id == job_id))
            version = db.get(KnowledgeDocumentVersion, job.document_version_id) if job is not None else None
            if job is None or version is None:
                raise
            stage = next(item for item in _sorted_stages(job) if item.stage_name == stage.stage_name)
            error = StageExecutionError(
                "MYSQL_COMMIT_PERSIST_FAILED" if stage.stage_name == STAGE_MYSQL_COMMIT else "STAGE_COMMIT_FAILED",
                str(exc),
                next_status=JOB_STATUS_MYSQL_COMMIT_FAILED if stage.stage_name == STAGE_MYSQL_COMMIT else None,
            )
            return _fail_job(
                db,
                job=job,
                version=version,
                stage=stage,
                error=error,
                now=now,
                backoff_base_seconds=backoff_base_seconds,
            )

    job.status = JOB_STATUS_SUCCEEDED
    job.finished_at = now
    job.next_run_at = None
    _release_job_lock(job)
    db.commit()
    return JobRunResult(job_id=job.job_id, status=job.status, current_stage=job.current_stage)


def run_next_index_job(
    db: Session,
    *,
    worker_id: str,
    stage_handlers: dict[str, StageHandler],
    now: datetime | None = None,
    lock_seconds: int = DEFAULT_LOCK_SECONDS,
    backoff_base_seconds: int = DEFAULT_BACKOFF_SECONDS,
) -> JobRunResult | None:
    job = claim_next_index_job(db, worker_id=worker_id, now=now, lock_seconds=lock_seconds)
    if job is None:
        return None
    return run_claimed_index_job(
        db,
        job_id=job.id,
        worker_id=worker_id,
        stage_handlers=stage_handlers,
        now=now,
        lock_seconds=lock_seconds,
        backoff_base_seconds=backoff_base_seconds,
    )
