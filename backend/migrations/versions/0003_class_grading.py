"""Add class grading, file roles and page barcode results."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pages", sa.Column("barcodes", sa.JSON(), nullable=False, server_default="[]"))
    op.create_table(
        "exams",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(140), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rubric", sa.JSON(), nullable=False),
        sa.Column("assignments", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "exam_files",
        sa.Column("upload_id", sa.Uuid(), sa.ForeignKey("uploads.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("exam_id", sa.Uuid(), sa.ForeignKey("exams.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.CheckConstraint("role IN ('students','question-paper','marking-guide')"),
    )
    op.create_index("ix_exam_files_exam", "exam_files", ["exam_id", "role"])


def downgrade() -> None:
    op.drop_index("ix_exam_files_exam", table_name="exam_files")
    op.drop_table("exam_files")
    op.drop_table("exams")
    op.drop_column("pages", "barcodes")
