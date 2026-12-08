"""PostgreSQL connections. Settings come from the environment, never from source."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]


def load_local_env(path: Path | None = None) -> None:
    """Load KEY=value lines from .env without overriding variables that are already set.

    Docker Compose injects DATABASE_URL itself. This loader is only for a
    local uvicorn or pytest process. It is intentionally tiny so we don't
    need another package.
    """
    env_file = path or (ROOT / ".env")
    if not env_file.is_file():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def database_url() -> str:
    load_local_env()
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def connect() -> psycopg.Connection:
    """Open one transaction. The caller commits, rolls back, and closes."""
    connection = psycopg.connect(
        database_url(),
        row_factory=dict_row,
        connect_timeout=3,
    )
    # "This month" and "older than 1 hour" follow the Harare calendar.
    connection.execute("SET TIME ZONE 'Africa/Harare'")
    return connection
