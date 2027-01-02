from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class LineItemCorrection(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=4)
    unit_price: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    tax_rate: Decimal | None = Field(
        default=None, ge=0, le=100, max_digits=5, decimal_places=2
    )
    tax_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=4)
    line_total: Decimal = Field(ge=0, max_digits=14, decimal_places=4)


class InvoiceCorrection(BaseModel):
    invoice_number: str | None = Field(default=None, max_length=100)
    supplier_name: str | None = Field(default=None, max_length=255)
    invoice_date: date | None = None
    due_date: date | None = None
    subtotal: Decimal | None = Field(default=None, ge=0, max_digits=13, decimal_places=3)
    tax_amount: Decimal | None = Field(default=None, ge=0, max_digits=13, decimal_places=3)
    tax_rate: Decimal | None = Field(
        default=None,
        ge=0,
        le=100,
        max_digits=5,
        decimal_places=2
    )
    total_amount: Decimal | None = Field(default=None, ge=0, max_digits=13, decimal_places=3)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    # Replaces every line item when supplied. Omit to keep the current ones.
    line_items: list[LineItemCorrection] | None = Field(default=None, max_length=500)
