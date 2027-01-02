# AI Invoice Processor

An AI-powered invoice processing API built with FastAPI, Amazon Bedrock, PostgreSQL, and Docker Compose. The application extracts structured information from PDF invoices, validates extracted data, detects potential duplicates, and provides a human review workflow.

## Problem Statement

Manual invoice processing involves repetitive data entry and validation. It can lead to missing information, inconsistent records, duplicate submissions, and delays in approval workflows.

Automating invoice extraction alone is not sufficient. Extracted information must also be validated, stored reliably, and made available for human review before approval.

## Solution

AI Invoice Processor implements an API-driven invoice processing workflow that combines document extraction, AI-powered data processing, database persistence, and human oversight.

The application:

- Accepts PDF invoices through a FastAPI endpoint.
- Validates uploaded files before processing.
- Extracts PDF text using `pypdf`.
- Uses Amazon Bedrock Converse to generate structured invoice data.
- Validates extracted information before persistence.
- Detects potential duplicate invoices.
- Stores invoice records in PostgreSQL using SQLAlchemy.
- Flags records requiring human review.
- Supports invoice correction, approval, and rejection through API endpoints.
- Provides authenticated access to invoice records and uploaded PDF files.

## Architecture

![AI Invoice Processor Architecture](docs/screenshots/ai-invoice-processor-architecture.png)

### Processing Workflow

1. **PDF Upload:** A client submits an invoice through the FastAPI upload endpoint.
2. **File Validation:** The API checks file type, PDF content, and maximum upload size.
3. **Text Extraction:** `pypdf` extracts text from the uploaded document.
4. **AI Processing:** Amazon Bedrock Converse processes the extracted text and returns structured invoice information.
5. **Data Validation:** The application validates the extracted fields.
6. **Duplicate Detection:** Potential duplicate invoices are identified and flagged for review.
7. **Database Persistence:** SQLAlchemy stores invoice records in PostgreSQL.
8. **Record Retrieval:** Authorized users retrieve invoice information and associated PDF files.
9. **Human Review:** Authorized users can correct, approve, or reject invoice records.

## Screenshots

| API Documentation | Invoice List |
|:---:|:---:|
| ![API Documentation](docs/screenshots/api-documentation.png) | ![Invoice List](docs/screenshots/invoice-list.png) |
| Approved Invoice Details | Duplicate Detection |
| ![Approved Invoice Details](docs/screenshots/invoice-list-details.png) | ![Duplicate Detection](docs/screenshots/duplicate-detection.png) |
| Human Review Workflow | GitHub Actions CI |
| ![Human Review Workflow](docs/screenshots/human-review-workflow.png) | ![GitHub Actions CI](docs/screenshots/github-actions-passing.png) |

## Features

### Document Processing

- PDF invoice upload through REST API.
- File type and PDF content validation.
- Maximum upload size of 10 MB.
- PDF text extraction using `pypdf`.
- AI-powered structured data extraction through Amazon Bedrock Converse.

### Data Validation and Duplicate Detection

- Validation of AI-extracted invoice information.
- Detection of potential duplicate invoices.
- Review flags for records requiring additional verification.
- Correction workflow for invoices requiring review.

### Database and Record Management

- PostgreSQL persistence.
- SQLAlchemy ORM integration.
- Alembic database migrations.
- Individual invoice retrieval.
- Paginated invoice listing using `offset` and `limit`.
- Authenticated retrieval of stored invoice PDFs.

### Human Review

- Invoice approval and rejection.
- Review protection that prevents approval when an invoice requires review.
- Correction of flagged invoice records. Sending `line_items` in a PATCH request replaces all of the invoice's line items.
- Valid corrections return invoices to `pending_review`.
- Line item sums are checked against invoice totals. A mismatch is flagged and can be approved by sending `override_reason` with the review request.

### Security and Access Control

- API key authentication through the `X-API-Key` header.
- Authentication fails closed when no API key is configured.
- Protected invoice data and review endpoints.
- Public health endpoint.
- File upload validation.

### Development and Automation

- Docker Compose application and database services.
- Automated tests using pytest.
- Isolated SQLite test database.
- Mocked external dependencies.
- GitHub Actions continuous integration.
- Terraform formatting and configuration validation.

## Technology Stack

| Component | Technology |
|---|---|
| Backend API | FastAPI |
| Programming Language | Python 3.12 |
| AI Integration | Amazon Bedrock Converse |
| AI Model | Amazon Nova Micro inference profile |
| PDF Processing | pypdf |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Database Migrations | Alembic |
| Testing | pytest |
| Test Database | SQLite |
| Containers | Docker and Docker Compose |
| Infrastructure as Code | Terraform |
| CI/CD | GitHub Actions |

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Application health check |
| POST | `/invoices/upload` | Upload and process a PDF invoice |
| GET | `/invoices/` | Retrieve paginated invoice records |
| GET | `/invoices/{invoice_id}` | Retrieve an individual invoice |
| GET | `/invoices/{invoice_id}/file` | Retrieve the stored PDF |
| PATCH | `/invoices/{invoice_id}` | Correct an invoice requiring review |
| POST | `/invoices/{invoice_id}/review` | Approve or reject an invoice |

All `/invoices` endpoints require an `X-API-Key` header. The `/health` endpoint remains publicly accessible.

The invoice listing endpoint supports:

- `offset` for pagination position.
- `limit` for the number of records returned.
- Maximum page size of 100 records.

Valid corrections return the invoice to `pending_review` for another review decision.

### Interactive API Documentation

Once the application is running:

- Swagger UI: `http://localhost:8001/docs`
- ReDoc: `http://localhost:8001/redoc`

## Project Structure

The repository is organized around application logic, database management, testing, infrastructure configuration, and documentation.

```text
ai-invoice-processor/
├── app/
│   ├── main.py
│   └── ...
├── docs/
│   └── screenshots/
├── terraform/
├── tests/
├── alembic/
├── .github/
│   └── workflows/
├── requirements.txt
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

*Note: The structure above is a logical overview. Retain the exact directory and file names from the repository when updating this section.*

## Local Development

### Requirements

- Python 3.12
- PostgreSQL
- Docker Desktop and Docker Compose
- AWS account with access to Amazon Bedrock
- AWS credentials configured locally for Bedrock access

### 1. Clone the Repository

```bash
git clone https://github.com/umararshad0/ai-invoice-processor.git
cd ai-invoice-processor
```

### 2. Create a Virtual Environment

```bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure Environment Variables

Create a local environment file:

```bash
cp .env.example .env
```

Configure the required application settings, including:

- API key
- Database connection
- AWS region
- Bedrock model or inference profile configuration

Generate a random API key:

```bash
openssl rand -hex 32
```

Keep real credentials and secrets outside version control.

Invoice PDFs may contain sensitive financial and personal information. Use synthetic documents for demonstrations and establish appropriate retention, access, and deletion policies before processing real invoices.

### 5. Run Database Migrations

```bash
alembic upgrade head
```

### 6. Start the Application

```bash
uvicorn app.main:app --reload
```

The API starts at the address printed by Uvicorn.

The Docker Compose configuration uses port `8001` on the host.

## Docker Compose Deployment

Docker Compose runs the FastAPI application and PostgreSQL database as separate services.

### Start the Services

```bash
docker compose up --build -d
docker compose exec web alembic upgrade head
```

### Check Service Status

```bash
docker compose ps
```

### View Application Logs

```bash
docker compose logs -f web
```

### View Database Logs

```bash
docker compose logs -f db
```

### Verify the API

```bash
curl http://localhost:8001/health
```

### Open API Documentation

```text
http://localhost:8001/docs
```

### Stop the Services

```bash
docker compose down
```

To remove the Compose volumes as well:

```bash
docker compose down -v
```

**Warning:** Removing volumes deletes persisted database data. Do not use this command when you need to preserve the database.

## Database Migrations

Alembic manages database schema changes and migration history.

Apply migrations:

```bash
alembic upgrade head
```

Check whether the SQLAlchemy models and migration history are synchronized:

```bash
alembic check
```

## Testing

The automated test suite uses pytest, an isolated SQLite test database, and mocked external dependencies.

Run the tests:

```bash
pytest -v
```

The test environment avoids requiring a live Amazon Bedrock invocation for ordinary application tests.

The test suite validates application behavior independently of live AWS services.

## Amazon Bedrock Integration

The application uses Amazon Bedrock Converse to process text extracted from PDF invoices and return structured invoice information.

The configured AI model uses an Amazon Nova Micro inference profile.

The integration requires:

- AWS credentials.
- Access to Amazon Bedrock in the configured region.
- Appropriate Bedrock permissions.
- Access to the configured inference profile.

The project has been tested with Amazon Bedrock using configured AWS credentials.

For production deployment, an EC2 IAM instance profile should be used instead of mounting local AWS credentials into the application container.

Required Bedrock permissions and inference profile access must be verified before deployment.

## Infrastructure as Code

The `terraform/` directory contains infrastructure configuration for a planned AWS deployment.

The configuration includes:

| Resource | Configuration |
|---|---|
| Operating System | Amazon Linux 2023 |
| Architecture | ARM64 |
| EC2 Instance Type | `t4g.micro` |
| IAM | EC2 instance profile |
| Networking | Security group |
| Root Storage | Encrypted 8 GB gp3 volume |
| AWS Region | `eu-north-1` |

Terraform formatting and validation are included in the GitHub Actions workflow.

**Deployment status:** The Terraform configuration has been formatted and validated locally and through CI. AWS infrastructure has not been provisioned by this project. No `terraform apply` has been performed.

## Continuous Integration

GitHub Actions automatically validates the project when code is pushed or a pull request targets the `main` branch.

The workflow includes two jobs.

### Python Tests

- Sets up Python 3.12.
- Installs project dependencies.
- Runs the pytest test suite.
- Uses test database and placeholder configuration.
- Does not invoke Amazon Bedrock or require live AWS credentials.

### Terraform Validation

- Sets up Terraform.
- Checks formatting using `terraform fmt -check -recursive`.
- Initializes Terraform without configuring a remote backend.
- Validates the Terraform configuration.

The workflow does not execute `terraform plan` or `terraform apply`, and it does not provision AWS resources.

## Security Considerations

- Uploaded PDF files are validated before processing.
- File uploads are limited to 10 MB.
- Invoice records and actions require API key authentication.
- Authentication fails closed when an API key is not configured.
- Database access is handled through SQLAlchemy.
- Real credentials must remain outside the repository.
- `.env` files containing secrets should not be committed.
- Production AWS access should use IAM roles rather than long-lived local credentials.
- Human review is required for invoices flagged for review.
- Sensitive invoice documents should have appropriate access and retention controls.

## Current Limitations

- Extraction accuracy depends on PDF quality and readability.
- AI-generated fields require validation.
- Potential duplicate invoices require human review.
- The application provides API-based review rather than a separate frontend interface.
- AWS infrastructure deployment has not yet been performed.
- Production IAM permissions and Bedrock inference profile access still require deployment verification.

## Project Status

The application has been tested locally and through Docker Compose.

### Verified Functionality

- PDF upload and validation.
- PDF text extraction.
- Amazon Bedrock invoice extraction.
- Extracted data validation.
- Duplicate detection.
- PostgreSQL persistence and retrieval.
- Human approval and rejection workflow.
- Alembic migration checks.
- Automated pytest suite.
- Docker Compose end-to-end workflow.
- Terraform formatting and validation.
- GitHub Actions CI workflow.

The Docker Compose end-to-end test successfully uploaded an invoice, processed and persisted its information, retrieved the record, and approved it through the review endpoint.

<badge color="success">Local and CI validation completed</badge>

<badge color="warning">AWS infrastructure deployment pending</badge>

## Potential Enhancements

- Dedicated frontend for invoice review.
- Support for scanned PDFs through OCR.
- More advanced duplicate matching.
- Invoice extraction confidence scoring.
- Structured audit trails for review decisions.
- Background processing for large document workloads.
- Automated invoice retention and deletion policies.
- Production AWS deployment.
- Centralized monitoring and alerting.
- Infrastructure provisioning through Terraform.

## Project Outcome

AI Invoice Processor combines document processing, generative AI, backend API development, relational database management, and human review into a structured invoice automation workflow.

The implementation demonstrates how AI-extracted information can be validated, persisted, reviewed, and managed through authenticated API operations, while Docker Compose, automated testing, and Terraform validation support repeatable development and deployment preparation.

## Author

**Umar Arshad** · [GitHub](https://github.com/umararshad0)
