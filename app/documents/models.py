from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class KnowledgeIndexJob(Base):
    __tablename__ = "kb_index_job"
    __table_args__ = (UniqueConstraint("job_id", name="uq_kb_index_job_job_id"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    kb_id: Mapped[int] = mapped_column(ForeignKey("kb_knowledge_base.id"), nullable=False, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("kb_document.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    job_id: Mapped[str] = mapped_column(String(64), nullable=False)
    job_type: Mapped[str] = mapped_column(String(32), nullable=False, default="UPLOAD")
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    current_stage: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retry: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dead_letter_reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    locked_by: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    locked_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("sys_user.id"), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    stages: Mapped[list["KnowledgeIndexJobStage"]] = relationship(
        back_populates="job",
        lazy="selectin",
        order_by="KnowledgeIndexJobStage.id.asc()",
        cascade="all, delete-orphan",
    )


class KnowledgeIndexJobStage(Base):
    __tablename__ = "kb_index_job_stage"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("kb_index_job.id"), nullable=False, index=True)
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("kb_document_version.id"), nullable=False, index=True
    )
    stage_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    input_summary: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    output_summary: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_code: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    error_message: Mapped[str] = mapped_column(Text, nullable=False, default="")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    job: Mapped[KnowledgeIndexJob] = relationship(back_populates="stages", lazy="selectin")
