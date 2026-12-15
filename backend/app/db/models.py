"""
Idea-to-Venture Agent Pipeline — SQLAlchemy Models
====================================================
مرآة Python لجداول PostgreSQL.
نستخدم async SQLAlchemy 2.0 مع DeclarativeBase.

مبادئ التصميم:
- UUID كـ Primary Keys
- TIMESTAMPTZ على كل جدول
- Soft delete على users فقط (deleted_at)
- RLS تُطبَّق في DB — هنا نعرّف فقط البنية
"""

import uuid
import enum

from sqlalchemy import (
    BigInteger, Boolean, Column, DateTime,
    ForeignKey, Index, Integer, Numeric, SmallInteger,
    String, Text, UniqueConstraint, func,
)
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, relationship


# ── Base ────────────────────────────────────────────────────
class Base(DeclarativeBase):
    pass


# ── Enums (يطابق PostgreSQL ENUMs في SQL) ───────────────────

class IdeaStage(str, enum.Enum):
    INTAKE          = "intake"
    EVALUATION      = "evaluation"
    MARKET_ANALYSIS = "market_analysis"
    BUSINESS_CASE   = "business_case"
    CRITIC          = "critic"
    VENTURE_READY   = "venture_ready"
    REJECTED        = "rejected"


class StageRunStatus(str, enum.Enum):
    RUNNING   = "running"
    DECIDING  = "deciding"  # claimed by one reviewer — blocks concurrent decide
    DONE      = "done"
    APPROVED  = "approved"
    REJECTED  = "rejected"
    EDITED    = "edited"
    SENT_BACK = "sent_back"  # Critic sent idea to an earlier stage
    STALE     = "stale"      # Superseded by send-back; re-run when pipeline reaches stage
    FAILED    = "failed"


class ApprovalDecision(str, enum.Enum):
    APPROVED  = "approved"
    REJECTED  = "rejected"
    EDITED    = "edited"
    SEND_BACK = "send_back"  # Critic → earlier stage with feedback


class UserRole(str, enum.Enum):
    OWNER    = "owner"
    REVIEWER = "reviewer"
    ADMIN    = "admin"


class AuditEventType(str, enum.Enum):
    IDEA_SUBMITTED        = "idea_submitted"
    STAGE_STARTED         = "stage_started"
    STAGE_COMPLETED       = "stage_completed"
    STAGE_FAILED          = "stage_failed"
    APPROVAL_REQUESTED    = "approval_requested"
    APPROVAL_DECIDED      = "approval_decided"
    IDEA_REJECTED         = "idea_rejected"
    IDEA_VENTURE_READY    = "idea_venture_ready"
    USER_LOGIN            = "user_login"
    PERMISSION_DENIED     = "permission_denied"


class LlmCallStatus(str, enum.Enum):
    SUCCESS        = "success"
    TIMEOUT        = "timeout"
    PROVIDER_ERROR = "provider_error"
    FALLBACK_USED  = "fallback_used"


# ── 1. User ──────────────────────────────────────────────────
class User(Base):
    __tablename__ = "users"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email           = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name       = Column(String(255), nullable=False)
    role            = Column(String(50), nullable=False, default=UserRole.OWNER.value)
    is_active       = Column(Boolean, nullable=False, default=True)
    is_guest        = Column(Boolean, nullable=False, default=False)
    expires_at      = Column(DateTime(timezone=True), nullable=True)  # guests auto-expire
    created_at      = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at      = Column(DateTime(timezone=True), nullable=True)   # soft delete

    # Relationships
    ideas     = relationship("Idea",     back_populates="owner")
    approvals = relationship("Approval", back_populates="decided_by_user")

    def __repr__(self) -> str:
        return f"<User {self.email} [{self.role}]>"


# ── 2. Idea ──────────────────────────────────────────────────
class Idea(Base):
    __tablename__ = "ideas"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id    = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    title       = Column(String(500), nullable=False)
    description = Column(Text, nullable=False)

    current_stage       = Column(String(50), nullable=False, default=IdeaStage.INTAKE.value)
    langgraph_thread_id = Column(String(255), unique=True, nullable=True)
    # Public demo: pre-seeded browsable runs (any authenticated user may SELECT)
    is_example          = Column(Boolean, nullable=False, default=False)
    # nomic-embed-text (Ollama) — 768 dims; nullable until embedded
    embedding           = Column(Vector(768), nullable=True)
    # 'nomic-embed-text' | 'mock' — provenance so we never mix spaces blindly
    embedding_model     = Column(String(64), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    owner       = relationship("User",      back_populates="ideas")
    stage_runs  = relationship("StageRun",  back_populates="idea", order_by="StageRun.started_at")
    approvals   = relationship("Approval",  back_populates="idea")

    __table_args__ = (
        Index("ix_ideas_owner", "owner_id"),
        Index("ix_ideas_stage", "current_stage"),
        Index("ix_ideas_is_example", "is_example"),
    )

    def __repr__(self) -> str:
        return f"<Idea '{self.title[:40]}' [{self.current_stage}]>"


# ── 3. StageRun ──────────────────────────────────────────────
class StageRun(Base):
    """سجل تشغيل Agent واحد على مرحلة واحدة.
    نفس الـ idea قد يكون لها stage_runs متعددة على نفس المرحلة
    في حالة edit → re-run.
    """
    __tablename__ = "stage_runs"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idea_id     = Column(UUID(as_uuid=True), ForeignKey("ideas.id"), nullable=False)

    stage       = Column(String(50), nullable=False)
    run_number  = Column(SmallInteger, nullable=False, default=1)
    status      = Column(String(50), nullable=False, default=StageRunStatus.RUNNING.value)

    agent_output  = Column(JSONB, nullable=True)   # نتيجة الـ Agent
    error_message = Column(Text, nullable=True)

    started_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    idea      = relationship("Idea",      back_populates="stage_runs")
    approval  = relationship("Approval",  back_populates="stage_run", uselist=False)
    llm_calls = relationship("LlmCall",   back_populates="stage_run")

    __table_args__ = (
        Index("ix_stage_runs_idea",   "idea_id"),
        Index("ix_stage_runs_status", "status"),
    )

    def __repr__(self) -> str:
        return f"<StageRun {self.stage} #{self.run_number} [{self.status}]>"


class IntakeOwnerAnswer(Base):
    """One row per owner clarification round. Append-only (no UPDATE/DELETE grant),
    so stage_run decides/re-runs can never wipe the owner's answers."""
    __tablename__ = "intake_owner_answers"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idea_id     = Column(UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False)
    round       = Column(SmallInteger, nullable=False)
    answers     = Column(Text, nullable=False)
    answered_by = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at  = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("idea_id", "round"),)


# ── 4. Approval ──────────────────────────────────────────────
class Approval(Base):
    """قرار الـ reviewer البشري على مرحلة معيّنة."""
    __tablename__ = "approvals"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stage_run_id = Column(UUID(as_uuid=True), ForeignKey("stage_runs.id"), nullable=False)
    idea_id      = Column(UUID(as_uuid=True), ForeignKey("ideas.id"),      nullable=False)

    decided_by   = Column(UUID(as_uuid=True), ForeignKey("users.id"),      nullable=False)
    decision     = Column(String(50), nullable=False)
    comment      = Column(Text, nullable=True)
    edit_payload = Column(JSONB, nullable=True)  # عند 'edited': التعديلات المطلوبة

    decided_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    stage_run       = relationship("StageRun", back_populates="approval")
    idea            = relationship("Idea",     back_populates="approvals")
    decided_by_user = relationship("User",     back_populates="approvals")

    __table_args__ = (
        UniqueConstraint("stage_run_id", name="uq_approvals_stage_run_id"),
        Index("ix_approvals_idea",       "idea_id"),
        Index("ix_approvals_decided_by", "decided_by"),
    )


# ── 5. LlmCall ───────────────────────────────────────────────
class LlmCall(Base):
    """كل استدعاء للـ LLM مُسجَّل — للمراقبة وحساب التكلفة."""
    __tablename__ = "llm_calls"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    stage_run_id = Column(UUID(as_uuid=True), ForeignKey("stage_runs.id"), nullable=True)

    provider      = Column(String(50),  nullable=False)   # a name from LLM_PROVIDERS
    model         = Column(String(100), nullable=False)   # 'llama-3.1-70b'

    tokens_in     = Column(Integer, nullable=False, default=0)
    tokens_out    = Column(Integer, nullable=False, default=0)
    cost_eur      = Column(Numeric(10, 6), nullable=False, default=0)  # 0 للـ local
    latency_ms    = Column(Integer, nullable=False)

    status        = Column(String(50), nullable=False, default=LlmCallStatus.SUCCESS.value)
    error_message = Column(Text, nullable=True)
    # length | stop | … — helps spot truncated JSON vs schema mismatch
    finish_reason = Column(String(50), nullable=True)

    called_at     = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    stage_run = relationship("StageRun", back_populates="llm_calls")

    __table_args__ = (
        Index("ix_llm_calls_stage_run", "stage_run_id"),
        Index("ix_llm_calls_called_at", "called_at"),
    )


# ── 6. KbChunk — evaluation criteria / policy knowledge ──────
class KbChunk(Base):
    """Chunked knowledge-base documents with embeddings (RAG)."""
    __tablename__ = "kb_chunks"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source      = Column(String(255), nullable=False)
    chunk_index = Column(Integer, nullable=False, default=0)
    content     = Column(Text, nullable=False)
    embedding   = Column(Vector(768), nullable=True)
    embedding_model = Column(String(64), nullable=True)
    created_at  = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("source", "chunk_index", name="uq_kb_chunks_source_idx"),
    )

    def __repr__(self) -> str:
        return f"<KbChunk {self.source}#{self.chunk_index}>"


# ── 7. AuditLog ──────────────────────────────────────────────
class AuditLog(Base):
    """
    Immutable. لا UPDATE، لا DELETE، لا TRUNCATE.
    كل سجل مرتبط بالسابق عبر Hash Chain.
    [F5] لا personal data هنا — IDs فقط.
    """
    __tablename__ = "audit_logs"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sequence_number = Column(BigInteger, nullable=False)

    actor_user_id   = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    actor_ip        = Column(INET, nullable=True)

    event_type      = Column(String(50), nullable=False)

    # [F5] IDs فقط — لا نصوص أو emails
    idea_id         = Column(UUID(as_uuid=True), nullable=True)
    stage_run_id    = Column(UUID(as_uuid=True), nullable=True)

    # meta مقبول (أرقام، statuses — لا personal data)
    # ملاحظة: 'metadata' اسم محجوز في SQLAlchemy
    meta            = Column(JSONB, nullable=False, default=dict)

    # Hash Chain
    content_hash    = Column(String(64), nullable=False)
    previous_hash   = Column(String(64), nullable=True)

    created_at      = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_audit_event_type", "event_type"),
        Index("ix_audit_created_at", "created_at"),
        Index("ix_audit_idea_id",    "idea_id"),
    )


# ── 8. EvidenceClaim (minimal Evidence Engine) ───────────────
class EvidenceClaim(Base):
    """Market/competitor claim with optional source URL — not a new agent."""
    __tablename__ = "evidence_claims"

    id           = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idea_id      = Column(UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False)
    stage        = Column(String(50), nullable=False)
    claim        = Column(Text, nullable=False)
    source_url   = Column(Text, nullable=True)
    retrieved_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    confidence   = Column(Numeric(4, 3), nullable=False, default=0.5)
    created_at   = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_evidence_claims_idea", "idea_id"),)


# ── 9. GuardrailEvent ────────────────────────────────────────
class GuardrailEvent(Base):
    """eu-guardrail-slm screening result — text_hash only (no raw text)."""
    __tablename__ = "guardrail_events"

    id             = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idea_id        = Column(UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="SET NULL"), nullable=True)
    stage_run_id   = Column(UUID(as_uuid=True), nullable=True)
    checkpoint     = Column(String(50), nullable=False)
    decision       = Column(String(20), nullable=False)  # allow | block (verdict)
    language       = Column(String(10), nullable=False, default="unknown")  # en|de|ar|mixed|unknown
    categories     = Column(JSONB, nullable=False, default=list)
    score          = Column(Numeric(6, 4), nullable=True)
    tau            = Column(Numeric(8, 5), nullable=True)
    model_variant  = Column(String(64), nullable=True)
    latency_ms     = Column(Integer, nullable=False, default=0)
    mode           = Column(String(16), nullable=False, default="remote")  # mock | remote
    text_hash        = Column(String(64), nullable=False)  # digest only; never the raw text
    text_hash_scheme = Column(String(16), nullable=False, default="hmac-sha256")  # sha256 | hmac-sha256
    false_positive = Column(Boolean, nullable=False, default=False)
    created_at     = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_guardrail_events_idea", "idea_id"),)
