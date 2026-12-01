from functools import cache
from os import environ

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine, make_url


def database_url() -> URL:
    if "DATABASE_URL" in environ:
        return make_url(environ["DATABASE_URL"])

    return URL.create(
        "postgresql+psycopg",
        username=environ["POSTGRES_USER"],
        password=environ["POSTGRES_PASSWORD"],
        host=environ.get("POSTGRES_HOST", "db"),
        database=environ["POSTGRES_DB"],
    )


@cache
def engine() -> Engine:
    return create_engine(
        database_url(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
    )
