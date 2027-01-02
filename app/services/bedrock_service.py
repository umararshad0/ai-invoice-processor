import json
import math
import re

import boto3

from botocore.exceptions import BotoCoreError, ClientError

from app.config import settings


bedrock = boto3.client(
    service_name="bedrock-runtime",
    region_name=settings.aws_region
)

CONFIDENCE_FIELDS = {
    "invoice_number",
    "supplier_name",
    "invoice_date",
    "due_date",
    "subtotal",
    "tax_amount",
    "tax_rate",
    "total_amount",
    "currency",
}

LINE_ITEM_NUMERIC_FIELDS = {
    "quantity",
    "unit_price",
    "tax_amount",
    "line_total",
}


def validate_confidence_scores(scores: dict) -> dict:
    """Validate field-level confidence scores returned by Bedrock."""
    if not isinstance(scores, dict):
        raise ValueError("Bedrock returned invalid confidence scores.")

    validated = {}

    for field in CONFIDENCE_FIELDS:
        score = scores.get(field)

        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(score)
            or not 0 <= score <= 100
        ):
            raise ValueError(
                f"Bedrock returned an invalid confidence score for {field}."
            )

        validated[field] = score

    return validated


def validate_line_items(line_items: list) -> list:
    """Validate the structure and numeric values of extracted line items."""
    if not isinstance(line_items, list):
        raise ValueError("Bedrock returned invalid invoice line items.")

    validated = []

    for index, item in enumerate(line_items):
        if not isinstance(item, dict):
            raise ValueError(
                f"Invalid line item at position {index}."
            )

        description = item.get("description")

        if (
            not isinstance(description, str)
            or not description.strip()
            or len(description) > 500
        ):
            raise ValueError(
                f"Invalid description in line item {index}."
            )

        line_item = {"description": description.strip()}

        for field in LINE_ITEM_NUMERIC_FIELDS:
            value = item.get(field)

            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                or value < 0
            ):
                raise ValueError(
                    f"Invalid {field} in line item {index}."
                )

            if field == "quantity" and value <= 0:
                raise ValueError(
                    f"Quantity must be greater than zero in line item {index}."
                )

            line_item[field] = value

        tax_rate = item.get("tax_rate")

        if tax_rate is not None:
            if (
                isinstance(tax_rate, bool)
                or not isinstance(tax_rate, (int, float))
                or not math.isfinite(tax_rate)
                or not 0 <= tax_rate <= 100
            ):
                raise ValueError(
                    f"Invalid tax_rate in line item {index}."
                )

        line_item["tax_rate"] = tax_rate
        validated.append(line_item)

    return validated


def strip_code_fence(text: str) -> str:
    """Remove a Markdown code fence that models sometimes add around JSON."""
    match = re.fullmatch(
        r"\s*```(?:json)?\s*(.*?)\s*```\s*", text, re.DOTALL | re.IGNORECASE
    )
    return match.group(1) if match else text


def extract_invoice_data(invoice_text: str) -> dict:
    """
    Extract invoice-level data, line items, and confidence scores
    using Amazon Bedrock.
    """

    prompt = f"""
You are an invoice data extraction assistant.

Extract these invoice-level fields:

- invoice_number
- supplier_name
- invoice_date
- due_date
- subtotal
- tax_amount
- tax_rate
- total_amount
- currency

Also extract every individual invoice line item.

Each line item must contain:

- description: Product or service description.
- quantity: Quantity shown on the invoice.
- unit_price: Price per unit before line-level tax.
- tax_rate: Tax percentage, or null if not shown.
- tax_amount: Tax amount for this line item.
- line_total: Final amount for this line, including tax where applicable.

Rules:

1. Return only valid JSON. No Markdown or explanations.
2. Use null for missing or unclear invoice-level fields.
3. Dates must use YYYY-MM-DD format.
4. Monetary amounts and numeric values must be JSON numbers, not strings.
5. Do not calculate or guess missing values.
6. Extract only information supported by the invoice text.
7. Do not invent line items.
8. Return an empty line_items array if no line items are present.
9. Preserve the invoice's actual descriptions and quantities.
10. Do not confuse subtotal, tax, and total amounts.
11. For each line item, extract its own tax values when available.
12. If a line item's tax rate is not shown, use null.
13. unit_price represents the price per unit before line-level tax.
14. line_total must equal quantity multiplied by unit_price, plus tax_amount.
15. Extract the printed values without changing or inventing amounts.
16. If discounts, adjustments, or other charges make the printed line total differ from this formula, preserve the printed values; financial validation will route the invoice for review.
17. Do not invent missing tax amounts or adjustments.
18. Provide a confidence score from 0 to 100 for every invoice-level field.
19. Confidence scores must reflect how clearly each value is supported by the invoice text.
20. Use 0 confidence when a field is missing or unclear.
21. These scores are estimates, not verified probabilities.

Return exactly this JSON structure:

{{
    "invoice_number": null,
    "supplier_name": null,
    "invoice_date": null,
    "due_date": null,
    "subtotal": null,
    "tax_amount": null,
    "tax_rate": null,
    "total_amount": null,
    "currency": null,
    "line_items": [
        {{
            "description": "Example item",
            "quantity": 1,
            "unit_price": 100,
            "tax_rate": 10,
            "tax_amount": 10,
            "line_total": 110
        }}
    ],
    "confidence": {{
        "invoice_number": 0,
        "supplier_name": 0,
        "invoice_date": 0,
        "due_date": 0,
        "subtotal": 0,
        "tax_amount": 0,
        "tax_rate": 0,
        "total_amount": 0,
        "currency": 0
    }}
}}

Invoice text:

{invoice_text}
"""

    try:
        response = bedrock.converse(
            modelId=settings.bedrock_model_id,
            messages=[
                {
                    "role": "user",
                    "content": [{"text": prompt}]
                }
            ],
            inferenceConfig={
                "maxTokens": 3000,
                "temperature": 0
            }
        )

        response_text = response["output"]["message"]["content"][0]["text"]
        extracted_data = json.loads(strip_code_fence(response_text))

        if not isinstance(extracted_data, dict):
            raise ValueError("Bedrock returned an invalid JSON structure.")

        confidence = validate_confidence_scores(
            extracted_data.pop("confidence", None)
        )

        line_items = validate_line_items(
            extracted_data.get("line_items")
        )

        extracted_data["line_items"] = line_items
        extracted_data["confidence"] = confidence

        return extracted_data

    except json.JSONDecodeError as exc:
        raise ValueError(
            "Bedrock returned a response that was not valid JSON."
        ) from exc

    except (ClientError, BotoCoreError) as exc:
        raise RuntimeError(
            f"Amazon Bedrock request failed: {exc}"
        ) from exc
