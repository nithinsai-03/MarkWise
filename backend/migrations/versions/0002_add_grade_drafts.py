"""Persist sample grade reviews per source and marking key version."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "grade_drafts",
        sa.Column("source", sa.String(length=160), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("decisions", sa.JSON(), nullable=False),
        sa.CheckConstraint("revision > 0"),
    )


def downgrade() -> None:
    op.drop_table("grade_drafts")
