
from app.services.invoice_validator import validate_invoice_data, validate_line_items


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
def test_valid_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "18"

    result = validate_invoice_data(data)

    assert result["valid"] is True
    assert result["errors"] == []


def test_valid_ten_percent_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "10"
    data["tax_amount"] = "100"
    data["total_amount"] = "1100"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_rejects_incorrect_tax_calculation():

    data = valid_invoice()
    data["tax_rate"] = "18"
    data["tax_amount"] = "150"
    data["total_amount"] = "1150"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any(
        "Tax amount does not match" in error
        for error in result["errors"]
    )


def test_accepts_zero_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "0"
    data["tax_amount"] = "0"
    data["total_amount"] = "1000"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_rejects_negative_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "-5"

    result = validate_invoice_data(data)

    assert result["valid"] is False


def test_rejects_tax_rate_above_100():

    data = valid_invoice()
    data["tax_rate"] = "101"

    result = validate_invoice_data(data)

    assert result["valid"] is False


def test_rejects_nan_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "NaN"

    result = validate_invoice_data(data)

    assert result["valid"] is False


def test_rejects_infinite_tax_rate():

    data = valid_invoice()
    data["tax_rate"] = "Infinity"

    result = validate_invoice_data(data)

    assert result["valid"] is False


def test_requires_subtotal_when_tax_rate_is_provided():

    data = valid_invoice()
    data["subtotal"] = None
    data["tax_rate"] = "18"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("Subtotal is required" in error for error in result["errors"])


def test_requires_tax_amount_when_tax_rate_is_provided():

    data = valid_invoice()
    data["tax_amount"] = None
    data["tax_rate"] = "18"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("Tax amount is required" in error for error in result["errors"])


def test_tax_calculation_respects_jpy_precision():

    data = valid_invoice()
    data["currency"] = "JPY"
    data["subtotal"] = "1000"
    data["tax_rate"] = "10"
    data["tax_amount"] = "100"
    data["total_amount"] = "1100"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_tax_calculation_uses_currency_rounding():

    data = valid_invoice()
    data["subtotal"] = "100.05"
    data["tax_rate"] = "10"
    data["tax_amount"] = "10.01"
    data["total_amount"] = "110.06"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_missing_tax_rate_preserves_existing_validation():

    data = valid_invoice()

    result = validate_invoice_data(data)

    assert result["valid"] is True
    assert result["errors"] == []


def test_accepts_tax_rate_with_two_decimal_places():
    data = valid_invoice()
    data["tax_rate"] = "18.25"
    data["tax_amount"] = "18.25"
    data["subtotal"] = "100.00"
    data["total_amount"] = "118.25"

    result = validate_invoice_data(data)

    assert result["valid"] is True


def test_rejects_tax_rate_with_more_than_two_decimal_places():
    data = valid_invoice()
    data["tax_rate"] = "18.255"
    data["tax_amount"] = "18.26"
    data["subtotal"] = "100.00"
    data["total_amount"] = "118.26"

    result = validate_invoice_data(data)

    assert result["valid"] is False
    assert any("tax_rate" in error for error in result["errors"])


# Invoice line-item validation tests

def valid_line_item():
    return {
        "description": "Product A",
        "quantity": "2",
        "unit_price": "100.00",
        "tax_rate": "10",
        "tax_amount": "20.00",
        "line_total": "220.00",
    }


def test_accepts_valid_line_item():
    result = validate_line_items([valid_line_item()], "USD")
    assert result["valid"] is True
    assert result["errors"] == []


def test_rejects_line_item_total_mismatch():
    item = valid_line_item()
    item["line_total"] = "210.00"
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("line total does not match" in e for e in result["errors"])


def test_rejects_zero_line_item_quantity():
    item = valid_line_item()
    item["quantity"] = "0"
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("quantity must be greater than zero" in e for e in result["errors"])


def test_rejects_negative_unit_price():
    item = valid_line_item()
    item["unit_price"] = "-100"
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("unit_price" in e for e in result["errors"])


def test_rejects_invalid_line_item_tax_rate():
    item = valid_line_item()
    item["tax_rate"] = "101"
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("tax_rate" in e for e in result["errors"])


def test_rejects_line_item_tax_rate_with_excess_precision():
    item = valid_line_item()
    item["tax_rate"] = "10.123"
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("tax_rate" in e for e in result["errors"])


def test_accepts_line_item_with_missing_tax_rate():
    item = valid_line_item()
    item["tax_rate"] = None
    result = validate_line_items([item], "USD")
    assert result["valid"] is True


def test_accepts_jpy_line_item_rounding():
    item = {
        "description": "Product B",
        "quantity": "1",
        "unit_price": "1000",
        "tax_rate": "10",
        "tax_amount": "100",
        "line_total": "1100",
    }
    result = validate_line_items([item], "JPY")
    assert result["valid"] is True


def test_rejects_invalid_line_item_description():
    item = valid_line_item()
    item["description"] = ""
    result = validate_line_items([item], "USD")
    assert result["valid"] is False
    assert any("description" in e for e in result["errors"])


def test_accepts_empty_line_item_list():
    result = validate_line_items([], "USD")
    assert result["valid"] is True
    assert result["errors"] == []


def test_rejects_non_list_line_items():
    result = validate_line_items(None, "USD")
    assert result["valid"] is False



def test_rejects_line_total_exceeding_currency_precision():
    item = valid_line_item()
    item["line_total"] = 220.001

    result = validate_line_items([item], "USD")

    assert result["valid"] is False
    assert any(
        "line_total exceeds the allowed" in error
        for error in result["errors"]
    )
