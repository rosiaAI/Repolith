from dataclasses import asdict
from io import StringIO
from uuid import UUID

from sqlalchemy import bindparam, func, insert, or_, select, update
from sqlalchemy.engine import Connection

from repolith.analysis.chunking import analyze_python
from repolith.db.models import Chunk, SourceFile


MAX_INDEXED_TEXT_CHARS = 32_768


def save_python_analysis(connection: Connection, file_id: UUID, text: str) -> None:
    result = analyze_python(text)
    if result.chunks:
        statement = insert(Chunk)
        rows = [{"file_id": file_id, **asdict(chunk)} for chunk in result.chunks]
        if connection.dialect.name == "postgresql":
            with StringIO(text) as stream:
                lines = stream.readlines()
            statement = statement.values(
                search_vector=func.repolith_search_vector(
                    bindparam("indexed_symbol"), bindparam("indexed_text")
                )
            )
            for row, chunk in zip(rows, result.chunks, strict=True):
                row["indexed_symbol"] = chunk.symbol
                excerpt = "".join(lines[chunk.start_line - 1:chunk.end_line])
                row["indexed_text"] = excerpt[:MAX_INDEXED_TEXT_CHARS]
        connection.execute(statement, rows)
    connection.execute(
        update(SourceFile)
        .where(SourceFile.id == file_id)
        .values(parse_status=result.parse_status, parse_warning=result.warning)
    )


def ensure_snapshot_analysis(connection: Connection, snapshot_id: UUID) -> None:
    pending = connection.execute(
        select(SourceFile.id, SourceFile.text)
        .where(
            SourceFile.snapshot_id == snapshot_id,
            SourceFile.parse_status.is_(None),
            SourceFile.text.is_not(None),
            or_(SourceFile.path.ilike("%.py"), SourceFile.path.ilike("%.pyi")),
        )
        .order_by(SourceFile.id)
        .with_for_update()
    ).all()
    for file_id, text in pending:
        save_python_analysis(connection, file_id, text)
