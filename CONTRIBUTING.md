# Contributing Guide

Thank you for your interest in contributing to AI Invoice Processor!

## Development Setup

1. Fork the repository.
2. Clone your fork:

   git clone https://github.com/umararshad0/ai-invoice-processor.git

    cd ai-invoice-processor

3. Create and activate a Python virtual environment:

    python3 -m venv venv
    source venv/bin/activate

4. Install dependencies:

    pip install -r requirements.txt

Use `.env.example` to configure your environment. Never commit real credentials or secrets.

## Running Tests

Run the automated test suite:

    pytest

## Making Changes

1. Create a separate feature branch.
2. Keep changes focused and easy to review.
3. Add or update tests when changing application behavior.
4. Run the test suite before submitting changes.
5. Check Git diff for accidental changes or secrets.

## Pull Request Guidelines

- Use a clear and descriptive pull request title.
- Explain what changed and why.
- Include relevant test results.
- Keep pull requests focused on one improvement.
- Never include credentials, `.env` files, or generated files.

## Code Quality

- Follow existing Python code conventions.
- Preserve existing API behavior unless a change is intentional.
- Validate input and handle errors appropriately.
- Avoid exposing sensitive information in logs or API responses.

Thank you for helping improve AI Invoice Processor!
