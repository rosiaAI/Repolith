from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def main() -> None:
    fixtures = Path(__file__).resolve().parent
    sources = fixtures / "demo-repository"
    archive_path = fixtures / "repolith-demo.zip"
    source_files = sorted(sources.rglob("*.py"))
    if not source_files:
        raise SystemExit("В demo-repository нет файлов Python.")

    with ZipFile(archive_path, "w", compression=ZIP_DEFLATED) as archive:
        for path in source_files:
            archive.write(path, path.relative_to(sources).as_posix())

    print(archive_path)


if __name__ == "__main__":
    main()
