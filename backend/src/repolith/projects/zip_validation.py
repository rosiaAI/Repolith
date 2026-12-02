import stat
from pathlib import Path, PureWindowsPath
from unicodedata import normalize
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo
from zlib import error as ZlibError


MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
MAX_ENTRIES = 500
READ_SIZE = 64 * 1024


class InvalidArchive(ValueError):
    pass


class ArchiveLimitExceeded(ValueError):
    pass


def _entry_key(entry: ZipInfo) -> tuple[str, ...]:
    name = entry.orig_filename
    parts = name.removesuffix("/").split("/")
    if len(name) > 1024 or "\\" in name or any(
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


def validate_zip(path: Path) -> None:
    try:
        with ZipFile(path) as archive:
            entries = archive.infolist()
            _validate_entries(entries)
            _check_expanded_size(sum(entry.file_size for entry in entries))

            expanded_size = 0
            for entry in entries:
                with archive.open(entry) as source:
                    while chunk := source.read(READ_SIZE):
                        expanded_size += len(chunk)
                        _check_expanded_size(expanded_size)
    except (BadZipFile, EOFError, NotImplementedError, UnicodeError, ZlibError) as error:
        raise InvalidArchive("Файл не является ZIP-архивом или повреждён.") from error
