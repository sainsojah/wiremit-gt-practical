"""Database fixtures.

Tests never write to the database named in DATABASE_URL.
They create wiremit_test on the same local server, load schema.sql into it,
and empty it before each test. Sample rows in the Docker database stay put.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from app.db import load_local_env
from tests.db_scripts import ROOT, execute_script

TEST_DB_NAME = "wiremit_test"


def replace_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{name}", parts.query, ""))


def base_database_url() -> str:
    load_local_env()
    return os.environ.get("DATABASE_URL", "").strip() or (
        "postgresql://wiremit:wiremit@localhost:5432/wiremit"
    )


@pytest.fixture(scope="session")
def test_database_url() -> str:
    base_url = base_database_url()
    host = urlsplit(base_url).hostname
    if host not in {"localhost", "127.0.0.1"}:
        pytest.fail(
            "Refusing to create wiremit_test because DATABASE_URL is not local. "
            "Point it at localhost for tests."
        )

    admin_url = replace_database(base_url, "postgres")
    test_url = replace_database(base_url, TEST_DB_NAME)
    try:
        with psycopg.connect(admin_url, autocommit=True, connect_timeout=3) as admin:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(TEST_DB_NAME)
                )
            )
            admin.execute(
                sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DB_NAME))
            )
    except psycopg.Error as exc:
        pytest.fail(
            "PostgreSQL is not running, so the database tests cannot start. "
            "From the project folder run: docker compose up -d db\n"
            f"{exc.__class__.__name__}: {exc}"
        )

    with psycopg.connect(test_url, autocommit=True) as connection:
        # A new database is empty. Dropping public first also makes a second
        # pytest run safe if the previous wiremit_test was not fully removed.
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")
        execute_script(connection, ROOT / "schema.sql")

    os.environ["DATABASE_URL"] = test_url
    return test_url


class Rows:
    """The rows from one statement. The connection is already closed."""

    def __init__(self, rows: list[dict]):
        self._rows = rows

    def fetchone(self):
        if not self._rows:
            return None
        return self._rows[0]

    def fetchall(self):
        return list(self._rows)


class Database:
    """Run one statement at a time, then disconnect.

    The API opens its own connection for the request. If a test kept a
    connection open across that request, it could hold a lock and the test
    would wait on itself.
    """

    def __init__(self, url: str):
        self.url = url

    def connect(self) -> psycopg.Connection:
        connection = psycopg.connect(
            self.url,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=5,
        )
        connection.execute("SET TIME ZONE 'Africa/Harare'")
        return connection

    def execute(self, statement: str, params=None) -> Rows:
        with self.connect() as connection:
            cursor = connection.execute(statement, params)
            if cursor.description is None:
                return Rows([])
            return Rows(cursor.fetchall())


@pytest.fixture
def connection(test_database_url: str) -> Database:
    os.environ["DATABASE_URL"] = test_database_url
    database = Database(test_database_url)
    database.execute(
        "TRUNCATE TABLE transfers, recipients, customers RESTART IDENTITY CASCADE"
    )
    return database


@pytest.fixture
def api_data(connection):
    connection.execute(
        """
        INSERT INTO customers (id, name, email) VALUES
            (1, 'Tendai Moyo', 'tendai.moyo@example.com'),
            (2, 'Rudo Ncube', 'rudo.ncube@example.com')
        """
    )
    connection.execute(
        """
        INSERT INTO recipients (id, customer_id, name, account_reference) VALUES
            (1, 1, 'Tanaka Moyo', 'ECOCASH-0772000111'),
            (2, 2, 'Chipo Dube', 'BANK-100200300')
        """
    )
    connection.execute("SELECT setval(pg_get_serial_sequence('customers', 'id'), 2)")
    connection.execute("SELECT setval(pg_get_serial_sequence('recipients', 'id'), 2)")
    return connection


@pytest.fixture
def client(api_data):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client
