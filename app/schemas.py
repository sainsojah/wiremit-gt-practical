"""Request and response shapes. JSON uses the field names from the brief."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.fees import CENTS_MESSAGE, RANGE_MESSAGE, amount_in_range, parse_amount

TransferStatus = Literal["PENDING", "PAID", "FAILED", "CANCELLED"]


class CreateTransfer(BaseModel):
    customerId: int = Field(gt=0)
    recipientId: int = Field(gt=0)
    amount: Decimal

    @field_validator("amount", mode="before")
    @classmethod
    def parse_money(cls, value: object) -> Decimal:
        # Runs before Pydantic turns the value into a Decimal, so a JSON
        # number is still the original float or string here.
        try:
            amount = parse_amount(value)
        except ValueError as exc:
            raise ValueError(CENTS_MESSAGE) from exc
        if not amount_in_range(amount):
            raise ValueError(RANGE_MESSAGE)
        return amount


class FeeQuote(BaseModel):
    """The price of a transfer before it is saved."""

    amount: str
    fee: str
    total: str


class Transfer(BaseModel):
    id: int
    customerId: int
    recipientId: int
    amount: str
    fee: str
    total: str
    status: TransferStatus
    createdAt: str
