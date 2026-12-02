"""Add full-text search for fragments.

Revision ID: 0005
Revises: 0004
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chunks",
        sa.Column("search_vector", TSVECTOR(), nullable=False, server_default=sa.text("''")),
    )
    op.execute(r"""
        CREATE FUNCTION repolith_search_terms(value text) RETURNS text
        LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
            SELECT regexp_replace(
                regexp_replace(
                    regexp_replace(value, '([[:upper:]])([[:upper:]][[:lower:]])', '\1 \2', 'g'),
                    '([[:lower:][:digit:]])([[:upper:]])', '\1 \2', 'g'
                ),
                '[^[:alnum:]]+', ' ', 'g'
            )
        $$
    """)
    op.execute("""
        CREATE FUNCTION repolith_search_vector(symbol text, content text) RETURNS tsvector
        LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT setweight(
                to_tsvector('simple', repolith_search_terms(left(coalesce(symbol, ''), 4096))), 'A'
            ) || setweight(
                to_tsvector('simple', repolith_search_terms(left(coalesce(content, ''), 32768))), 'D'
            )
        $$
    """)
    op.execute("""
        WITH files AS MATERIALIZED (
            SELECT source_files.id, string_to_array(source_files.text, chr(10)) AS lines
            FROM source_files
            WHERE EXISTS (SELECT 1 FROM chunks WHERE chunks.file_id = source_files.id)
        )
        UPDATE chunks
        SET search_vector = repolith_search_vector(
            chunks.symbol, array_to_string(files.lines[chunks.start_line:chunks.end_line], chr(10))
        )
        FROM files
        WHERE chunks.file_id = files.id
    """)
    op.create_index("ix_chunks_search_vector", "chunks", ["search_vector"], postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_chunks_search_vector", table_name="chunks")
    op.drop_column("chunks", "search_vector")
    op.execute("DROP FUNCTION repolith_search_vector(text, text)")
    op.execute("DROP FUNCTION repolith_search_terms(text)")
