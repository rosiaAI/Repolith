import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from repolith.db.session import engine
from repolith.projects.repository_files import (
    FileAnalysis,
    FileExcerpt,
    LinesOutOfRange,
    RepositoryEntryNotFound,
    RepositoryTree,
    SourceUnavailable,
    get_file_analysis,
    get_file_excerpt,
    get_repository_tree,
)
from repolith.projects.zip_validation import ArchiveLimitExceeded, InvalidArchive
from repolith.search.full_text import SearchResult, search_snapshot


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/snapshots")
Database = Annotated[Engine, Depends(engine)]
LineNumber = Annotated[int, Query(ge=1)]


@contextmanager
def _file_response() -> Iterator[None]:
    try:
        yield
    except RepositoryEntryNotFound as error:
        raise HTTPException(404, str(error)) from error
    except SourceUnavailable as error:
        raise HTTPException(409, str(error)) from error
    except LinesOutOfRange as error:
        raise HTTPException(416, str(error)) from error
    except (OSError, SQLAlchemyError, ArchiveLimitExceeded, InvalidArchive) as error:
        logger.exception("Не удалось прочитать данные версии репозитория")
        raise HTTPException(503, "Не удалось прочитать данные версии репозитория.") from error


@router.get("/{snapshot_id}/tree", response_model=RepositoryTree)
def read_repository_tree(snapshot_id: UUID, database: Database) -> JSONResponse:
    with _file_response():
        tree = get_repository_tree(database, snapshot_id)
    return JSONResponse(jsonable_encoder(tree))


@router.get("/{snapshot_id}/files")
def read_file_by_path(
    snapshot_id: UUID,
    path: Annotated[str, Query(min_length=1, max_length=1024, pattern=r"^[^\x00]+$")],
    database: Database,
    start: LineNumber = 1,
    end: Annotated[int | None, Query(ge=1)] = None,
) -> FileExcerpt:
    with _file_response():
        return get_file_excerpt(database, snapshot_id, path, start, end)


@router.get("/{snapshot_id}/files/{file_id}")
def read_file_by_id(
    snapshot_id: UUID,
    file_id: UUID,
    database: Database,
    start: LineNumber = 1,
    end: Annotated[int | None, Query(ge=1)] = None,
) -> FileExcerpt:
    with _file_response():
        return get_file_excerpt(database, snapshot_id, file_id, start, end)


@router.get("/{snapshot_id}/files/{file_id}/chunks")
def read_file_chunks(snapshot_id: UUID, file_id: UUID, database: Database) -> FileAnalysis:
    with _file_response():
        return get_file_analysis(database, snapshot_id, file_id)


@router.get("/{snapshot_id}/search")
def find_fragments(
    snapshot_id: UUID,
    q: Annotated[str, Query(max_length=200, pattern=r"^[^\x00]*$")],
    database: Database,
    limit: Annotated[int, Query(ge=1, le=25)] = 5,
) -> SearchResult:
    with _file_response():
        return search_snapshot(database, snapshot_id, q, limit)
