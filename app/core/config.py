from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # App
    APP_NAME: str = "SACCO API"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    API_V1_PREFIX: str = "/api/v1"

    # Security
    JWT_SECRET: str = Field(..., min_length=32)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # Database
    DATABASE_URL: str

    # CORS — must be a JSON list in .env, e.g. ["https://app.example.com"]
    CORS_ORIGINS: List[str] = []

    # Public HTTPS origin of this API (no trailing slash). Used for Daraja callbacks.
    PUBLIC_BASE_URL: str = ""

    # Rate limiting
    LOGIN_RATE_LIMIT: str = "5/minute"

    # MPESA
    MPESA_CONSUMER_KEY: str = ""
    MPESA_CONSUMER_SECRET: str = ""
    MPESA_PASSKEY: str = ""
    MPESA_SHORTCODE: str = ""
    MPESA_ENV: str = "sandbox"
    MPESA_CALLBACK_SECRET: str = ""

    # SMS
    AT_API_KEY: str = ""
    AT_USERNAME: str = "sandbox"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
