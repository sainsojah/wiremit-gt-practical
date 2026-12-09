"""Wiremit transfers API.

Create a PENDING transfer, read it, cancel it while it is still PENDING,
and list one customer's transfers newest first.

Each request opens one database connection. If the handler finishes, we commit.
If it raises, we roll back. The handlers are ordinary functions, so the
connection stays on the same thread that opened it.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError

from app.db import connect
from app.fees import CENT, RANGE_MESSAGE, amount_in_range, calculate_fee, parse_amount
from app.schemas import CreateTransfer, FeeQuote, Transfer

logger = logging.getLogger("wiremit")

STATUSES = ("PENDING", "PAID", "FAILED", "CANCELLED")
STATIC_DIR = Path(__file__).resolve().parent / "static"

# Fixed column list. Handlers map these names to the JSON fields.
# This text is not built from user input.
TRANSFER_COLUMNS = """
    id,
    customer_id,
    recipient_id,
    amount,
    fee,
    total,
    status::text AS status,
    created_at
"""


def wait_for_database(attempts: int = 15, pause_seconds: float = 1.0) -> None:
    """Docker starts the API at the same time as Postgres. Give Postgres a moment.

    If it never answers, still start. GET /health is what reports that.
    """
    for attempt in range(1, attempts + 1):
        try:
            connection = connect()
            try:
                connection.execute("SELECT 1")
                connection.commit()
            finally:
                connection.close()
            return
        except Exception as exc:
            logger.warning(
                "database not ready (attempt %s/%s): %s",
                attempt,
                attempts,
                exc.__class__.__name__,
            )
            time.sleep(pause_seconds)
    logger.warning("starting without a database connection; /health will report it")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    wait_for_database()
    yield


app = FastAPI(
    title="Wiremit Transfers",
    version="0.1.0",
    summary="First version of the transfers service.",
    lifespan=lifespan,
)


def get_db() -> Iterator[psycopg.Connection]:
    """One connection per request. Commit only when the handler returns normally."""
    connection = connect()
    try:
        yield connection
        connection.commit()  # the handler returned normally
    except Exception:
        connection.rollback()  # a 400, 404, or 409 rolls the write back
        raise
    finally:
        connection.close()


def validation_message(exc: ValidationError) -> str:
    error = exc.errors()[0]
    parts = [str(part) for part in error["loc"] if part != "body"]
    field = parts[-1] if parts else "request"
    if error["type"] == "missing":
        return f"{field} is required"
    message = str(error["msg"]).removeprefix("Value error, ")
    if field == "amount" and message.startswith("amount"):
        return message
    return f"{field}: {message}"


def money_str(amount: Decimal) -> str:
    # Strings in the JSON, so 2.00 stays "2.00" and is not sent as a float.
    return f"{amount.quantize(CENT):.2f}"


def transfer_json(row: dict) -> dict:
    created = row["created_at"]
    if isinstance(created, datetime):
        created = created.isoformat()
    return {
        "id": row["id"],
        "customerId": row["customer_id"],
        "recipientId": row["recipient_id"],
        "amount": money_str(row["amount"]),
        "fee": money_str(row["fee"]),
        "total": money_str(row["total"]),
        "status": row["status"],
        "createdAt": created,
    }


@app.exception_handler(RequestValidationError)
def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """A bad path, query, or body is 400 with one clear message."""
    return JSONResponse(status_code=400, content={"detail": validation_message(exc)})


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    try:
        connection = connect()
        try:
            connection.execute("SELECT 1")
            connection.commit()
        finally:
            connection.close()
    except Exception as exc:
        # The exception text can contain the database URL. Don't send it to the client.
        logger.warning("health check failed: %s", exc.__class__.__name__)
        return JSONResponse(
            status_code=503,
            content={"status": "error", "detail": "database unreachable"},
        )
    return {"status": "ok"}


@app.get("/fees", response_model=FeeQuote)
def quote_fee(amount: str = Query()):
    """Price one amount. The page calls this before Create. Nothing is saved."""
    try:
        parsed = parse_amount(amount)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not amount_in_range(parsed):
        raise HTTPException(status_code=400, detail=RANGE_MESSAGE)

    fee = calculate_fee(parsed)
    total = (parsed + fee).quantize(CENT)  # the customer pays both
    return {
        "amount": money_str(parsed),
        "fee": money_str(fee),
        "total": money_str(total),
    }


@app.post("/transfers", status_code=201, response_model=Transfer)
def create_transfer(body: CreateTransfer, connection: psycopg.Connection = Depends(get_db)):
    # 400, because the brief groups a bad customer or recipient with invalid input.
    found = connection.execute(
        """
        SELECT
            EXISTS (SELECT 1 FROM customers WHERE id = %s) AS customer_exists,
            EXISTS (
                SELECT 1 FROM recipients
                WHERE id = %s AND customer_id = %s
            ) AS recipient_belongs
        """,
        (body.customerId, body.recipientId, body.customerId),
    ).fetchone()
    if not found["customer_exists"]:
        raise HTTPException(status_code=400, detail="Customer not found")
    if not found["recipient_belongs"]:
        raise HTTPException(
            status_code=400,
            detail="Recipient does not belong to this customer",
        )

    fee = calculate_fee(body.amount)
    total = (body.amount + fee).quantize(CENT)  # the customer pays both
    row = connection.execute(
        f"""
        INSERT INTO transfers (customer_id, recipient_id, amount, fee, total, status)
        VALUES (%s, %s, %s, %s, %s, 'PENDING')
        RETURNING {TRANSFER_COLUMNS}
        """,
        (body.customerId, body.recipientId, body.amount, fee, total),
    ).fetchone()
    return transfer_json(row)


@app.get("/transfers/{transfer_id}", response_model=Transfer)
def get_transfer(transfer_id: int, connection: psycopg.Connection = Depends(get_db)):
    row = connection.execute(
        f"SELECT {TRANSFER_COLUMNS} FROM transfers WHERE id = %s",
        (transfer_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    return transfer_json(row)


@app.patch("/transfers/{transfer_id}/cancel", response_model=Transfer)
def cancel_transfer(transfer_id: int, connection: psycopg.Connection = Depends(get_db)):
    # Only a PENDING row matches. A second cancel updates nothing and becomes a 409.
    row = connection.execute(
        f"""
        UPDATE transfers
        SET status = 'CANCELLED'
        WHERE id = %s AND status = 'PENDING'
        RETURNING {TRANSFER_COLUMNS}
        """,
        (transfer_id,),
    ).fetchone()
    if row is not None:
        return transfer_json(row)

    current = connection.execute(
        "SELECT status::text AS status FROM transfers WHERE id = %s",
        (transfer_id,),
    ).fetchone()
    if current is None:
        raise HTTPException(status_code=404, detail="Transfer not found")
    raise HTTPException(
        status_code=409,
        detail=f"Only a PENDING transfer can be cancelled (this one is {current['status']})",
    )


@app.get("/customers/{customer_id}/transfers", response_model=list[Transfer])
def list_transfers(
    customer_id: int,
    status: str | None = Query(default=None),
    connection: psycopg.Connection = Depends(get_db),
):
    # Check the word, then pass it as a parameter. It is never pasted into the SQL text.
    selected = None
    if status is not None and status.strip() != "":
        selected = status.strip().upper()
        if selected not in STATUSES:
            raise HTTPException(
                status_code=400,
                detail="status must be one of PENDING, PAID, FAILED, CANCELLED",
            )

    exists = connection.execute(
        "SELECT 1 FROM customers WHERE id = %s",
        (customer_id,),
    ).fetchone()
    if exists is None:
        raise HTTPException(status_code=404, detail="Customer not found")

    sql = f"SELECT {TRANSFER_COLUMNS} FROM transfers WHERE customer_id = %s"
    parameters: list[object] = [customer_id]
    if selected is not None:
        sql += " AND status = %s"
        parameters.append(selected)
    sql += " ORDER BY created_at DESC, id DESC"  # newest first; id breaks a tie
    rows = connection.execute(sql, parameters).fetchall()
    return [transfer_json(row) for row in rows]
