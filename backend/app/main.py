# backend/app/main.py
# FastAPI application entry point.
#
# ┌────────────────────────────────────────────────────────────────────────┐
# │  INTEGRATION GUIDE FOR MUKUNDA (feature/backend)                       │
# │                                                                         │
# │  1. Keep this file as the single app factory.                           │
# │  2. Add your routers below in the "Mount Mukunda's routers" section.   │
# │  3. Do NOT modify backend/app/environment/ or backend/app/evidence/.   │
# │                                                                         │
# │  To use Nishvesh's environment data inside your incident pipeline:      │
# │                                                                         │
# │    from app.environment import fetch_environment                        │
# │    env = await fetch_environment(lat, lon, label)                       │
# │    # env.corroboration_score, env.weather, env.aqi are ready to use    │
# │                                                                         │
# │  To trigger PDF generation from your code:                              │
# │                                                                         │
# │    from app.evidence import generate_evidence_pdf                       │
# │    pdf_bytes, meta = generate_evidence_pdf(request, env)               │
# │                                                                         │
# │  INTEGRATION GUIDE FOR PREETHI (feature/aws-integration)               │
# │  After PDF generation, upload bytes to S3 and set meta.pdf_url:        │
# │                                                                         │
# │    meta.pdf_url = await s3_client.upload_evidence_pdf(                 │
# │        export_id=meta.export_id, data=pdf_bytes                        │
# │    )                                                                    │
# │                                                                         │
# │  INTEGRATION GUIDE FOR PAVAN (feature/frontend-map)                    │
# │  Replace the map placeholder in pdf_builder.py:                        │
# │    _build_map_placeholder() → call your map tile renderer              │
# │    Return a ReportLab Image object instead.                             │
# └────────────────────────────────────────────────────────────────────────┘

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .core.config import get_settings
from .environment.router import router as env_router
from .evidence.router import router as evidence_router

settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    description=(
        "AeroNishaan backend API – environmental intelligence, evidence generation, "
        "and air-quality incident reporting."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Nishvesh's routers ────────────────────────────────────────────────────────
app.include_router(env_router)
app.include_router(evidence_router)

# ── Mount Mukunda's routers here (feature/backend) ────────────────────────────
# Example:
# from app.incidents.router import router as incidents_router
# app.include_router(incidents_router)

# ── Mount Preethi's AWS router here (feature/aws-integration) ─────────────────
# Example:
# from app.aws.router import router as aws_router
# app.include_router(aws_router)


@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "app": settings.APP_NAME}
