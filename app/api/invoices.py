import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import uuid4
from app.models.audit_log import AuditLog

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from sqlalchemy import func
from sqlalchemy.orm import Session
from pypdf.errors import PdfReadError

from app.database import get_db
from app.models.invoice import Invoice
from app.models.invoice_line_item import InvoiceLineItem
from app.services.pdf_extractor import extract_pdf_text
from app.services.bedrock_service import (
    CONFIDENCE_FIELDS,
    extract_invoice_data,
)
from app.services.invoice_sanitizer import sanitize_invoice_data
from app.services.invoice_validator import (
    CURRENCY_DECIMAL_PLACES,
    reconcile_line_items,
    validate_invoice_data,
    validate_line_items,
)
from app.schemas.invoice import InvoiceCorrection
from app.security import require_api_key

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/invoices",
    tags=["Invoices"],
    dependencies=[Depends(require_api_key)],
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
UPLOAD_DIR = PROJECT_ROOT / "uploads"

MAX_FILE_SIZE = 10 * 1024 * 1024
CONFIDENCE_THRESHOLD = 70
# Many valid invoices omit these, so their absence is not a reason for review.
OPTIONAL_FIELDS = {"due_date", "tax_rate"}


def find_low_confidence_fields(values: dict, scores: dict | None) -> list[str]:
    if not scores:
        return []

    return sorted(
        field
        for field in CONFIDENCE_FIELDS
        if not (field in OPTIONAL_FIELDS and values.get(field) is None)
        and scores.get(field, 0) < CONFIDENCE_THRESHOLD
    )



@router.post("/upload")
def upload_invoice(
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    # 1. Validate the uploaded file
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are accepted."
        )

    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=400,
            detail="Invalid content type. Please upload a PDF."
        )

    file_content = file.file.read(MAX_FILE_SIZE + 1)

    if len(file_content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="File exceeds the 10 MB upload limit."
        )

    if not file_content.startswith(b"%PDF-"):
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is not a valid PDF."
        )

    # 2. Extract text from the PDF
    try:
        extracted_text = extract_pdf_text(file_content)
    except (PdfReadError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="Unable to read this PDF. It may be damaged or encrypted."
        )

    if not extracted_text.strip():
        raise HTTPException(
            status_code=422,
            detail="No extractable text found. Scanned PDFs require OCR."
        )

    # 3. Extract invoice fields using Amazon Bedrock
    try:
        invoice_data = extract_invoice_data(extracted_text)

        if not isinstance(invoice_data, dict):
            raise ValueError("Bedrock returned an invalid data structure.")

    except (RuntimeError, ValueError):
        # AWS errors can contain account IDs and ARNs: log, don't return them.
        logger.exception("Invoice AI extraction failed")
        raise HTTPException(
            status_code=502,
            detail="Invoice AI extraction failed."
        )

    # 4. Separate confidence metadata from invoice values
    confidence_scores = invoice_data.pop("confidence", None)

    if not isinstance(confidence_scores, dict):
        raise HTTPException(
            status_code=502,
            detail="Invoice AI extraction did not return confidence scores."
        )

    invoice_data, rejected_values = sanitize_invoice_data(invoice_data)

    low_confidence_fields = find_low_confidence_fields(
        invoice_data, confidence_scores
    )

    # 5. Extract and validate line items
    line_items_data = invoice_data.pop("line_items", [])
    validation = validate_invoice_data(invoice_data)
    line_validation = validate_line_items(
        line_items_data,
        invoice_data.get("currency"),
    )
    validation["errors"].extend(line_validation["errors"])
    validation["valid"] = (
        validation["valid"] and line_validation["valid"]
    )
    if validation["valid"]:
        validation["errors"] = reconcile_line_items(
            line_items_data, invoice_data
        )
        validation["valid"] = not validation["errors"]

    if rejected_values:
        validation["errors"].extend(
            f"{field} could not be read: {value[:100]!r}."
            for field, value in rejected_values.items()
        )
        validation["valid"] = False

    # 5. Check for duplicate invoice
    duplicate_invoice = None
    duplicate_of_invoice_id = None

    invoice_number = invoice_data.get("invoice_number")
    supplier_name = invoice_data.get("supplier_name")

    if (
        isinstance(invoice_number, str)
        and invoice_number.strip()
        and isinstance(supplier_name, str)
        and supplier_name.strip()
    ):
        duplicate_invoice = (
            db.query(Invoice)
            .filter(
                func.lower(func.trim(Invoice.invoice_number))
                == invoice_number.strip().lower(),
                func.lower(func.trim(Invoice.supplier_name))
                == supplier_name.strip().lower()
            )
            .order_by(Invoice.id.asc())
            .first()
        )

    if duplicate_invoice:
        duplicate_of_invoice_id = duplicate_invoice.id
        status = "needs_review"
    else:
        status = (
            "pending_review"
            if validation["valid"] and not low_confidence_fields
            else "needs_review"
        )

    # 6. Convert extracted values
    saved_filename = f"{uuid4().hex}.pdf"
    try:
        invoice_date = (
            date.fromisoformat(invoice_data["invoice_date"])
            if invoice_data.get("invoice_date")
            else None
        )

        due_date = (
            date.fromisoformat(invoice_data["due_date"])
            if invoice_data.get("due_date")
            else None
        )

        def to_decimal(value):
            return Decimal(str(value)) if value is not None else None

        invoice = Invoice(
            invoice_number=invoice_number,
            duplicate_of_invoice_id=duplicate_of_invoice_id,
            supplier_name=supplier_name,
            invoice_date=invoice_date,
            due_date=due_date,
            subtotal=to_decimal(invoice_data.get("subtotal")),
            tax_amount=to_decimal(invoice_data.get("tax_amount")),
            tax_rate=to_decimal(invoice_data.get("tax_rate")),
            total_amount=to_decimal(invoice_data.get("total_amount")),
            currency=invoice_data.get("currency"),
            confidence_scores=confidence_scores,
            status=status,
            source_filename=file.filename,
            stored_filename=saved_filename,
            line_items=[
                InvoiceLineItem(
                    description=item["description"],
                    quantity=Decimal(str(item["quantity"])),
                    unit_price=Decimal(str(item["unit_price"])),
                    tax_rate=(
                        Decimal(str(item["tax_rate"]))
                        if item.get("tax_rate") is not None else None
                    ),
                    tax_amount=Decimal(str(item["tax_amount"])),
                    line_total=Decimal(str(item["line_total"])),
                )
                for item in line_items_data
            ],
        )

    except (ValueError, TypeError, ArithmeticError) as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Unable to prepare extracted invoice data: {exc}"
        )

    # 7. Save the PDF and database record
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    saved_path = UPLOAD_DIR / saved_filename

    saved_path.write_bytes(file_content)

    try:
        db.add(invoice)

        if rejected_values:
            # Keep the original values so a reviewer can see what was blanked.
            db.flush()
            db.add(AuditLog(
                invoice_id=invoice.id,
                action="extraction",
                new_status=invoice.status,
                changes={
                    field: {"old": value, "new": None}
                    for field, value in rejected_values.items()
                },
            ))

        db.commit()
        db.refresh(invoice)

    except Exception:
        db.rollback()
        saved_path.unlink(missing_ok=True)

        raise HTTPException(
            status_code=500,
            detail="Unable to save invoice to the database."
        )

    # 8. Return processing result
    return {
        "message": "Invoice processed successfully.",
        "invoice_id": invoice.id,
        "saved_filename": saved_filename,
        "status": invoice.status,
        "duplicate": duplicate_invoice is not None,
        "duplicate_of_invoice_id": invoice.duplicate_of_invoice_id,
        "validation": validation,
        "invoice": {
            "invoice_number": invoice.invoice_number,
            "supplier_name": invoice.supplier_name,
            "invoice_date": (
                invoice.invoice_date.isoformat()
                if invoice.invoice_date else None
            ),
            "due_date": (
                invoice.due_date.isoformat()
                if invoice.due_date else None
            ),
            "subtotal": (
                format_amount(invoice.subtotal, invoice.currency)
                if invoice.subtotal is not None else None
            ),
            "tax_amount": (
                format_amount(invoice.tax_amount, invoice.currency)
                if invoice.tax_amount is not None else None
            ),
            "tax_rate": (
                str(invoice.tax_rate)
                if invoice.tax_rate is not None else None
            ),
            "total_amount": (
                format_amount(invoice.total_amount, invoice.currency)
                if invoice.total_amount is not None else None
            ),
            "currency": invoice.currency,
            "line_items": [line_item_to_dict(item) for item in invoice.line_items],
            "confidence_scores": invoice.confidence_scores,
            "low_confidence_fields": low_confidence_fields,
        }
    }


def format_amount(value: Decimal, currency: str | None) -> str:
    """Show two decimals, or three where the currency or the value needs it."""
    places = CURRENCY_DECIMAL_PLACES.get((currency or "").upper(), 2)
    rounded = value.quantize(Decimal(1).scaleb(-max(places, 2)))
    return str(rounded if rounded == value else value)


def find_unresolved_fields(db: Session, invoice: Invoice) -> set[str]:
    """Fields blanked at upload that no correction has addressed yet."""
    logs = db.query(AuditLog).filter(AuditLog.invoice_id == invoice.id).all()

    if any(log.action == "correct" for log in logs):
        return set()

    return {
        field
        for log in logs
        if log.action == "extraction"
        for field in log.changes
    }


class ReviewRequest(BaseModel):
    action: Literal["approve", "reject"]
    # Approves an invoice whose only validation problem is that its line
    # items do not add up to its totals (for example, shipping charges).
    override_reason: str | None = Field(default=None, max_length=500)


def check_stored_invoice(invoice: Invoice) -> tuple[list[str], list[str]]:
    """Return (blocking errors, reconciliation errors) for a saved invoice."""
    header = {
        "invoice_number": invoice.invoice_number,
        "supplier_name": invoice.supplier_name,
        "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "subtotal": invoice.subtotal,
        "tax_amount": invoice.tax_amount,
        "tax_rate": invoice.tax_rate,
        "total_amount": invoice.total_amount,
        "currency": invoice.currency,
    }
    items = [line_item_to_dict(item) for item in invoice.line_items]
    errors = (
        validate_invoice_data(header)["errors"]
        + validate_line_items(items, invoice.currency)["errors"]
    )

    if errors:
        return errors, []

    return [], reconcile_line_items(items, header)


def line_item_to_dict(item: InvoiceLineItem):
    return {
        "id": item.id,
        "description": item.description,
        "quantity": str(item.quantity),
        "unit_price": str(item.unit_price),
        "tax_rate": str(item.tax_rate) if item.tax_rate is not None else None,
        "tax_amount": str(item.tax_amount),
        "line_total": str(item.line_total),
    }


def invoice_to_dict(invoice: Invoice):
    return {
        "id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "supplier_name": invoice.supplier_name,
        "invoice_date": (
            invoice.invoice_date.isoformat()
            if invoice.invoice_date else None
        ),
        "due_date": (
            invoice.due_date.isoformat()
            if invoice.due_date else None
        ),
        "subtotal": (
            format_amount(invoice.subtotal, invoice.currency)
            if invoice.subtotal is not None else None
        ),
        "tax_amount": (
            format_amount(invoice.tax_amount, invoice.currency)
            if invoice.tax_amount is not None else None
        ),
        "tax_rate": (
            str(invoice.tax_rate)
            if invoice.tax_rate is not None else None
        ),
        "total_amount": (
            format_amount(invoice.total_amount, invoice.currency)
            if invoice.total_amount is not None else None
        ),
        "currency": invoice.currency,
        "line_items": [line_item_to_dict(item) for item in invoice.line_items],
        "confidence_scores": invoice.confidence_scores,
        "low_confidence_fields": find_low_confidence_fields(
            {f: getattr(invoice, f) for f in CONFIDENCE_FIELDS},
            invoice.confidence_scores,
        ),
        "status": invoice.status,
        "duplicate_of_invoice_id": invoice.duplicate_of_invoice_id,
        "source_filename": invoice.source_filename,
        "uploaded_at": (
            invoice.uploaded_at.isoformat()
            if invoice.uploaded_at else None
        )
    }


@router.get("/")
def list_invoices(
    db: Session = Depends(get_db),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    total = db.query(func.count(Invoice.id)).scalar() or 0
    invoices = (
        db.query(Invoice)
        .order_by(Invoice.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )

    return {
        "count": total,
        "offset": offset,
        "limit": limit,
        "invoices": [invoice_to_dict(invoice) for invoice in invoices]
    }


@router.get("/{invoice_id}")
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db)
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id
    ).first()

    if invoice is None:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found."
        )

    return invoice_to_dict(invoice)


@router.get("/{invoice_id}/file")
def get_invoice_file(
    invoice_id: int,
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(Invoice.id == invoice_id).first()
    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")

    if not invoice.stored_filename:
        raise HTTPException(status_code=404, detail="Invoice file is unavailable.")

    file_path = UPLOAD_DIR / invoice.stored_filename
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Invoice file is unavailable.")

    return FileResponse(
        file_path,
        media_type="application/pdf",
        filename=invoice.source_filename,
    )


@router.patch("/{invoice_id}")
def correct_invoice(
    invoice_id: int,
    correction: InvoiceCorrection,
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id
    ).first()

    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")

    if invoice.status != "needs_review":
        raise HTTPException(
            status_code=409,
            detail="Only invoices that need review can be corrected.",
        )

    updates = correction.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(status_code=400, detail="No corrections were supplied.")

    missing = find_unresolved_fields(db, invoice) - updates.keys()

    if missing:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Supply a value (or null) for every unreadable field.",
                "fields": sorted(missing),
            },
        )

    previous_status = invoice.status
    changes = {}

    if "line_items" in updates:
        new_items = updates.pop("line_items")

        if new_items is None:
            raise HTTPException(
                status_code=422,
                detail="line_items must be a list. Omit it to keep current items.",
            )

        old_items = [line_item_to_dict(item) for item in invoice.line_items]
        invoice.line_items = [InvoiceLineItem(**item) for item in new_items]
        changes["line_items"] = {
            "old": old_items,
            "new": [line_item_to_dict(item) for item in invoice.line_items],
        }

    for field, value in updates.items():
        old_value = getattr(invoice, field)

        changes[field] = {
            "old": str(old_value) if old_value is not None else None,
            "new": str(value) if value is not None else None,
        }

        setattr(invoice, field, value)

    errors, mismatches = check_stored_invoice(invoice)

    if errors:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Corrections are still invalid.",
                "errors": errors,
            },
        )

    possible_duplicate = (
        db.query(Invoice)
        .filter(
            Invoice.id != invoice.id,
            func.lower(func.trim(Invoice.invoice_number))
            == invoice.invoice_number.strip().lower(),
            func.lower(func.trim(Invoice.supplier_name))
            == invoice.supplier_name.strip().lower(),
        )
        .order_by(Invoice.id.asc())
        .first()
    )

    invoice.duplicate_of_invoice_id = (
        possible_duplicate.id if possible_duplicate else None
    )
    invoice.status = (
        "needs_review" if possible_duplicate or mismatches else "pending_review"
    )

    db.add(AuditLog(
        invoice_id=invoice.id,
        action="correct",
        previous_status=previous_status,
        new_status=invoice.status,
        changes=changes,
    ))

    db.commit()
    db.refresh(invoice)

    return {
        "message": "Invoice corrected and returned to review.",
        "warnings": mismatches,
        "duplicate": possible_duplicate is not None,
        "invoice": invoice_to_dict(invoice),
    }

@router.post("/{invoice_id}/review")
def review_invoice(
    invoice_id: int,
    review: ReviewRequest,
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id
    ).first()

    if invoice is None:
        raise HTTPException(status_code=404, detail="Invoice not found.")

    if invoice.status not in ["pending_review", "needs_review"]:
        raise HTTPException(
            status_code=409,
            detail="This invoice has already been reviewed.",
        )

    previous_status = invoice.status

    changes = {"review_action": review.action}

    if review.action == "approve":
        if invoice.status == "needs_review":
            reason = (review.override_reason or "").strip()
            errors, mismatches = check_stored_invoice(invoice)

            if (
                not reason
                or errors
                or not mismatches
                or invoice.duplicate_of_invoice_id is not None
                or find_unresolved_fields(db, invoice)
            ):
                raise HTTPException(
                    status_code=409,
                    detail="This invoice needs correction before approval.",
                )
            changes["override_reason"] = reason
            changes["overridden_errors"] = mismatches
        invoice.status = "approved"

    elif review.action == "reject":
        invoice.status = "rejected"

    db.add(AuditLog(
        invoice_id=invoice.id,
        action=review.action,
        previous_status=previous_status,
        new_status=invoice.status,
        changes=changes,
    ))

    db.commit()
    db.refresh(invoice)

    return {
        "message": (
            "Invoice approved successfully."
            if review.action == "approve"
            else "Invoice rejected successfully."
        ),
        "invoice": invoice_to_dict(invoice),
    }
@router.get("/{invoice_id}/audit")
def get_invoice_audit_history(
    invoice_id: int,
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id
    ).first()

    if invoice is None:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found.",
        )

    logs = (
        db.query(AuditLog)
        .filter(AuditLog.invoice_id == invoice_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .all()
    )

    return {
        "invoice_id": invoice_id,
        "count": len(logs),
        "audit_history": [
            {
                "id": log.id,
                "action": log.action,
                "previous_status": log.previous_status,
                "new_status": log.new_status,
                "changes": log.changes,
                "created_at": log.created_at.isoformat()
                if log.created_at else None,
            }
            for log in logs
        ],
    }
