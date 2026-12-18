# backend/app/core/config.py
# Central settings loaded from environment variables.
# Other modules (Mukunda's backend, AWS integration) import from here.

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # ── App ────────────────────────────────────────────────────────────────
    APP_NAME: str = "AeroNishaan"
    DEBUG: bool = False

    # ── Open-Meteo (no key needed) ─────────────────────────────────────────
    OPEN_METEO_BASE_URL: str = "https://api.open-meteo.com/v1/forecast"
    OPEN_METEO_AQI_URL: str = "https://air-quality-api.open-meteo.com/v1/air-quality"

    # ── Evidence PDF ───────────────────────────────────────────────────────
    # Where generated PDFs land before upload to S3 / served by exports endpoint
    PDF_OUTPUT_DIR: str = "/tmp/aeronishaan_pdfs"
    # Approximate grid size (km) for incident clustering
    CLUSTER_RADIUS_KM: float = 5.0
    # Time window (hours) to group incidents into one cluster
    CLUSTER_TIME_WINDOW_HOURS: int = 6

    # ── AWS (populated by Pavan's infra / Preethi's AWS module) ───────────
    AWS_REGION: str = "ap-south-1"
    S3_BUCKET: str = "aeronishaan-evidence"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
