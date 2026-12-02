import stat
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from tokenize import detect_encoding
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError


MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
MAX_SOURCE_BYTES = 1024 * 1024
MAX_ENTRIES = 500
READ_SIZE = 64 * 1024
SOURCE_EXTENSIONS = {".py", ".pyi", ".md", ".txt", ".toml", ".json", ".yaml", ".yml"}
IGNORED_DIRECTORIES = {".git", ".venv", "venv", "__pycache__", "node_modules"}


class InvalidArchive(ValueError):
    pass


class ArchiveLimitExceeded(ValueError):
    pass


@dataclass(frozen=True)
class ArchiveFile:
    path: str
    content_hash: str | None = None
    text: str | None = None
    skip_reason: str | None = None


def _entry_key(entry: ZipInfo) -> tuple[str, ...]:
    name = entry.orig_filename
    parts = name.removesuffix("/").split("/")
    if len(name.encode("utf-8")) > 1024 or len(parts) > 64 or "\\" in name or any(
        part in {"", ".", ".."}
        or part.endswith((" ", "."))
        or PureWindowsPath(part).is_reserved()
        or any(ord(char) < 32 or char in ':*?"<>|' for char in part)
        for part in parts
    ):
        raise InvalidArchive("ZIP содержит недопустимый путь.")

    if entry.create_system == 3:
        mode = stat.S_IFMT(entry.external_attr >> 16)
        expected = stat.S_IFDIR if entry.is_dir() else stat.S_IFREG
        if mode not in {0, expected}:
            raise InvalidArchive("ZIP содержит ссылку или специальный файл.")

    if entry.flag_bits & 1 or entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
        raise InvalidArchive("ZIP содержит зашифрованные файлы или использует неподдерживаемое сжатие.")

    return tuple(normalize("NFC", part).casefold() for part in parts)


def _validate_entries(entries: list[ZipInfo]) -> None:
    if len(entries) > MAX_ENTRIES:
        raise ArchiveLimitExceeded(f"В ZIP должно быть не больше {MAX_ENTRIES} записей.")

    paths: dict[tuple[str, ...], bool] = {}
    for entry in entries:
        key = _entry_key(entry)
        if key in paths:
            raise InvalidArchive("ZIP содержит повторяющиеся пути.")
        paths[key] = entry.is_dir()

    if all(paths.values()):
        raise InvalidArchive("В ZIP нет файлов.")

    for path in paths:
        if any(paths.get(path[:end]) is False for end in range(1, len(path))):
            raise InvalidArchive("В ZIP один и тот же путь используется как файл и каталог.")


def _check_expanded_size(size: int) -> None:
    if size > MAX_EXPANDED_BYTES:
        raise ArchiveLimitExceeded("Объём распакованных данных превышает 30 МиБ.")


def _skip_reason(path: PurePosixPath, size: int) -> str | None:
    if any(part.casefold() in IGNORED_DIRECTORIES for part in path.parts[:-1]):
        return "ignored_directory"
    if path.suffix.casefold() not in SOURCE_EXTENSIONS:
        return "unsupported_type"
    if size > MAX_SOURCE_BYTES:
        return "file_too_large"
    return None


def _decode_file(path: PurePosixPath, content: bytearray) -> ArchiveFile:
    if b"\x00" in content:
        return ArchiveFile(path.as_posix(), skip_reason="binary_content")

    try:
        encoding = "utf-8-sig"
        if path.suffix.casefold() in {".py", ".pyi"}:
            encoding, _ = detect_encoding(BytesIO(content).readline)
        text = content.decode(encoding).replace("\r\n", "\n").replace("\r", "\n")
    except (SyntaxError, UnicodeError, LookupError):
        return ArchiveFile(path.as_posix(), skip_reason="unsupported_encoding")
    if "\x00" in text:
        return ArchiveFile(path.as_posix(), skip_reason="binary_content")

    return ArchiveFile(path.as_posix(), sha256(content).hexdigest(), text)


def read_zip_files(path: Path) -> list[ArchiveFile]:
    files = []
    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            _validate_entries(entries)
            _check_expanded_size(sum(entry.file_size for entry in entries))

            expanded_size = 0
            for entry in entries:
                entry_path = PurePosixPath(entry.filename)
                reason = _skip_reason(entry_path, entry.file_size)
                content = bytearray() if not entry.is_dir() and reason is None else None
                with archive.open(entry) as source:
                    while chunk := source.read(READ_SIZE):
                        expanded_size += len(chunk)
                        _check_expanded_size(expanded_size)
                        if content is not None:
                            content.extend(chunk)
                if not entry.is_dir():
                    files.append(
                        _decode_file(entry_path, content) if content is not None
                        else ArchiveFile(entry_path.as_posix(), skip_reason=reason)
                    )
    except (BadZipFile, EOFError, NotImplementedError, UnicodeError, ZlibError) as error:
        raise InvalidArchive("Файл не является ZIP-архивом или повреждён.") from error
    return files
