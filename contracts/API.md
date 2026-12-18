# AeroNishaan API Contract v1

Base URL: /api/v1
Data format: JSON
Backend: FastAPI
Authentication: Amazon Cognito JWT

## Endpoints

GET  /health
GET  /environment
POST /uploads
POST /reports
GET  /reports/{id}
GET  /incidents
GET  /incidents/{id}
POST /incidents/{id}/pdf
GET  /exports/{id}
DELETE /reports/{id}

## Report Categories

- fog
- smog
- smoke
- dust
- unclear
- irrelevant

## Report Status

- uploaded
- queued
- processing
- accepted
- rejected
- retake
- review
- failed

## Shared Rules

- Public locations must be approximate.
- Never expose original private images.
- Blur faces and vehicle number plates.
- Clearly label simulated data.
- Include data sources and timestamps.
- Missing readings must not be fabricated.
- AI confidence is not scientific verification.
- All timestamps use ISO 8601 UTC.

