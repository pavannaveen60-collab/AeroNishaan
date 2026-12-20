from dataclasses import dataclass
from os import getenv

from dotenv import load_dotenv


load_dotenv()


@dataclass(frozen=True)
class Settings:
    app_name: str = getenv("APP_NAME", "AeroNishaan")
    environment: str = getenv("ENVIRONMENT", "local")
    log_level: str = getenv("LOG_LEVEL", "INFO").upper()
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if origin.strip()
    )
    database_url: str = getenv(
        "DATABASE_URL",
        "sqlite:///./.local/aeronishaan.db",
    )
    storage_root: str = getenv("STORAGE_ROOT", "./.local/storage")
    auth_enabled: bool = getenv("AUTH_ENABLED", "false").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def get_settings() -> Settings:
    return Settings()
