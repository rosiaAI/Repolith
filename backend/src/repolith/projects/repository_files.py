from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from hashlib import file_digest
from io import StringIO
from os import environ
from pathlib import Path
from typing import Literal
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.engine import Connection, Engine

from repolith.db.models import Snapshot, SourceFile
from repolith.projects.zip_validation import ArchiveFile, read_zip_files


class RepositoryEntryNotFound(LookupError):
    pass


class SourceUnavailable(ValueError):
    pass


class LinesOutOfRange(ValueError):
    pass


@dataclass(frozen=True)
class FileNode:
    name: str
    path: str
    file_id: UUID
    status: Literal["available", "skipped"]
    skip_reason: str | None
    kind: Literal["file"] = "file"


@dataclass
class DirectoryNode:
    name: str
    path: str
    children: list[DirectoryNode | FileNode] = field(default_factory=list)
    kind: Literal["directory"] = "directory"


@dataclass(frozen=True)
class RepositoryTree:
    snapshot_id: UUID
    tree: list[DirectoryNode | FileNode]
    available_count: int
    skipped_count: int


@dataclass(frozen=True)
class FileExcerpt:
    file_id: UUID
    path: str
    start_line: int
    end_line: int
    total_lines: int
    text: str


def archive_directory() -> Path:
    return Path(environ.get("ARCHIVE_DIR", "/data/archives"))


def save_source_files(connection: Connection, snapshot_id: UUID, files: list[ArchiveFile]) -> None:
    connection.execute(
        insert(SourceFile),
        [{"snapshot_id": snapshot_id, **asdict(file)} for file in files],
    )


@contextmanager
def _snapshot_connection(database: Engine, snapshot_id: UUID) -> Iterator[Connection]:
    first_file = select(SourceFile.id).where(SourceFile.snapshot_id == snapshot_id).limit(1)

    with database.begin() as connection:
        if connection.scalar(first_file) is None:
            # Архивы, загруженные до миграции 0003, дополняем при первом чтении.
            snapshot = connection.execute(
                select(Snapshot.archive_key, Snapshot.archive_size, Snapshot.source_hash)
                .where(Snapshot.id == snapshot_id)
                .with_for_update()
            ).one_or_none()
            if snapshot is None:
                raise RepositoryEntryNotFound("Версия репозитория не найдена.")
            if connection.scalar(first_file) is None:
                if snapshot.archive_key != f"{snapshot_id}.zip":
                    raise OSError("Недопустимый ключ сохранённого архива.")
                path = archive_directory() / snapshot.archive_key
                if path.stat().st_size != snapshot.archive_size:
                    raise OSError("Размер сохранённого архива не совпадает с исходным.")
                with path.open("rb") as archive:
                    if file_digest(archive, "sha256").hexdigest() != snapshot.source_hash:
                        raise OSError("Контрольная сумма сохранённого архива не совпадает с исходной.")
                files = read_zip_files(path)
                save_source_files(connection, snapshot_id, files)

        yield connection


def get_repository_tree(database: Engine, snapshot_id: UUID) -> RepositoryTree:
    with _snapshot_connection(database, snapshot_id) as connection:
        rows = connection.execute(
            select(SourceFile.id, SourceFile.path, SourceFile.skip_reason)
            .where(SourceFile.snapshot_id == snapshot_id)
        ).all()

    root = DirectoryNode("", "")
    directories = {"": root}
    skipped_count = 0
    for file_id, path, reason in rows:
        parts = path.split("/")
        parent = root
        prefix = ""
        for name in parts[:-1]:
            prefix = f"{prefix}/{name}" if prefix else name
            directory = directories.get(prefix)
            if directory is None:
                directory = DirectoryNode(name, prefix)
                directories[prefix] = directory
                parent.children.append(directory)
            parent = directory

        if reason is not None:
            skipped_count += 1
        parent.children.append(
            FileNode(parts[-1], path, file_id, "skipped" if reason else "available", reason)
        )

    for directory in directories.values():
        directory.children.sort(key=lambda node: (node.kind, node.name.casefold(), node.name))

    return RepositoryTree(snapshot_id, root.children, len(rows) - skipped_count, skipped_count)


def get_file_excerpt(
    database: Engine,
    snapshot_id: UUID,
    file_ref: UUID | str,
    start: int,
    end: int | None,
) -> FileExcerpt:
    match = SourceFile.id == file_ref if isinstance(file_ref, UUID) else SourceFile.path == file_ref
    with _snapshot_connection(database, snapshot_id) as connection:
        row = connection.execute(
            select(SourceFile.id, SourceFile.path, SourceFile.text)
            .where(SourceFile.snapshot_id == snapshot_id, match)
        ).one_or_none()

    if row is None:
        raise RepositoryEntryNotFound("Файл в указанной версии не найден.")
    if row.text is None:
        raise SourceUnavailable("Содержимое пропущенного файла недоступно.")

    with StringIO(row.text) as stream:
        lines = stream.readlines()
    total = len(lines)
    if total == 0:
        if start == 1 and end is None:
            return FileExcerpt(row.id, row.path, 1, 0, 0, "")
        raise LinesOutOfRange("В файле нет строк.")
    last = total if end is None else end
    if start > last or last > total:
        raise LinesOutOfRange(f"Укажите диапазон строк от 1 до {total}.")

    return FileExcerpt(row.id, row.path, start, last, total, "".join(lines[start - 1:last]))
