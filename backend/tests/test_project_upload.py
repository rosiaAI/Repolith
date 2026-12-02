from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, update
from sqlalchemy.orm import Session

from repolith.db.models import Base, Chunk, Project, Snapshot, SourceFile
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
        assert session.scalars(select(SourceFile)).first() is None
        assert session.scalars(select(Chunk)).first() is None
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
    response = client.post(
        URL, content=zip_bytes({"code.py": b"def test():\n    return 1\n"}), headers=ZIP_HEADERS
    )

    assert response.status_code == 503
    assert_no_upload(database, archives, imports)


def _upload_files(client, files: dict[str, bytes]) -> str:
    response = client.post(URL, content=zip_bytes(files), headers=ZIP_HEADERS)
    assert response.status_code == 201
    return response.json()["snapshot_id"]


def test_tree_lists_available_and_skipped_files(upload_env):
    client, database, _, _ = upload_env
    source = b"first\r\nsecond\rlast"
    snapshot = _upload_files(
        client,
        {
            "pkg/main.py": source,
            "pkg/nested/data.json": b"{}",
            "pkg/icon.png": b"\x00",
            ".git/cache.txt": b"ignored",
            "bad.txt": b"\xff",
            "binary.txt": b"abc\x00",
            "large.txt": b"a" * (1024 * 1024 + 1),
        },
    )

    response = client.get(f"/api/snapshots/{snapshot}/tree")
    assert response.status_code == 200
    data = response.json()
    assert (data["available_count"], data["skipped_count"]) == (2, 5)
    assert [node["path"] for node in data["tree"]] == [
        ".git", "pkg", "bad.txt", "binary.txt", "large.txt",
    ]
    git_dir, package, bad, binary, large = data["tree"]
    nested, icon, main = package["children"]
    assert nested["children"][0]["path"] == "pkg/nested/data.json"
    assert main["path"] == "pkg/main.py"
    assert main["status"] == "available"
    assert icon["skip_reason"] == "unsupported_type"
    assert git_dir["children"][0]["skip_reason"] == "ignored_directory"
    assert bad["skip_reason"] == "unsupported_encoding"
    assert binary["skip_reason"] == "binary_content"
    assert large["skip_reason"] == "file_too_large"
    assert client.get(f"/api/snapshots/{snapshot}/files/{icon['file_id']}").status_code == 409

    with Session(database) as session:
        stored = session.scalars(select(SourceFile).where(SourceFile.path == "pkg/main.py")).one()
        skipped = session.scalars(select(SourceFile).where(SourceFile.path == "pkg/icon.png")).one()
        assert stored.content_hash == sha256(source).hexdigest()
        assert stored.text == "first\nsecond\nlast"
        assert skipped.text is None


def test_reads_exact_lines_by_path_and_id(upload_env):
    client, _, _, _ = upload_env
    source = "# coding: cp1251\r\nprint('Привет')\r\nlast".encode("cp1251")
    snapshot = _upload_files(client, {"pkg/example.py": source})
    base = f"/api/snapshots/{snapshot}/files"

    by_path = client.get(base, params={"path": "pkg/example.py", "start": 2, "end": 2})
    assert by_path.status_code == 200
    file_id = by_path.json()["file_id"]
    assert by_path.json() == {
        "file_id": file_id,
        "path": "pkg/example.py",
        "start_line": 2,
        "end_line": 2,
        "total_lines": 3,
        "text": "print('Привет')\n",
    }

    by_id = client.get(f"{base}/{file_id}", params={"start": 2})
    assert by_id.status_code == 200
    assert by_id.json()["text"] == "print('Привет')\nlast"
    assert by_id.json()["end_line"] == 3


def test_file_access_is_scoped_to_the_snapshot(upload_env):
    client, _, _, _ = upload_env
    first = _upload_files(client, {"same.py": b"first", "private.py": b"secret"})
    second = _upload_files(client, {"same.py": b"second"})
    first_file = client.get(f"/api/snapshots/{first}/files", params={"path": "same.py"}).json()
    second_base = f"/api/snapshots/{second}/files"

    assert client.get(f"{second_base}/{first_file['file_id']}").status_code == 404
    assert client.get(second_base, params={"path": "private.py"}).status_code == 404
    assert client.get(second_base, params={"path": "same.py"}).json()["text"] == "second"
    assert client.get(f"/api/snapshots/{uuid4()}/tree").status_code == 404


def test_tree_handles_the_maximum_path_depth(upload_env):
    client, _, _, _ = upload_env
    path = "/".join(["dir"] * 63 + ["code.py"])
    snapshot = _upload_files(client, {path: b"answer = 42"})

    response = client.get(f"/api/snapshots/{snapshot}/tree")
    assert response.status_code == 200
    node = response.json()["tree"][0]
    while node["kind"] == "directory":
        node = node["children"][0]
    assert node["path"] == path


def test_rejects_invalid_line_ranges_and_handles_empty_files(upload_env):
    client, _, _, _ = upload_env
    snapshot = _upload_files(client, {"code.py": b"a\nb\n", "empty.py": b""})
    url = f"/api/snapshots/{snapshot}/files"

    for query in [{"start": 3}, {"end": 3}, {"start": 2, "end": 1}]:
        response = client.get(url, params={"path": "code.py", **query})
        assert response.status_code == 416
    assert client.get(url, params={"path": "code.py", "start": 0}).status_code == 422
    response = client.get(url, params={"path": "empty.py"})
    assert response.status_code == 200
    assert response.json()["total_lines"] == 0
    assert response.json()["text"] == ""


def test_loads_files_for_an_existing_snapshot_once(upload_env):
    client, database, archives, _ = upload_env
    content = zip_bytes({"legacy.py": b"legacy = True"})
    snapshot_id = uuid4()
    archives.mkdir()
    path = archives / f"{snapshot_id}.zip"
    path.write_bytes(content)
    with Session(database) as session, session.begin():
        project = Project(name="Существующий проект")
        session.add(project)
        session.flush()
        session.add(Snapshot(
            id=snapshot_id,
            project_id=project.id,
            archive_key=path.name,
            archive_size=len(content),
            source_hash=sha256(content).hexdigest(),
            source_kind="zip",
            status="uploaded",
        ))

    base = f"/api/snapshots/{snapshot_id}"
    first_tree = client.get(f"{base}/tree")
    assert first_tree.status_code == 200
    file_id = first_tree.json()["tree"][0]["file_id"]
    path.unlink()
    assert client.get(f"{base}/tree").json() == first_tree.json()
    assert client.get(f"{base}/files/{file_id}").json()["text"] == "legacy = True"


def test_import_persists_chunks_and_warning_without_stopping_other_files(upload_env):
    client, database, _, _ = upload_env
    source = b"import time\n\n@track\ndef calculate():\n    return 5\n"
    snapshot = _upload_files(
        client,
        {"good.py": source, "broken.py": b"def broken(:\n    pass\n", "notes.md": b"notes"},
    )
    base = f"/api/snapshots/{snapshot}"
    tree = client.get(f"{base}/tree").json()
    files = {node["path"]: node for node in tree["tree"]}
    assert tree["available_count"] == 3
    assert files["good.py"]["parse_status"] == "parsed"
    assert files["broken.py"]["parse_status"] == "fallback"
    assert "строке 1" in files["broken.py"]["parse_warning"]
    assert files["notes.md"]["parse_status"] is None

    good = f"{base}/files/{files['good.py']['file_id']}"
    response = client.get(f"{good}/chunks")
    assert response.status_code == 200
    result = response.json()
    assert result["path"] == "good.py"
    assert result["parse_status"] == "parsed"
    chunk = next(item for item in result["chunks"] if item["symbol"] == "calculate")
    assert (chunk["kind"], chunk["start_line"], chunk["end_line"]) == ("function", 3, 5)
    excerpt = client.get(good, params={"start": chunk["start_line"], "end": chunk["end_line"]})
    assert excerpt.json()["text"] == "@track\ndef calculate():\n    return 5\n"

    with Session(database) as session:
        chunks = session.scalars(select(Chunk)).all()
        assert {item.kind for item in chunks} == {"module", "function", "fallback"}

    other_snapshot = _upload_files(client, {"good.py": b"def other(): pass"})
    assert client.get(
        f"/api/snapshots/{other_snapshot}/files/{files['good.py']['file_id']}/chunks"
    ).status_code == 404


def test_analyzes_existing_files_only_once(upload_env):
    client, database, _, _ = upload_env
    snapshot = _upload_files(client, {"code.py": b"def f():\n    return 1"})
    with database.begin() as connection:
        connection.execute(delete(Chunk))
        connection.execute(update(SourceFile).values(parse_status=None, parse_warning=None))

    base = f"/api/snapshots/{snapshot}"
    file_id = client.get(f"{base}/tree").json()["tree"][0]["file_id"]
    first = client.get(f"{base}/files/{file_id}/chunks").json()
    assert first["parse_status"] == "parsed"
    assert len(first["chunks"]) == 1
    assert client.get(f"{base}/files/{file_id}/chunks").json() == first
