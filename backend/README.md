# AeroNishaan Backend

A FastAPI backend supporting local development and AWS deployment.

## Implemented Capabilities

- Report and incident management.
- Private evidence storage.
- Image validation and privacy processing.
- SHA-256 and perceptual duplicate checks.
- Amazon S3 and DynamoDB adapters.
- Amazon Cognito authentication integration.
- Amazon Rekognition privacy checks.
- Amazon Bedrock vision integration.
- Optional Gemini fallback through AWS Secrets Manager.
- Environmental weather and air-quality integration.
- Evidence PDF generation.
- Owner-scoped report access and deletion.

## Local Development

From the repository root:

```bash
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload
```

API documentation:

http://127.0.0.1:8000/docs

The local implementation supports SQLite and filesystem storage.

## Testing

From the repository root:

```bash
python -m pytest tests/ -q
```

Integrated release result: 97 tests passed.

## Cloud Deployment

The AWS SAM template is located at infra/template.yaml.

The cloud backend runs on AWS Lambda with API Gateway,
DynamoDB, S3 and Cognito.

Provider credentials must be configured securely and must not
be committed to source control.

See the root README for deployment guidance, architecture,
responsible AI considerations and known limitations.
