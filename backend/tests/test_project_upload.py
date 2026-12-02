from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from repolith.db.models import Base, Project, Snapshot
from repolith.db.session import engine
from repolith.main import app
from repolith.projects.zip_validation import MAX_ARCHIVE_BYTES, MAX_ENTRIES, MAX_EXPANDED_BYTES


URL = "/api/projects?name=Repolith+Demo"
ZIP_HEADERS = {"Content-Type": "application/zip"}


def zip_bytes(files: dict[str, bytes], *, compression: int = ZIP_DEFLATED) -> bytes:
    output = BytesIO()
    with ZipFile(output, "w", compression=compression) as archive:
        for path, data in files.items():
            archive.writestr(path, data)
    return output.getvalue()


@pytest.fixture
def upload_env(tmp_path, monkeypatch):
    database = create_engine(f"sqlite:///{(tmp_path / 'database.sqlite3').as_posix()}")
    Base.metadata.create_all(database)
    archives = tmp_path / "archives"
    imports = tmp_path / "imports"
    monkeypatch.setenv("ARCHIVE_DIR", str(archives))
    monkeypatch.setenv("IMPORT_DIR", str(imports))
    app.dependency_overrides[engine] = lambda: database
    try:
        with TestClient(app) as client:
            yield client, database, archives, imports
    finally:
        del app.dependency_overrides[engine]
        database.dispose()


def assert_no_upload(database, archives: Path, imports: Path) -> None:
    with Session(database) as session:
        assert session.scalars(select(Project)).first() is None
        assert session.scalars(select(Snapshot)).first() is None
    assert not list(archives.glob("*"))
    assert not list(imports.glob("*"))


def test_saves_archive_and_snapshot(upload_env):
    client, database, archives, imports = upload_env
    content = zip_bytes({"example/code.py": b"answer = 42\n"})

    response = client.post(URL, content=content, headers=ZIP_HEADERS)

    assert response.status_code == 201
    data = response.json()
    with Session(database) as session:
        project = session.scalars(select(Project)).one()
        snapshot = session.scalars(select(Snapshot)).one()
        assert data == {
            "project_id": str(project.id),
            "snapshot_id": str(snapshot.id),
            "status": "uploaded",
        }
        assert project.name == "Repolith Demo"
        assert snapshot.project_id == project.id
        assert snapshot.source_kind == "zip"
        assert snapshot.status == "uploaded"
        assert snapshot.archive_size == len(content)
        assert snapshot.source_hash == sha256(content).hexdigest()
        assert (archives / snapshot.archive_key).read_bytes() == content
    assert not list(imports.iterdir())


@pytest.mark.parametrize(
    "content",
    [
        b"not a zip",
        zip_bytes({}),
        zip_bytes({"../outside.py": b""}),
        zip_bytes({"project/code.py": b"", "project/CODE.py": b""}),
        zip_bytes({"project": b"", "project/code.py": b""}),
        zip_bytes({"readme.txt": b"original"}, compression=ZIP_STORED).replace(b"original", b"modified"),
    ],
)
def test_rejects_invalid_archive_and_cleans_up(upload_env, content):
    client, database, archives, imports = upload_env

    response = client.post(URL, content=content, headers=ZIP_HEADERS)

    assert response.status_code == 400
    assert response.json()["detail"]
    assert_no_upload(database, archives, imports)


def test_rejects_links(upload_env):
    client, database, archives, imports = upload_env
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        link = ZipInfo("link.py")
        link.create_system = 3
        link.external_attr = 0o120777 << 16
        archive.writestr(link, "example.py")

    response = client.post(URL, content=output.getvalue(), headers=ZIP_HEADERS)

    assert response.status_code == 400
    assert "ссылку" in response.json()["detail"]
    assert_no_upload(database, archives, imports)


def test_limits_declared_upload_size_before_reading(upload_env):
    client, database, archives, imports = upload_env

    response = client.post(
        URL, content=b"", headers={**ZIP_HEADERS, "Content-Length": str(MAX_ARCHIVE_BYTES + 1)}
    )

    assert response.status_code == 413
    assert not imports.exists()
    assert_no_upload(database, archives, imports)


def test_limits_stream_size_without_content_length(upload_env):
    client, database, archives, imports = upload_env

    def body():
        yield b"x" * MAX_ARCHIVE_BYTES
        yield b"x"

    response = client.post(URL, content=body(), headers=ZIP_HEADERS)

    assert response.status_code == 413
    assert imports.is_dir()
    assert_no_upload(database, archives, imports)


@pytest.mark.parametrize(
    "files",
    [
        {f"{index}.py": b"" for index in range(MAX_ENTRIES + 1)},
        {"large.txt": b"x" * (MAX_EXPANDED_BYTES + 1)},
    ],
)
def test_limits_archive_entries_and_expanded_size(upload_env, files):
    client, database, archives, imports = upload_env

    response = client.post(URL, content=zip_bytes(files), headers=ZIP_HEADERS)

    assert response.status_code == 413
    assert_no_upload(database, archives, imports)


def test_rolls_back_project_if_archive_cannot_be_saved(upload_env, monkeypatch):
    client, database, archives, imports = upload_env

    def interrupted_copy(source, destination):
        destination.write_bytes(b"partial")
        raise OSError("test I/O failure")

    monkeypatch.setattr("repolith.projects.import_repository.copyfile", interrupted_copy)
    response = client.post(URL, content=zip_bytes({"code.py": b""}), headers=ZIP_HEADERS)

    assert response.status_code == 503
    assert_no_upload(database, archives, imports)
