"""Store Python analysis results.

Revision ID: 0004
Revises: 0003
"""

from alembic import op
import sqlalchemy as sa


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("source_files", sa.Column("parse_status", sa.Text(), nullable=True))
    op.add_column("source_files", sa.Column("parse_warning", sa.Text(), nullable=True))
    op.create_table(
        "chunks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("file_id", sa.Uuid(), sa.ForeignKey("source_files.id"), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=True),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.CheckConstraint("start_line >= 1 AND end_line >= start_line", name="ck_chunks_line_range"),
    )
    op.create_index("ix_chunks_file_id_start_line", "chunks", ["file_id", "start_line"])


def downgrade() -> None:
    op.drop_table("chunks")
    op.drop_column("source_files", "parse_warning")
    op.drop_column("source_files", "parse_status")
