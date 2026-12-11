from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, Index, String, Uuid, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE_URL


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(192))
    role: Mapped[str] = mapped_column(String(24))


class LoginSession(Base):
    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = (
        CheckConstraint("status IN ('queued','processing','ready','needs_review','failed')"),
        Index("ix_upload_queue", "status", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id"), index=True)
    name: Mapped[str]
    media_type: Mapped[str]
    bytes: Mapped[int]
    sha256: Mapped[str]
    sample: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default="queued")
    page_count: Mapped[int]
    error: Mapped[str | None]
    attempt: Mapped[int] = mapped_column(default=0)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_seconds: Mapped[float | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Page(Base):
    __tablename__ = "pages"
    __table_args__ = (
        CheckConstraint("number > 0 AND width > 0 AND height > 0"),
        CheckConstraint("confidence IS NULL OR (confidence >= 0 AND confidence <= 1)"),
    )

    upload_id: Mapped[UUID] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    attempt: Mapped[int]
    width: Mapped[int]
    height: Mapped[int]
    text: Mapped[str]
    confidence: Mapped[float | None]
    regions: Mapped[list[dict]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    barcodes: Mapped[list[str]] = mapped_column(JSON, default=list)
    flags: Mapped[list[str]] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    provider: Mapped[str | None]
    recognition_seconds: Mapped[float | None]
    provider_cost_inr: Mapped[float | None]


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("accounts.id"), index=True)
    name: Mapped[str] = mapped_column(String(140))
    revision: Mapped[int] = mapped_column(default=0)
    rubric: Mapped[list[dict]] = mapped_column(JSON, default=list)
    assignments: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ExamFile(Base):
    __tablename__ = "exam_files"
    __table_args__ = (
        CheckConstraint("role IN ('students','question-paper','marking-guide')"),
        Index("ix_exam_files_exam", "exam_id", "role"),
    )

    upload_id: Mapped[UUID] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), primary_key=True)
    exam_id: Mapped[UUID] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))


class GradeDraft(Base):
    __tablename__ = "grade_drafts"
    __table_args__ = (CheckConstraint("revision > 0"),)

    source: Mapped[str] = mapped_column(String(160), primary_key=True)
    revision: Mapped[int]
    decisions: Mapped[dict] = mapped_column(JSON)


engine = create_engine(DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


def upload_directory(upload_id: UUID):
    from .config import DATA

    return DATA / "uploads" / str(upload_id)
