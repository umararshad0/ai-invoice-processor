
from app.services.invoice_validator import validate_invoice_data


def valid_invoice():
    return {
        "invoice_number": "INV-1001",
        "supplier_name": "Example Technology Ltd",
        "invoice_date": "2026-10-15",
        "due_date": "2026-11-15",
        "subtotal": 1000.00,
        "tax_amount": 180.00,
        "total_amount": 1180.00,
        "currency": "USD"
    }


def test_valid_invoice():
    result = validate_invoice_data(valid_invoice())

    assert result["valid"] is True
    assert result["errors"] == []


def test_missing_invoice_number():
    data = valid_invoice()
    data["invoice_number"] = None

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "invoice_number" in error
        for error in result["errors"]
    )


def test_missing_supplier_name():
    data = valid_invoice()
    data["supplier_name"] = ""

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "supplier_name" in error
        for error in result["errors"]
    )


def test_incorrect_invoice_total():
    data = valid_invoice()
    data["total_amount"] = 1250.00

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "total does not match" in error
        for error in result["errors"]
    )


def test_invalid_invoice_date():
    data = valid_invoice()
    data["invoice_date"] = "15-10-2026"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "invoice_date" in error
        for error in result["errors"]
    )


def test_negative_invoice_amount():
    data = valid_invoice()
    data["subtotal"] = -100.00

    result = validate_invoice_data(data)

    assert result["valid"] is False


def test_invalid_currency():
    data = valid_invoice()
    data["currency"] = "US"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "Currency" in error
        for error in result["errors"]
    )



def test_due_date_before_invoice_date():
    data = valid_invoice()
    data["invoice_date"] = "2026-10-15"
    data["due_date"] = "2026-09-15"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "Due date cannot be earlier" in error
        for error in result["errors"]
    )


def test_due_date_same_as_invoice_date():
    data = valid_invoice()
    data["invoice_date"] = "2026-10-15"
    data["due_date"] = "2026-10-15"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_rejects_non_finite_monetary_amount():
    data = valid_invoice()
    data["subtotal"] = float("inf")

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("subtotal" in error for error in result["errors"])


def test_rejects_nan_monetary_amount():
    data = valid_invoice()
    data["tax_amount"] = "NaN"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("tax_amount" in error for error in result["errors"])


def test_accepts_zero_value_invoice():
    data = valid_invoice()
    data["subtotal"] = 0
    data["tax_amount"] = 0
    data["total_amount"] = 0

    result = validate_invoice_data(data)

    assert result["valid"] is True
    assert result["errors"] == []


def test_usd_rejects_more_than_two_decimal_places():
    data = valid_invoice()
    data["subtotal"] = "1000.123"
    data["total_amount"] = "1180.123"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("USD" in error for error in result["errors"])


def test_jpy_accepts_zero_decimal_places():
    data = valid_invoice()
    data["currency"] = "JPY"
    data["subtotal"] = "1000"
    data["tax_amount"] = "180"
    data["total_amount"] = "1180"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_jpy_rejects_decimal_amounts():
    data = valid_invoice()
    data["currency"] = "JPY"
    data["subtotal"] = "1000.50"
    data["tax_amount"] = "180"
    data["total_amount"] = "1180.50"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("JPY" in error for error in result["errors"])


def test_kwd_accepts_three_decimal_places():
    data = valid_invoice()
    data["currency"] = "KWD"
    data["subtotal"] = "1000.123"
    data["tax_amount"] = "180.000"
    data["total_amount"] = "1180.123"

    result = validate_invoice_data(data)

    assert result["valid"] is True
