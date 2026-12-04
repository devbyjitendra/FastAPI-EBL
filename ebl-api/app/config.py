from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    DATABASE_URL: str = Field(
        default="postgresql://postgres:postgres@localhost:5432/postgres",
        description="Supabase Postgres connection string (pooler compatible).",
    )
    API_KEY: str = Field(
        default="dev-api-key",
        description="Shared secret required in x-api-key header for /api/v1 routes.",
    )
    APP_ENV: Literal["dev", "staging", "prod"] = Field(
        default="dev",
        description="Runtime environment.",
    )
    STORE_MODE: Literal["sheets", "woocommerce"] = Field(
        default="sheets",
        description="Active store backend adapter.",
    )
    PAYMENT_MODE: Literal["demo", "stripe_test"] = Field(
        default="demo",
        description="Active payment backend adapter.",
    )
    GSHEET_ID: str = Field(
        default="",
        description="Google Spreadsheet ID for the sheets mock backend.",
    )
    GOOGLE_SERVICE_ACCOUNT_JSON: str = Field(
        default="",
        description="Path to Google service account JSON credentials.",
    )
    SHEETS_CACHE_TTL: int = Field(
        default=60,
        ge=0,
        description="In-memory TTL cache duration in seconds for Google Sheets reads.",
    )
    PUBLIC_URL: str = Field(
        default="http://localhost:8000",
        description="Public base URL used for checkout and short links.",
    )
    STRIPE_SECRET_KEY: str = Field(default="", description="Stripe test secret key.")
    STRIPE_WEBHOOK_SECRET: str = Field(default="", description="Stripe webhook signing secret.")
    WA_BUSINESS_NUMBER: str = Field(
        default="971500000000",
        description="WhatsApp business phone number (digits with country code).",
    )
    CORS_ORIGINS: str = Field(
        default="*",
        description="Comma-separated list of allowed CORS origins.",
    )
    LOG_LEVEL: str = Field(default="INFO", description="Root logging level.")
    APP_VERSION: str = Field(default="1.0.0", description="API semantic version.")

    @property
    def cors_origins_list(self) -> list[str]:
        raw = self.CORS_ORIGINS.strip()
        if not raw or raw == "*":
            return ["*"]
        return [origin.strip() for origin in raw.split(",") if origin.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
