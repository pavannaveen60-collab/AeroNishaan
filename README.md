# AeroNishaan

## Live Application

**Website:** [Launch AeroNishaan](https://main.d166foqimf3ucv.amplifyapp.com)

The frontend is hosted on AWS Amplify, connected to
Amazon API Gateway, AWS Lambda, Amazon Cognito,
Amazon DynamoDB and Amazon S3.

Both localhost and the hosted frontend are supported.
For future SAM deployments, preserve the existing stack
parameters, including HostedFrontendOrigin and the
Gemini Secrets Manager configuration.



**See the air. Document the evidence. Empower communities.**

An AI-powered environmental observation and evidence platform built for
AWS Winter Hacks 2026 — Bharat Builds Tour.

<!-- aeronishaan-demo-gallery:start -->
### Video Demonstration

[Watch the Winter Hacks 2026 demo on YouTube](https://youtu.be/gi7VylAorvc)

### Application Screenshots

The following captures are from our working application and live tests.

![Environmental observation map and incident details](docs/demo-gallery/live-map.png)

| Smoke observation — Bengaluru | Fog observation — Tumakuru | AeroAlert — nearby community alerts |
| :---: | :---: | :---: |
| <img src="docs/demo-gallery/smoke-observation.webp" alt="Bengaluru smoke observation" width="250"> | <img src="docs/demo-gallery/fog-observation.webp" alt="Tumakuru fog observation" width="250"> | <img src="docs/demo-gallery/aeroalert.webp" alt="AeroAlert enabled on mobile" width="250"> |

AeroAlert displays voluntarily shared observations within approximately 2 km while the map is open. These are unverified community observations, not emergency warnings.

![Irrelevant image rejection](docs/demo-gallery/rejected-image.png)

### Deployed AWS Architecture

![AWS architecture: Amplify, Cognito, API Gateway, Lambda, S3, DynamoDB, Rekognition and Secrets Manager](docs/demo-gallery/aws-architecture.png)

AeroAlert reuses the existing Lambda, API Gateway and DynamoDB infrastructure.
<!-- aeronishaan-demo-gallery:end -->

## The Problem

Air pollution, winter smog, smoke and dust affect millions of people.
However, citizens often lack the tools to distinguish environmental
conditions, document observations and communicate credible evidence.

AeroNishaan bridges this gap by combining citizen observations,
AI-assisted image classification, environmental data and structured
evidence reports.

## Features

- Interactive environmental incident map using MapLibre.
- Camera and gallery-based observation submission.
- Automatic image resizing and compression.
- AI-assisted environmental classification.
- Detection of smoke, smog, fog, dust and industrial emissions.
- Facial and sensitive-text redaction.
- Exact and perceptual image duplicate checks.
- Approximate geolocation and observation timestamps.
- Live weather, air quality and visibility information.
- Weather forecasts.
- Personal report management and deletion.
- Downloadable evidence PDF reports.
- Secure authentication using Amazon Cognito.
- Installable Progressive Web App (PWA).
- English and Hindi language support.

## System Architecture

```mermaid
flowchart TD
    U[Citizen] --> F[Next.js Progressive Web App]
    F --> C[Amazon Cognito]
    F --> A[Amazon API Gateway]
    A --> L[AWS Lambda - FastAPI]
    L --> R[Amazon Rekognition]
    L --> S[Amazon S3 - Private Evidence]
    L --> D[Amazon DynamoDB]
    L --> B[Amazon Bedrock - Primary AI]
    B -. Provider unavailable .-> G[Gemini - Optional Fallback]
    L --> W[Open-Meteo Environmental Data]
    L --> P[Evidence PDF Generator]
    P --> F
    D --> L
```

## AWS Services

| Service | Purpose |
|---|---|
| AWS Lambda | Backend API and image processing |
| Amazon API Gateway | HTTP API access |
| Amazon S3 | Private evidence image storage |
| Amazon DynamoDB | Reports and incident persistence |
| Amazon Cognito | Authentication and user identity |
| Amazon Rekognition | Face and text detection for privacy protection |
| Amazon Bedrock | Primary AI vision provider |
| AWS Secrets Manager | Secure storage of optional fallback API credentials |
| AWS CloudFormation / SAM | Infrastructure deployment |
| Amazon ECR | Lambda container image deployment |

The backend is deployed in the AWS us-east-1 region.

## AI Resilience

Amazon Bedrock is the intended primary vision provider.

During development, model availability and account quota restrictions
prevented reliable Bedrock inference. AeroNishaan therefore supports
an optional Gemini fallback using gemini-3.5-flash-lite.

The fallback is configurable, uses sanitized images subject to privacy
checks and retrieves credentials securely from AWS Secrets Manager.

If neither provider is available, reports remain saved and eligible
for analysis recovery rather than being silently discarded.

The fallback does not replace the AWS-based application infrastructure.

## Observation Workflow

1. Capture or select an environmental image.
2. Confirm the approximate observation location.
3. Prepare and compress the image.
4. Upload it privately and perform privacy checks.
5. Check image integrity and possible duplicates.
6. Attempt environmental AI classification.
7. Display eligible environmental incidents on the map.
8. Access saved observations through My Reports.
9. Download structured evidence PDFs where available.

## Evidence Reports

Evidence reports may include:

- Sanitized observation photograph.
- Approximate location and observation timestamp.
- Environmental classification.
- Weather and air-quality context.
- Image integrity information and SHA-256 hash.
- Privacy and duplicate-check results.
- Available AI assessment.
- Scientific limitations and disclaimers.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js, React, TypeScript |
| Mapping | MapLibre GL |
| Backend | Python 3.12, FastAPI |
| Image processing | Pillow, OpenCV, ImageHash |
| Cloud infrastructure | AWS SAM, Docker |
| Production database | DynamoDB |
| Local database | SQLite |
| Authentication | Amazon Cognito |
| AI | Amazon Bedrock, optional Gemini fallback |
| Environmental data | Open-Meteo |
| PDF generation | ReportLab |
| Testing | Pytest, TypeScript |

## Run Locally

### Prerequisites

- Python 3.12
- Node.js compatible with the frontend dependencies
- npm
- Docker, AWS CLI and AWS SAM CLI for cloud deployment

### Backend

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m uvicorn backend.app.main:app --reload
```

Local API documentation:

- http://127.0.0.1:8000/docs
- http://127.0.0.1:8000/openapi.json

### Frontend

```bash
cd frontend/dashboard-app
npm ci
npm run dev
```

Open http://localhost:3001.

Configure the applicable frontend environment variables locally:

- NEXT_PUBLIC_API_BASE_URL
- NEXT_PUBLIC_COGNITO_CLIENT_ID
- NEXT_PUBLIC_COGNITO_DOMAIN
- NEXT_PUBLIC_MAP_STYLE_URL

Use the API base and authentication configuration appropriate to
your selected local or deployed environment.

Never place private API keys in NEXT_PUBLIC variables.

## AWS Deployment

The infrastructure template is located at infra/template.yaml.

```bash
sam validate --lint --template-file infra/template.yaml
sam build --template-file infra/template.yaml
```

Deploy using your authorized AWS profile, container repository and
environment-specific SAM parameters.

Review the generated change set before applying any infrastructure changes.

## Validation

| Check | Result |
|---|---|
| Backend regression suite | 97 tests passed |
| TypeScript validation | Passed |
| Frontend production build | Passed |
| npm dependency audit | 0 reported vulnerabilities |
| Generated map worker | Production build successful |

These results were observed on the integrated release branch.
External provider availability and browser/device behavior may vary.

## Repository Structure

```
AeroNishaan/
├── backend/
│   ├── app/
│   └── aws_integration/
├── frontend/
│   └── dashboard-app/
├── infra/
├── tests/
├── contracts/
├── docs/
└── scripts/
```

## Privacy and Responsible AI

Original evidence is stored privately. Sanitized copies undergo
privacy processing before eligible downstream use.

Automatic redaction and AI classification are imperfect and may
require additional review. Environmental readings are model-based
estimates and should not be interpreted as measurements obtained
directly from an uploaded photograph.

AeroNishaan is an environmental observation and evidence-support
platform, not a certified air-quality monitoring instrument.

## Known Limitations

- AI predictions are not scientific verification.
- Images alone cannot establish pollutant concentration or source attribution.
- Bedrock inference depends on account-level model availability and quotas.
- Optional external AI processing depends on provider availability and consent.
- Duplicate checks are not a guarantee of atomic uniqueness under concurrent requests.
- Historical reports may lack complete evidence or processing metadata.
- PWA installation behavior varies by browser and device.

## Team Contributions

The project was developed collaboratively by four team members.

| Branch | Contribution |
|---|---|
| feature/frontend-map | Dashboard and interactive map |
| feature/backend | Backend APIs and report processing |
| feature/aws-integration | AWS infrastructure and cloud adapters |
| feature/environment-evidence | Environmental intelligence and evidence generation |

The original contribution histories are preserved in the integrated release.

## Future Scope

- Municipal environmental reporting integration.
- Verified environmental sensor data integration.
- Scalable asynchronous image processing.
- Community corroboration and observation trends.
- Expanded multilingual accessibility.

## License

MIT License.

---

Built for AWS Winter Hacks 2026.

## AeroAlert — Hyperlocal Community Alerts

AeroAlert connects individual environmental observations
with nearby communities.

- Location-based alerts within an approximate 2 km radius.
- Automatic checks for new shared observations every 20 seconds.
- Opt-in location access and voluntary observation sharing.
- Filters rejected, irrelevant and expired observations.
- Shares the possible environmental category, distance and time
  without exposing the reporter's identity or private photograph.
- Built using AWS Lambda, Amazon API Gateway,
  Amazon DynamoDB and AWS Amplify.

The current implementation delivers alerts while the map
screen is open. Background push notifications are not supported.
Community observations are not certified emergency warnings.

