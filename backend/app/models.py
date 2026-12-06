from datetime import datetime
from uuid import uuid4

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AppUser(Base, TimestampMixin):
    __tablename__ = "app_users"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("user"))
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(24), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DatasetRegistry(Base, TimestampMixin):
    __tablename__ = "dataset_registry"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(80))
    path: Mapped[str] = mapped_column(Text)
    record_count: Mapped[int] = mapped_column(BigInteger, default=0)
    version: Mapped[str] = mapped_column(String(80), default="")
    usage_boundary: Mapped[str] = mapped_column(String(80), default="formal")
    sha256: Mapped[str] = mapped_column(String(64), default="")


class DatasetRevision(Base, TimestampMixin):
    __tablename__ = "dataset_revisions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("dataset_revision"))
    dataset_id: Mapped[str] = mapped_column(String(64), index=True)
    file_name: Mapped[str] = mapped_column(String(255), default="")
    file_path: Mapped[str] = mapped_column(Text, default="")
    record_count: Mapped[int] = mapped_column(BigInteger, default=0)
    version: Mapped[str] = mapped_column(String(80), default="")
    sha256: Mapped[str] = mapped_column(String(64), default="")
    sync_status: Mapped[str] = mapped_column(String(24), default="pending")
    sync_result: Mapped[dict] = mapped_column(JSON, default=dict)


class ProcessingTask(Base, TimestampMixin):
    __tablename__ = "processing_tasks"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("task"))
    task_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(24), default="pending")
    progress: Mapped[int] = mapped_column(default=0)
    result: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")


class ResumeProfile(Base, TimestampMixin):
    __tablename__ = "resume_profiles"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("resume"))
    file_name: Mapped[str] = mapped_column(String(255), default="")
    file_path: Mapped[str] = mapped_column(Text, default="")
    education: Mapped[str] = mapped_column(String(80), default="")
    experience_years: Mapped[float | None] = mapped_column(Float, nullable=True)
    certificates: Mapped[list] = mapped_column(JSON, default=list)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)


class ResumeSkill(Base, TimestampMixin):
    __tablename__ = "resume_skills"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("rskill"))
    resume_id: Mapped[str] = mapped_column(String(64), index=True)
    skill_id: Mapped[str] = mapped_column(String(80), default="")
    skill_name: Mapped[str] = mapped_column(String(160))
    evidence: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)


class MatchReport(Base, TimestampMixin):
    __tablename__ = "match_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("match"))
    resume_id: Mapped[str] = mapped_column(String(64), default="")
    role_id: Mapped[str] = mapped_column(String(80), index=True)
    role_name: Mapped[str] = mapped_column(String(255))
    score: Mapped[float] = mapped_column(Float)
    result: Mapped[dict] = mapped_column(JSON)
    algorithm_version: Mapped[str] = mapped_column(String(40), default="match-v1")


class LearningPath(Base, TimestampMixin):
    __tablename__ = "learning_paths"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("path"))
    match_report_id: Mapped[str] = mapped_column(String(64), index=True)
    stages: Mapped[list] = mapped_column(JSON, default=list)


class RoleDefinitionDraft(Base, TimestampMixin):
    __tablename__ = "role_definition_drafts"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("draft"))
    role_id: Mapped[str] = mapped_column(String(80), default="")
    role_name: Mapped[str] = mapped_column(String(255))
    candidate_type: Mapped[str] = mapped_column(String(40), default="new_role")
    status: Mapped[str] = mapped_column(String(24), default="pending")
    definition: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[list] = mapped_column(JSON, default=list)


class ReviewAction(Base, TimestampMixin):
    __tablename__ = "review_actions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("review"))
    draft_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(24))
    note: Mapped[str] = mapped_column(Text, default="")


class AgentSession(Base, TimestampMixin):
    __tablename__ = "agent_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("agent"))
    title: Mapped[str] = mapped_column(String(255), default="岗位能力咨询")
    context: Mapped[dict] = mapped_column(JSON, default=dict)


class AgentMessage(Base, TimestampMixin):
    __tablename__ = "agent_messages"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("msg"))
    session_id: Mapped[str] = mapped_column(String(64), index=True)
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[list] = mapped_column(JSON, default=list)


class EvaluationRun(Base, TimestampMixin):
    __tablename__ = "evaluation_runs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("eval"))
    suite: Mapped[str] = mapped_column(String(80))
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    passed: Mapped[bool] = mapped_column(Boolean, default=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: uid("audit"))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str] = mapped_column(String(80), default="")
    target_id: Mapped[str] = mapped_column(String(80), default="")
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
