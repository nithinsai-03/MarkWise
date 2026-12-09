"""create reader tables

Revision ID: 0001
Revises: 
Create Date: 2026-12-09 18:26:58.458651

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('uploads',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('media_type', sa.String(), nullable=False),
        sa.Column('bytes', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(), nullable=False),
        sa.Column('sample', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('page_count', sa.Integer(), nullable=False),
        sa.Column('error', sa.String(), nullable=True),
        sa.Column('attempt', sa.Integer(), nullable=False),
        sa.Column('lease_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('processing_seconds', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('queued','processing','ready','needs_review','failed')"),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_upload_queue', 'uploads', ['status', 'created_at'], unique=False)
    op.create_table('pages',
        sa.Column('upload_id', sa.Uuid(), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('attempt', sa.Integer(), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('text', sa.String(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('regions', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
        sa.Column('flags', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
        sa.Column('provider', sa.String(), nullable=True),
        sa.Column('recognition_seconds', sa.Float(), nullable=True),
        sa.Column('provider_cost_inr', sa.Float(), nullable=True),
        sa.CheckConstraint('confidence IS NULL OR (confidence >= 0 AND confidence <= 1)'),
        sa.CheckConstraint('number > 0 AND width > 0 AND height > 0'),
        sa.ForeignKeyConstraint(['upload_id'], ['uploads.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('upload_id', 'number')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('pages')
    op.drop_index('ix_upload_queue', table_name='uploads')
    op.drop_table('uploads')
