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
