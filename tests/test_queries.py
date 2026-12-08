"""schema.sql constraints, and the three queries in queries.sql, against seed.sql."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import psycopg
import pytest

from app.fees import calculate_fee
from tests.db_scripts import ROOT, execute_script


def named_queries() -> dict[str, str]:
    queries: dict[str, str] = {}
    name: str | None = None
    buffer: list[str] = []
    for line in (ROOT / "queries.sql").read_text(encoding="utf-8").splitlines():
        if line.startswith("-- query:"):
            if name is not None:
                queries[name] = "\n".join(buffer).strip().rstrip(";").strip()
            name = line.split(":", 1)[1].strip()
            buffer = []
        elif name is not None:
            buffer.append(line)
    if name is not None:
        queries[name] = "\n".join(buffer).strip().rstrip(";").strip()
    return queries


@pytest.fixture
def seeded(connection):
    with connection.connect() as raw:
        execute_script(raw, Path(ROOT / "seed.sql"))
    return connection


def test_fee_function_matches_the_database_rule(connection) -> None:
    for amount in ("10.00", "50.00", "66.67", "67.50", "75.00", "100.00", "1000.00"):
        row = connection.execute(
            "SELECT GREATEST(ROUND((%s::numeric * 3) / 100, 2), 2.00) AS fee",
            (Decimal(amount),),
        ).fetchone()
        assert row["fee"] == calculate_fee(amount)


def test_database_rejects_a_fee_that_breaks_the_rule(api_data) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        api_data.execute(
            """
            INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
            VALUES (1, 1, 100.00, 9.99, 109.99, 'PENDING')
            """
        )


def test_database_rejects_a_total_that_is_not_amount_plus_fee(api_data) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        api_data.execute(
            """
            INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
            VALUES (1, 1, 100.00, 3.00, 999.00, 'PENDING')
            """
        )


def test_database_rejects_an_amount_outside_the_range(api_data) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        api_data.execute(
            """
            INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
            VALUES (1, 1, 5.00, 2.00, 7.00, 'PENDING')
            """
        )


def test_database_rejects_another_customers_recipient(api_data) -> None:
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        api_data.execute(
            """
            INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
            VALUES (2, 1, 100.00, 3.00, 103.00, 'PENDING')
            """
        )


def test_pending_transfers_older_than_one_hour(seeded) -> None:
    rows = seeded.execute(named_queries()["pending_older_than_one_hour"]).fetchall()
    found = {(row["customer_name"], row["recipient_name"], row["amount"]) for row in rows}
    assert found == {
        ("Tendai Moyo", "Kuda Ndlovu", Decimal("50.00")),
        ("Tendai Moyo", "Tanaka Moyo", Decimal("250.00")),
    }


def test_monthly_totals_follow_the_calendar_month(seeded) -> None:
    rows = seeded.execute(named_queries()["totals_this_month"]).fetchall()
    names = [row["customer_name"] for row in rows]
    totals = [row["total_amount"] for row in rows]

    assert totals == sorted(totals, reverse=True)
    assert "Rudo Ncube" in names
    assert "Nyasha Phiri" not in names
    assert "Farai Dube" not in names
    assert "Chiedza Sibanda" not in names

    this_month = seeded.execute(
        """
        SELECT COALESCE(SUM(amount), 0) AS total
        FROM transfers
        WHERE created_at >= date_trunc('month', NOW())
          AND created_at < date_trunc('month', NOW()) + INTERVAL '1 month'
        """
    ).fetchone()["total"]
    assert sum(totals, Decimal("0")) == this_month

    boundary = seeded.execute(
        """
        SELECT
            (SELECT created_at < date_trunc('month', NOW()) FROM transfers WHERE amount = 1000.00)
                AS thousand_is_last_month,
            (SELECT created_at >= date_trunc('month', NOW()) FROM transfers WHERE amount = 80.00)
                AS eighty_is_this_month,
            (SELECT created_at < date_trunc('month', NOW()) FROM transfers WHERE amount = 40.00)
                AS forty_is_last_month
        """
    ).fetchone()
    assert boundary["thousand_is_last_month"] is True
    assert boundary["eighty_is_this_month"] is True
    assert boundary["forty_is_last_month"] is True


def test_customers_who_never_sent(seeded) -> None:
    rows = seeded.execute(named_queries()["customers_who_never_sent"]).fetchall()
    assert [(row["id"], row["name"]) for row in rows] == [
        (3, "Farai Dube"),
        (4, "Chiedza Sibanda"),
    ]
