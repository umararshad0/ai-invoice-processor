from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CURRENCY_DECIMAL_PLACES = {
    "USD": 2,
    "EUR": 2,
    "GBP": 2,
    "PKR": 2,
    "INR": 2,
    "CAD": 2,
    "AUD": 2,
    "JPY": 0,
    "KRW": 0,
    "KWD": 3,
    "BHD": 3,
    "JOD": 3,
    "OMR": 3,
    "TND": 3,
}


def validate_invoice_data(data: dict) -> dict:
    errors = []

    # Validate required text fields
    required_fields = [
        "invoice_number",
        "supplier_name",
    ]

    for field in required_fields:
        value = data.get(field)

        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} is missing or invalid.")

    # Validate dates
    date_fields = ["invoice_date", "due_date"]
    parsed_dates = {}

    for field in date_fields:
        value = data.get(field)

        if value is not None:
            try:
                parsed_dates[field] = date.fromisoformat(value)
            except (ValueError, TypeError):
                errors.append(f"{field} must use YYYY-MM-DD format.")

    # Due date must not be earlier than invoice date
    if all(field in parsed_dates for field in date_fields):
        if parsed_dates["due_date"] < parsed_dates["invoice_date"]:
            errors.append("Due date cannot be earlier than invoice date.")

    # Validate monetary values
    amount_fields = ["subtotal", "tax_amount", "total_amount"]
    amounts = {}

    for field in amount_fields:
        value = data.get(field)

        if value is None:
            continue

        try:
            amount = Decimal(str(value))

            if not amount.is_finite() or amount < 0:
                raise InvalidOperation

            amounts[field] = amount

        except (InvalidOperation, ValueError, TypeError):
            errors.append(f"{field} must be a valid non-negative number.")

    # Check that subtotal + tax equals total
    if all(field in amounts for field in amount_fields):
        expected_total = amounts["subtotal"] + amounts["tax_amount"]
        actual_total = amounts["total_amount"]

        if expected_total != actual_total:
            errors.append(
                "Invoice total does not match subtotal plus tax."
            )

    # Validate currency
    currency = data.get("currency")
    decimal_places = 2

    if currency is not None:
        if (
            not isinstance(currency, str)
            or len(currency) != 3
            or not currency.isalpha()
        ):
            errors.append("Currency must be a three-letter code.")
            currency = None
        else:
            currency = currency.upper()
            decimal_places = CURRENCY_DECIMAL_PLACES.get(currency, 2)

            for field, amount in amounts.items():
                if amount != amount.quantize(
                    Decimal(1).scaleb(-decimal_places)
                ):
                    errors.append(
                        f"{field} exceeds the allowed "
                        f"{decimal_places} decimal places "
                        f"for {currency}."
                    )

    # Validate tax rate
    tax_rate_value = data.get("tax_rate")

    if tax_rate_value is not None:
        try:
            tax_rate = Decimal(str(tax_rate_value))

            if (
                not tax_rate.is_finite()
                or tax_rate < 0
                or tax_rate > 100
                or (
                    tax_rate.is_finite()
                    and tax_rate != tax_rate.quantize(Decimal("0.01"))
                )
            ):
                raise InvalidOperation

        except (InvalidOperation, ValueError, TypeError):
            errors.append(
                "tax_rate must be between 0 and 100 with at most 2 decimal places."
            )

        else:
            # A supplied tax rate requires both subtotal and tax amount.
            if "subtotal" not in amounts:
                errors.append(
                    "Subtotal is required when tax_rate is provided."
                )

            if "tax_amount" not in amounts:
                errors.append(
                    "Tax amount is required when tax_rate is provided."
                )

            # Verify calculated tax when both amounts are valid.
            if (
                "subtotal" in amounts
                and "tax_amount" in amounts
            ):
                expected_tax = (
                    amounts["subtotal"] * tax_rate / Decimal("100")
                ).quantize(
                    Decimal(1).scaleb(-decimal_places),
                    rounding=ROUND_HALF_UP,
                )

                if expected_tax != amounts["tax_amount"]:
                    errors.append(
                        "Tax amount does not match subtotal and tax rate."
                    )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
    }



def validate_line_items(line_items: list, currency: str | None = None) -> dict:
    """Validate extracted invoice line items using Decimal arithmetic."""
    errors = []

    if not isinstance(line_items, list):
        return {
            "valid": False,
            "errors": ["Line items must be a list."],
        }

    currency = currency.upper() if isinstance(currency, str) else None
    decimal_places = CURRENCY_DECIMAL_PLACES.get(currency, 2)
    rounding_unit = Decimal(1).scaleb(-decimal_places)

    for index, item in enumerate(line_items):
        prefix = f"Line item {index + 1}"

        if not isinstance(item, dict):
            errors.append(f"{prefix} must be an object.")
            continue

        description = item.get("description")
        if (
            not isinstance(description, str)
            or not description.strip()
            or len(description) > 500
        ):
            errors.append(f"{prefix}: description is missing or invalid.")

        amounts = {}

        for field in ("quantity", "unit_price", "tax_amount", "line_total"):
            try:
                value = Decimal(str(item.get(field)))
                if not value.is_finite() or value < 0:
                    raise InvalidOperation
                amounts[field] = value
            except (InvalidOperation, ValueError, TypeError):
                errors.append(
                    f"{prefix}: {field} must be a valid non-negative number."
                )

        if "quantity" in amounts and amounts["quantity"] <= 0:
            errors.append(f"{prefix}: quantity must be greater than zero.")

        tax_rate = None
        if item.get("tax_rate") is not None:
            try:
                tax_rate = Decimal(str(item["tax_rate"]))
                if (
                    not tax_rate.is_finite()
                    or tax_rate < 0
                    or tax_rate > 100
                    or tax_rate != tax_rate.quantize(Decimal("0.01"))
                ):
                    raise InvalidOperation
            except (InvalidOperation, ValueError, TypeError):
                errors.append(
                    f"{prefix}: tax_rate must be between 0 and 100 "
                    "with at most 2 decimal places."
                )
                tax_rate = None

        if all(
            field in amounts
            for field in ("quantity", "unit_price", "tax_amount", "line_total")
        ):
            expected_total = (
                amounts["quantity"] * amounts["unit_price"]
                + amounts["tax_amount"]
            ).quantize(rounding_unit, rounding=ROUND_HALF_UP)

            actual_total = amounts["line_total"].quantize(
                rounding_unit,
                rounding=ROUND_HALF_UP,
            )

            if expected_total != actual_total:
                errors.append(
                    f"{prefix}: line total does not match quantity, "
                    "unit price, and tax amount."
                )

        for field in ("tax_amount", "line_total"):
            if field in amounts and amounts[field] != amounts[field].quantize(
                rounding_unit,
                rounding=ROUND_HALF_UP,
            ):
                errors.append(
                    f"{prefix}: {field} exceeds the allowed "
                    f"{decimal_places} decimal places for {currency or 'the currency'}."
                )

    return {
        "valid": len(errors) == 0,
        "errors": errors,
    }


def reconcile_line_items(line_items: list, invoice: dict) -> list[str]:
    """
    Compare line item sums with the invoice totals.

    Call only after the invoice and its line items have passed validation.
    A mismatch can be legitimate (shipping, discounts), so callers should
    send it to a human rather than treat the data as unusable.
    """
    if not line_items:
        return []

    def number(value):
        return Decimal(str(value)) if value is not None else None

    currency = (invoice.get("currency") or "").upper()
    # Allow one minor unit for invoice-level versus per-line rounding.
    tolerance = Decimal(1).scaleb(-CURRENCY_DECIMAL_PLACES.get(currency, 2))

    gross = sum(number(item["line_total"]) for item in line_items)
    tax = sum(number(item["tax_amount"]) for item in line_items)
    subtotal = number(invoice.get("subtotal"))
    total = number(invoice.get("total_amount"))
    errors = []

    if subtotal is not None and abs(gross - tax - subtotal) > tolerance:
        errors.append("Line items do not add up to the subtotal.")

    # With no per-line tax, line totals exclude any invoice-level tax,
    # so they are only comparable to the total when there is no subtotal.
    if (
        total is not None
        and (tax > 0 or subtotal is None)
        and abs(gross - total) > tolerance
    ):
        errors.append("Line items do not add up to the total amount.")

    return errors
