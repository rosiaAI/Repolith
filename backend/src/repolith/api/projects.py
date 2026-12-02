import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from repolith.db.session import engine
from repolith.projects.import_repository import ImportedRepository, import_repository
from repolith.projects.zip_validation import MAX_ARCHIVE_BYTES, ArchiveLimitExceeded, InvalidArchive


logger = logging.getLogger(__name__)
router = APIRouter()


@router.post(
    "/projects",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        },
    },
    responses={
        400: {"description": "Повреждённый или неподдерживаемый ZIP"},
        413: {"description": "Превышен лимит загрузки или распаковки"},
        415: {"description": "Неподдерживаемый тип содержимого"},
        503: {"description": "База данных или хранилище недоступны"},
    },
)
async def create_project(
    request: Request,
    name: Annotated[str, Query(min_length=1, max_length=200)],
    database: Annotated[Engine, Depends(engine)],
) -> ImportedRepository:
    name = name.strip()
    if not name or "\x00" in name:
        raise HTTPException(422, "Укажите допустимое название проекта.")

    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type not in {"application/zip", "application/octet-stream"}:
        raise HTTPException(415, "Передайте ZIP в теле запроса с Content-Type: application/zip.")

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            size = int(content_length)
        except ValueError as error:
            raise HTTPException(400, "Недопустимый размер запроса.") from error
        if size < 0:
            raise HTTPException(400, "Недопустимый размер запроса.")
        if size > MAX_ARCHIVE_BYTES:
            raise HTTPException(413, "Размер ZIP превышает 10 МиБ.")

    try:
        return await import_repository(database, name, request.stream())
    except ArchiveLimitExceeded as error:
        raise HTTPException(413, str(error)) from error
    except InvalidArchive as error:
        raise HTTPException(400, str(error)) from error
    except (OSError, SQLAlchemyError) as error:
        logger.exception("Не удалось сохранить загруженную версию репозитория")
        raise HTTPException(503, "Не удалось сохранить загруженную версию.") from error
