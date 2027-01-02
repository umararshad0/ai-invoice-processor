
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db
from app.models.invoice import Invoice
from app.config import settings
import app.api.invoices as invoice_api
from app.services.bedrock_service import strip_code_fence


# Create an isolated in-memory SQLite database for tests.
TEST_DATABASE_URL = "sqlite://"
TEST_API_KEY = "test-only-key-for-invoice-api"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "api_key", TEST_API_KEY)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # Prevent tests from writing into the real uploads directory.
    monkeypatch.setattr(invoice_api, "UPLOAD_DIR", tmp_path)

    # Mock PDF extraction and Bedrock.
    monkeypatch.setattr(
        invoice_api,
        "extract_pdf_text",
        lambda content: "Sample invoice text"
    )

    monkeypatch.setattr(
        invoice_api,
        "extract_invoice_data",
        lambda text: {
            "invoice_number": "TEST-1001",
            "supplier_name": "Test Supplier Ltd",
            "invoice_date": "2026-10-15",
            "due_date": "2026-11-15",
            "subtotal": 1000.00,
            "tax_amount": 180.00,
            "total_amount": 1180.00,
            "currency": "USD",
            "line_items": [],
            "confidence": {
                "invoice_number": 98,
                "supplier_name": 95,
                "invoice_date": 97,
                "due_date": 90,
                "subtotal": 99,
                "tax_amount": 96,
                "tax_rate": 95,
                "total_amount": 99,
                "currency": 100
            }
        }
    )

    with TestClient(app, headers={"X-API-Key": TEST_API_KEY}) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def upload_test_invoice(client):
    return client.post(
        "/invoices/upload",
        files={
            "file": (
                "test-invoice.pdf",
                b"%PDF-1.4\nTest PDF content",
                "application/pdf"
            )
        }
    )


def test_health_endpoint(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_reject_non_pdf_upload(client):
    response = client.post(
        "/invoices/upload",
        files={
            "file": (
                "invoice.txt",
                b"Not a PDF",
                "text/plain"
            )
        }
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Only PDF files are accepted."


def test_successful_invoice_upload(client):
    response = upload_test_invoice(client)

    assert response.status_code == 200

    data = response.json()

    assert data["invoice_id"] == 1
    assert data["status"] == "pending_review"
    assert data["duplicate"] is False
    assert data["invoice"]["invoice_number"] == "TEST-1001"


def test_duplicate_invoice_detection(client):
    first_response = upload_test_invoice(client)
    second_response = upload_test_invoice(client)

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first = first_response.json()
    second = second_response.json()

    assert second["duplicate"] is True
    assert second["duplicate_of_invoice_id"] == first["invoice_id"]
    assert second["status"] == "needs_review"


def test_invoice_retrieval(client):
    upload_response = upload_test_invoice(client)
    invoice_id = upload_response.json()["invoice_id"]

    response = client.get(f"/invoices/{invoice_id}")

    assert response.status_code == 200
    assert response.json()["id"] == invoice_id


def test_invoice_approval(client):
    upload_response = upload_test_invoice(client)
    invoice_id = upload_response.json()["invoice_id"]

    response = client.post(
        f"/invoices/{invoice_id}/review",
        json={"action": "approve"}
    )

    assert response.status_code == 200
    assert response.json()["invoice"]["status"] == "approved"


def test_duplicate_invoice_cannot_be_approved(client):
    upload_test_invoice(client)
    duplicate_response = upload_test_invoice(client)

    duplicate_id = duplicate_response.json()["invoice_id"]

    response = client.post(
        f"/invoices/{duplicate_id}/review",
        json={"action": "approve"}
    )

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "This invoice needs correction before approval."
    )


def test_invoice_rejection(client):
    upload_response = upload_test_invoice(client)
    invoice_id = upload_response.json()["invoice_id"]

    response = client.post(
        f"/invoices/{invoice_id}/review",
        json={"action": "reject"}
    )

    assert response.status_code == 200
    assert response.json()["invoice"]["status"] == "rejected"



def test_approval_creates_audit_log(client):
    upload_response = upload_test_invoice(client)
    invoice_id = upload_response.json()["invoice_id"]

    review_response = client.post(
        f"/invoices/{invoice_id}/review",
        json={"action": "approve"},
    )
    assert review_response.status_code == 200

    audit_response = client.get(f"/invoices/{invoice_id}/audit")

    assert audit_response.status_code == 200
    data = audit_response.json()

    assert data["count"] == 1
    event = data["audit_history"][0]
    assert event["action"] == "approve"
    assert event["previous_status"] == "pending_review"
    assert event["new_status"] == "approved"


def test_rejection_creates_audit_log(client):
    upload_response = upload_test_invoice(client)
    invoice_id = upload_response.json()["invoice_id"]

    review_response = client.post(
        f"/invoices/{invoice_id}/review",
        json={"action": "reject"},
    )
    assert review_response.status_code == 200

    audit_response = client.get(f"/invoices/{invoice_id}/audit")

    assert audit_response.status_code == 200
    event = audit_response.json()["audit_history"][0]

    assert event["action"] == "reject"
    assert event["previous_status"] == "pending_review"
    assert event["new_status"] == "rejected"


def test_correction_creates_audit_log(client):
    upload_test_invoice(client)
    duplicate_response = upload_test_invoice(client)
    invoice_id = duplicate_response.json()["invoice_id"]

    correction_response = client.patch(
        f"/invoices/{invoice_id}",
        json={"invoice_number": "TEST-1002"},
    )

    assert correction_response.status_code == 200
    assert correction_response.json()["invoice"]["status"] == "pending_review"

    audit_response = client.get(f"/invoices/{invoice_id}/audit")

    assert audit_response.status_code == 200
    data = audit_response.json()

    assert data["count"] == 1
    event = data["audit_history"][0]

    assert event["action"] == "correct"
    assert event["previous_status"] == "needs_review"
    assert event["new_status"] == "pending_review"
    assert event["changes"]["invoice_number"]["old"] == "TEST-1001"
    assert event["changes"]["invoice_number"]["new"] == "TEST-1002"


def test_audit_history_for_unknown_invoice_returns_404(client):
    response = client.get("/invoices/9999/audit")

    assert response.status_code == 404
    assert response.json()["detail"] == "Invoice not found."



def test_low_confidence_invoice_requires_review(client, monkeypatch):
    from app.api import invoices as invoice_api

    expected_confidence = {
        "invoice_number": 98,
        "supplier_name": 95,
        "invoice_date": 97,
        "due_date": 90,
        "subtotal": 99,
        "tax_amount": 96,
        "tax_rate": 95,
        "total_amount": 65,
        "currency": 100,
    }

    extracted = {
        "invoice_number": "TEST-LOW-1001",
        "supplier_name": "Low Confidence Supplier",
        "invoice_date": "2026-10-15",
        "due_date": "2026-11-15",
        "subtotal": 1000.00,
        "tax_amount": 180.00,
        "total_amount": 1180.00,
        "currency": "USD",
        "confidence": expected_confidence.copy(),
    }

    monkeypatch.setattr(
        invoice_api,
        "extract_invoice_data",
        lambda text: extracted,
    )

    response = upload_test_invoice(client)

    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "needs_review"
    assert data["invoice"]["confidence_scores"] == expected_confidence
    assert data["invoice"]["low_confidence_fields"] == ["total_amount"]



def test_invoice_line_items_are_persisted_and_returned(client, monkeypatch):
    extracted = invoice_api.extract_invoice_data("Sample invoice text")
    extracted["line_items"] = [{
        "description": "Product A",
        "quantity": 2,
        "unit_price": 500,
        "tax_rate": 18,
        "tax_amount": 180,
        "line_total": 1180,
    }]
    monkeypatch.setattr(
        invoice_api,
        "extract_invoice_data",
        lambda text: extracted,
    )

    upload_response = upload_test_invoice(client)
    assert upload_response.status_code == 200

    invoice_id = upload_response.json()["invoice_id"]
    upload_item = upload_response.json()["invoice"]["line_items"][0]

    assert upload_item["description"] == "Product A"
    assert upload_item["quantity"] == "2.0000"
    assert upload_item["unit_price"] == "500.0000"
    assert upload_item["tax_amount"] == "180.0000"
    assert upload_item["line_total"] == "1180.0000"

    detail_response = client.get(f"/invoices/{invoice_id}")
    assert detail_response.status_code == 200
    assert len(detail_response.json()["line_items"]) == 1

    list_response = client.get("/invoices/")
    assert list_response.status_code == 200
    assert len(list_response.json()["invoices"][0]["line_items"]) == 1


def test_invalid_line_item_requires_invoice_review(client, monkeypatch):
    extracted = invoice_api.extract_invoice_data("Sample invoice text")
    extracted["line_items"] = [{
        "description": "Product A",
        "quantity": 2,
        "unit_price": 500,
        "tax_rate": 18,
        "tax_amount": 180,
        "line_total": 1000,
    }]
    monkeypatch.setattr(
        invoice_api,
        "extract_invoice_data",
        lambda text: extracted,
    )

    response = upload_test_invoice(client)

    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "needs_review"
    assert data["validation"]["valid"] is False
    assert any(
        "line total does not match" in error
        for error in data["validation"]["errors"]
    )


def use_extraction(monkeypatch, confidence=None, **overrides):
    base = invoice_api.extract_invoice_data("Sample invoice text")
    base.update(overrides)
    base["confidence"].update(confidence or {})
    monkeypatch.setattr(
        invoice_api,
        "extract_invoice_data",
        lambda text: {**base, "confidence": dict(base["confidence"])},
    )


def test_header_correction_does_not_bypass_line_item_errors(client, monkeypatch):
    use_extraction(monkeypatch, line_items=[{
        "description": "Product A",
        "quantity": 2,
        "unit_price": 500,
        "tax_rate": 18,
        "tax_amount": 180,
        "line_total": 1,
    }])
    invoice_id = upload_test_invoice(client).json()["invoice_id"]

    response = client.patch(f"/invoices/{invoice_id}", json={"currency": "USD"})

    assert response.status_code == 422
    assert client.get(f"/invoices/{invoice_id}").json()["status"] == "needs_review"


def test_rejection_audit_records_actual_previous_status(client):
    upload_test_invoice(client)
    duplicate_id = upload_test_invoice(client).json()["invoice_id"]

    client.post(f"/invoices/{duplicate_id}/review", json={"action": "reject"})

    history = client.get(f"/invoices/{duplicate_id}/audit").json()["audit_history"]
    assert history[0]["previous_status"] == "needs_review"


def test_absent_optional_field_does_not_force_review(client, monkeypatch):
    use_extraction(monkeypatch, confidence={"tax_rate": 0})

    data = upload_test_invoice(client).json()

    assert data["status"] == "pending_review"
    assert data["invoice"]["low_confidence_fields"] == []


def test_absent_total_still_requires_review(client, monkeypatch):
    use_extraction(monkeypatch, confidence={"total_amount": 0}, total_amount=None)

    data = upload_test_invoice(client).json()

    assert data["status"] == "needs_review"
    assert data["invoice"]["low_confidence_fields"] == ["total_amount"]


def test_extraction_error_details_are_not_exposed(client, monkeypatch):
    def fail(text):
        raise RuntimeError("arn:aws:iam::123456789012:role/secret")

    monkeypatch.setattr(invoice_api, "extract_invoice_data", fail)

    response = upload_test_invoice(client)

    assert response.status_code == 502
    assert response.json()["detail"] == "Invoice AI extraction failed."


@pytest.mark.parametrize("text", [
    '{"a": 1}',
    '```json\n{"a": 1}\n```',
    '```\n{"a": 1}\n```\n',
])
def test_strip_code_fence(text):
    assert strip_code_fence(text) == '{"a": 1}'


def line(net, tax):
    return {
        "description": "Product A",
        "quantity": 1,
        "unit_price": net,
        "tax_rate": None,
        "tax_amount": tax,
        "line_total": net + tax,
    }


@pytest.mark.parametrize("items, status", [
    ([line(1000, 180)], "pending_review"),
    ([line(600, 108), line(400, 72)], "pending_review"),
    ([line(1000, 0)], "pending_review"),  # tax shown only on the invoice
    ([line(600, 108)], "needs_review"),  # a line was missed
    ([line(1000, 180), line(50, 9)], "needs_review"),  # an extra line
])
def test_line_items_are_reconciled_with_totals(client, monkeypatch, items, status):
    use_extraction(monkeypatch, line_items=items)

    assert upload_test_invoice(client).json()["status"] == status


def test_totals_mismatch_can_be_approved_only_with_a_reason(client, monkeypatch):
    use_extraction(monkeypatch, line_items=[line(900, 162)])
    url = f"/invoices/{upload_test_invoice(client).json()['invoice_id']}"

    assert client.post(f"{url}/review", json={"action": "approve"}).status_code == 409

    corrected = client.patch(url, json={"currency": "USD"}).json()
    assert corrected["invoice"]["status"] == "needs_review"
    assert corrected["warnings"]

    response = client.post(
        f"{url}/review",
        json={"action": "approve", "override_reason": "Includes shipping"},
    )

    assert response.status_code == 200
    history = client.get(f"{url}/audit").json()["audit_history"]
    assert history[0]["changes"]["override_reason"] == "Includes shipping"


def test_override_cannot_approve_a_duplicate(client, monkeypatch):
    use_extraction(monkeypatch, line_items=[line(900, 162)])
    upload_test_invoice(client)
    duplicate_id = upload_test_invoice(client).json()["invoice_id"]

    response = client.post(
        f"/invoices/{duplicate_id}/review",
        json={"action": "approve", "override_reason": "Includes shipping"},
    )

    assert response.status_code == 409


@pytest.mark.parametrize("currency, amounts, shown", [
    ("USD", (1000, 180, 1180), "1180.00"),
    ("KWD", (1000.123, 180, 1180.123), "1180.123"),
])
def test_amounts_keep_currency_precision(client, monkeypatch, currency, amounts, shown):
    subtotal, tax, total = amounts
    use_extraction(
        monkeypatch, currency=currency,
        subtotal=subtotal, tax_amount=tax, total_amount=total,
    )

    invoice_id = upload_test_invoice(client).json()["invoice_id"]

    assert client.get(f"/invoices/{invoice_id}").json()["total_amount"] == shown


@pytest.mark.parametrize("field, value", [
    ("due_date", "15/11/2026"),
    ("total_amount", "1,180.00"),
    ("total_amount", 1e50),
    ("currency", "EURO"),
    ("invoice_number", "X" * 101),
    ("tax_rate", "18%"),
])
def test_unreadable_value_is_saved_for_review(client, monkeypatch, field, value):
    use_extraction(monkeypatch, **{field: value})

    response = upload_test_invoice(client)

    assert response.status_code == 200
    assert response.json()["status"] == "needs_review"
    url = f"/invoices/{response.json()['invoice_id']}"
    assert client.get(url).json()[field] is None
    history = client.get(f"{url}/audit").json()["audit_history"]
    assert history[0]["changes"][field]["old"] == str(value)


def test_unreadable_field_must_be_addressed_by_correction(client, monkeypatch):
    use_extraction(monkeypatch, due_date="15/11/2026")
    url = f"/invoices/{upload_test_invoice(client).json()['invoice_id']}"

    assert client.patch(url, json={"currency": "USD"}).status_code == 422

    response = client.patch(url, json={"due_date": "2026-11-15"})

    assert response.status_code == 200
    assert response.json()["invoice"]["status"] == "pending_review"


def corrected_item(**overrides):
    item = {
        "description": "Product A",
        "quantity": "2",
        "unit_price": "500",
        "tax_amount": "180",
        "line_total": "1180",
    }
    return {**item, **overrides}


def upload_with_bad_line(client, monkeypatch):
    use_extraction(monkeypatch, line_items=[{
        "description": "Product A",
        "quantity": 2,
        "unit_price": 500,
        "tax_rate": None,
        "tax_amount": 180,
        "line_total": 1,
    }])
    return f"/invoices/{upload_test_invoice(client).json()['invoice_id']}"


def test_line_items_can_be_corrected_and_approved(client, monkeypatch):
    url = upload_with_bad_line(client, monkeypatch)

    response = client.patch(url, json={"line_items": [corrected_item()]})

    assert response.status_code == 200
    assert response.json()["invoice"]["status"] == "pending_review"
    items = client.get(url).json()["line_items"]
    assert [item["line_total"] for item in items] == ["1180.0000"]
    change = client.get(f"{url}/audit").json()["audit_history"][0]["changes"]
    assert change["line_items"]["old"][0]["line_total"] == "1.0000"
    approval = client.post(f"{url}/review", json={"action": "approve"})
    assert approval.status_code == 200


@pytest.mark.parametrize("line_items", [
    None,
    [corrected_item(quantity="0")],
    [corrected_item(line_total="5")],
])
def test_invalid_line_item_correction_changes_nothing(client, monkeypatch, line_items):
    url = upload_with_bad_line(client, monkeypatch)
    before = client.get(url).json()

    response = client.patch(url, json={"line_items": line_items})

    assert response.status_code == 422
    assert client.get(url).json() == before
