"""Run the .sql files the same way psql would: one statement at a time."""

from __future__ import annotations

from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]


def script_statements(script: str) -> list[str]:
    statements: list[str] = []
    buffer: list[str] = []
    for line in script.splitlines():
        stripped = line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(buffer).strip())
            buffer = []
    if any(line.strip() for line in buffer):
        statements.append("\n".join(buffer).strip())
    return statements


def execute_script(connection: psycopg.Connection, path: Path) -> None:
    script = path.read_text(encoding="utf-8")
    for statement in script_statements(script):
        connection.execute(statement)
