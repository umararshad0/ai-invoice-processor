"""Store three decimal places for invoice amounts.

Revision ID: 20270102_amounts
Revises: 2745d1876355
Create Date: 2027-01-02
"""
from alembic import op
import sqlalchemy as sa


revision = "20270102_amounts"
down_revision = "2745d1876355"
branch_labels = None
depends_on = None

COLUMNS = ("subtotal", "tax_amount", "total_amount")


def _resize(old: sa.Numeric, new: sa.Numeric) -> None:
    for column in COLUMNS:
        op.alter_column(
            "invoices",
            column,
            existing_type=old,
            type_=new,
            existing_nullable=True,
        )


def upgrade() -> None:
    _resize(sa.Numeric(12, 2), sa.Numeric(13, 3))


def downgrade() -> None:
    # Rounds any third decimal place.
    _resize(sa.Numeric(13, 3), sa.Numeric(12, 2))
