import json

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
            or not 0 <= score <= 100
        ):
            raise ValueError(
                f"Bedrock returned an invalid confidence score for {field}."
            )

        validated[field] = score

    return validated


def extract_invoice_data(invoice_text: str) -> dict:
    """
    Extract structured invoice data and field-level confidence scores
    using Amazon Bedrock.
    """

    prompt = f"""
You are an invoice data extraction assistant.

Extract these fields from the invoice:
- invoice_number
- supplier_name
- invoice_date
- due_date
- subtotal
- tax_amount
- tax_rate
- total_amount
- currency

Rules:
1. Return only valid JSON. No Markdown or explanations.
2. Use null when a field is missing or unclear.
3. Dates must use YYYY-MM-DD format.
4. Monetary amounts must be numbers, not strings.
5. Do not calculate or guess missing values.
6. Extract only information supported by the invoice text.
7. For every field, provide a confidence score from 0 to 100.
8. Confidence scores must reflect how clearly the value is supported
   by the visible invoice text.
9. Use 0 confidence when a field is missing or unclear.
10. These scores are estimates, not verified probabilities.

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
                "maxTokens": 1500,
                "temperature": 0
            }
        )

        response_text = response["output"]["message"]["content"][0]["text"]
        extracted_data = json.loads(response_text)

        if not isinstance(extracted_data, dict):
            raise ValueError("Bedrock returned an invalid JSON structure.")

        confidence = validate_confidence_scores(
            extracted_data.pop("confidence", None)
        )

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
