import logging
from collections.abc import AsyncIterable
from dataclasses import dataclass
from hashlib import sha256
from os import environ
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from repolith.db.models import Project, Snapshot
from repolith.projects.repository_files import archive_directory, save_source_files
from repolith.projects.zip_validation import (
    MAX_ARCHIVE_BYTES,
    ArchiveFile,
    ArchiveLimitExceeded,
    read_zip_files,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImportedRepository:
    project_id: UUID
    snapshot_id: UUID
    status: str


def _remove_uncommitted_archive(database: Engine, result: ImportedRepository, path: Path) -> None:
    try:
        with database.connect() as connection:
            snapshot_exists = connection.scalar(
                select(Snapshot.id).where(Snapshot.id == result.snapshot_id)
            )
        if snapshot_exists is None:
            path.unlink(missing_ok=True)
    except (OSError, SQLAlchemyError):
        logger.warning("Не удалось проверить сохранение архива %s", path.name, exc_info=True)


def _save_repository(
    database: Engine,
    name: str,
    staged_zip: Path,
    size: int,
    checksum: str,
    files: list[ArchiveFile],
) -> ImportedRepository:
    result = ImportedRepository(uuid4(), uuid4(), "uploaded")
    archive_dir = archive_directory()
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive = archive_dir / f"{result.snapshot_id}.zip"
    pending = archive.with_suffix(".part")
    published = False

    try:
        with database.begin() as connection:
            connection.execute(insert(Project), {"id": result.project_id, "name": name})
            connection.execute(
                insert(Snapshot),
                {
                    "id": result.snapshot_id,
                    "project_id": result.project_id,
                    "source_kind": "zip",
                    "archive_key": archive.name,
                    "archive_size": size,
                    "source_hash": checksum,
                    "status": result.status,
                },
            )
            save_source_files(connection, result.snapshot_id, files)
            copyfile(staged_zip, pending)
            pending.replace(archive)
            published = True
    except SQLAlchemyError:
        if published:
            _remove_uncommitted_archive(database, result, archive)
        raise
    finally:
        pending.unlink(missing_ok=True)

    return result


async def import_repository(
    database: Engine, name: str, stream: AsyncIterable[bytes]
) -> ImportedRepository:
    imports_dir = Path(environ.get("IMPORT_DIR", "/tmp/repolith/imports"))
    imports_dir.mkdir(parents=True, exist_ok=True)
    size = 0
    checksum = sha256()

    with TemporaryDirectory(prefix="import-", dir=imports_dir) as temporary_dir:
        staged_zip = Path(temporary_dir) / "upload.zip"
        with staged_zip.open("wb") as target:
            async for chunk in stream:
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    raise ArchiveLimitExceeded("Размер ZIP превышает 10 МиБ.")
                await run_in_threadpool(target.write, chunk)
                checksum.update(chunk)

        files = await run_in_threadpool(read_zip_files, staged_zip)
        return await run_in_threadpool(
            _save_repository, database, name, staged_zip, size, checksum.hexdigest(), files
        )
