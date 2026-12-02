from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Uuid, bindparam, text
from sqlalchemy.engine import Engine

from repolith.analysis.storage import ensure_snapshot_analysis
from repolith.projects.repository_files import snapshot_connection


@dataclass(frozen=True)
class SearchHit:
    chunk_id: UUID
    file_id: UUID
    path: str
    kind: str
    symbol: str | None
    start_line: int
    end_line: int
    score: float
    text: str


@dataclass(frozen=True)
class SearchResult:
    snapshot_id: UUID
    query: str
    results: list[SearchHit]


FULL_TEXT_SEARCH = text("""
    WITH search_query AS (
        SELECT plainto_tsquery('simple', repolith_search_terms(:query)) AS value
    ), ranked AS (
        SELECT chunks.id AS chunk_id, chunks.file_id, source_files.path,
               chunks.kind, chunks.symbol, chunks.start_line, chunks.end_line,
               ts_rank_cd(chunks.search_vector, search_query.value) AS score
        FROM chunks
        JOIN source_files ON source_files.id = chunks.file_id
        CROSS JOIN search_query
        WHERE source_files.snapshot_id = :snapshot_id
          AND numnode(search_query.value) > 0
          AND chunks.search_vector @@ search_query.value
        ORDER BY score DESC, source_files.path, chunks.start_line, chunks.end_line, chunks.id
        LIMIT :limit
    )
    SELECT ranked.*,
           array_to_string(source.lines[ranked.start_line:ranked.end_line], chr(10))
               || CASE WHEN ranked.end_line < cardinality(source.lines)
                       THEN chr(10) ELSE '' END AS text
    FROM ranked
    JOIN source_files ON source_files.id = ranked.file_id
    CROSS JOIN LATERAL (SELECT string_to_array(source_files.text, chr(10)) AS lines) AS source
    ORDER BY ranked.score DESC, ranked.path, ranked.start_line, ranked.end_line, ranked.chunk_id
""").bindparams(bindparam("snapshot_id", type_=Uuid()))


def search_snapshot(database: Engine, snapshot_id: UUID, query: str, limit: int) -> SearchResult:
    with snapshot_connection(database, snapshot_id) as connection:
        if not query.strip():
            return SearchResult(snapshot_id, query, [])
        ensure_snapshot_analysis(connection, snapshot_id)
        rows = connection.execute(
            FULL_TEXT_SEARCH, {"snapshot_id": snapshot_id, "query": query, "limit": limit}
        ).mappings()
        return SearchResult(snapshot_id, query, [SearchHit(**row) for row in rows])
