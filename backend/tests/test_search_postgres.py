from io import BytesIO
from os import getenv
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from repolith.db.session import engine
from repolith.main import app


BACKEND = Path(__file__).resolve().parents[1]
DEMO_REPOSITORY = BACKEND.parent / "fixtures" / "demo-repository"


@pytest.fixture
def postgres_search(tmp_path, monkeypatch):
    database_url = getenv("REPOLITH_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Задайте REPOLITH_TEST_DATABASE_URL для тестов PostgreSQL.")

    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        pytest.fail("Для проверок полнотекстового поиска требуется PostgreSQL.")
    admin = create_engine(url)
    schema = f"repolith_test_{uuid4().hex}"
    with admin.begin() as connection:
        connection.execute(CreateSchema(schema))

    scoped_url = url.update_query_dict({"options": f"-csearch_path={schema}"})
    monkeypatch.setenv("DATABASE_URL", scoped_url.render_as_string(hide_password=False))
    monkeypatch.setenv("ARCHIVE_DIR", str(tmp_path / "archives"))
    monkeypatch.setenv("IMPORT_DIR", str(tmp_path / "imports"))
    engine.cache_clear()
    database = engine()
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    try:
        command.upgrade(config, "head")
        with TestClient(app) as client:
            yield client, config, database, schema
    finally:
        database.dispose()
        engine.cache_clear()
        with admin.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        admin.dispose()


def _upload(client, files: dict[str, bytes]) -> str:
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)

    response = client.post(
        "/api/projects?name=Search", content=output.getvalue(),
        headers={"Content-Type": "application/zip"},
    )
    assert response.status_code == 201, response.text
    return response.json()["snapshot_id"]


def _search(client, snapshot: str, query: str, limit: int = 5) -> list[dict]:
    response = client.get(
        f"/api/snapshots/{snapshot}/search", params={"q": query, "limit": limit}
    )
    assert response.status_code == 200, response.text
    assert response.json()["snapshot_id"] == snapshot
    assert response.json()["query"] == query
    return response.json()["results"]


def test_finds_demo_symbols_and_returns_exact_source_lines(postgres_search):
    client, _, database, schema = postgres_search
    snapshot = _upload(
        client,
        {
            path.relative_to(DEMO_REPOSITORY).as_posix(): path.read_bytes()
            for path in DEMO_REPOSITORY.rglob("*.py")
        },
    )
    for query, file, start, end in [
        ("price_for", "bookshop/catalog.py", 5, 6),
        ("calculate total", "bookshop/pricing.py", 1, 4),
        ("create_order", "bookshop/orders.py", 5, 11),
    ]:
        hit = _search(client, snapshot, query, limit=1)[0]
        assert (hit["path"], hit["start_line"], hit["end_line"]) == (file, start, end)
        excerpt = client.get(
            f"/api/snapshots/{snapshot}/files/{hit['file_id']}",
            params={"start": start, "end": end},
        ).json()
        assert hit["text"] == excerpt["text"]
        assert hit["score"] > 0

    assert _search(client, snapshot, "refund_payment") == []

    with database.connect() as connection:
        description = connection.scalar(
            text("""
                SELECT indexdef FROM pg_indexes
                WHERE schemaname = :schema AND indexname = 'ix_chunks_search_vector'
            """),
            {"schema": schema},
        )
    assert "USING gin (search_vector)" in description


def test_normalizes_compound_names_and_searches_fragment_body(postgres_search):
    client, _, _, _ = postgres_search
    source = b"def parseHTTPResponse():\n    marker = 'bodyonly'\n    return marker"
    snapshot = _upload(client, {"client.py": source})
    for query in ("parse_http_response", "parseHTTPResponse", "http response", "bodyonly"):
        hit = _search(client, snapshot, query)[0]
        assert hit["symbol"] == "parseHTTPResponse"
        assert hit["text"] == source.decode()


def test_long_fragment_keeps_full_text_in_results(postgres_search):
    client, _, _, _ = postgres_search
    source = b'def long_text(): return "startmarker ' + b"word " * 7_000 + b'endmarker"'
    snapshot = _upload(client, {"long.py": source})
    assert _search(client, snapshot, "startmarker")[0]["text"] == source.decode()
    assert _search(client, snapshot, "endmarker") == []


def test_search_keeps_versions_separate_and_handles_empty_results(postgres_search):
    client, _, _, _ = postgres_search
    first = _upload(client, {"same.py": b"def refund_payment(): return 'first'\n"})
    second = _upload(client, {"same.py": b"def validate_payment(): return 'second'\n"})
    assert _search(client, first, "refund_payment")[0]["text"].endswith("'first'\n")
    assert _search(client, second, "refund_payment") == []
    assert _search(client, second, "validate_payment")[0]["text"].endswith("'second'\n")
    assert _search(client, second, " & | ! ") == []
    assert _search(client, second, " ") == []
    assert client.get(f"/api/snapshots/{uuid4()}/search", params={"q": "payment"}).status_code == 404


def test_migration_builds_index_for_previously_saved_fragments(postgres_search):
    client, config, _, _ = postgres_search
    snapshot = _upload(client, {"legacy.py": b"def legacyFunction(): return 42\n"})
    before = _search(client, snapshot, "legacy function")[0]
    command.downgrade(config, "0004")
    command.upgrade(config, "head")

    assert _search(client, snapshot, "legacy function") == [before]
