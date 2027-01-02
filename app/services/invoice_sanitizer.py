"""Blank out extracted header values that cannot be stored as they are."""
from datetime import date
from decimal import Decimal, InvalidOperation


def _text(max_length):
    return lambda value: isinstance(value, str) and len(value) <= max_length


def _date(value):
    try:
        date.fromisoformat(value)
    except (ValueError, TypeError):
        return False
    return True


def _number(limit, places):
    def fits(value):
        if isinstance(value, bool):
            return False
        try:
            number = Decimal(str(value))
            return (
                number.is_finite()
                and abs(number) < limit
                and number == number.quantize(Decimal(1).scaleb(-places))
            )
        except (InvalidOperation, ValueError):
            return False

    return fits


# Each check mirrors the type and size of the matching database column.
CHECKS = {
    "invoice_number": _text(100),
    "supplier_name": _text(255),
    "invoice_date": _date,
    "due_date": _date,
    "subtotal": _number(10**10, 3),
    "tax_amount": _number(10**10, 3),
    "tax_rate": _number(1000, 2),
    "total_amount": _number(10**10, 3),
    "currency": lambda value: (
        isinstance(value, str) and len(value) == 3 and value.isalpha()
    ),
}


def sanitize_invoice_data(data: dict) -> tuple[dict, dict]:
    """Return (storable data, {field: original value} for blanked fields)."""
    cleaned = dict(data)
    rejected = {}

    for field, fits in CHECKS.items():
        value = cleaned.get(field)

        if value is not None and not fits(value):
            rejected[field] = str(value)
            cleaned[field] = None

    return cleaned, rejected
