from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "CHTNERAM API"
    api_prefix: str = "/api/v1"
    database_url: str = "sqlite:///./data/chtneram.db"
    secret_key: str = "development-only-secret-change-me"
    admin_password: str = "change-me-before-production"
    plugin_api_key: str = ""
    access_token_expire_minutes: int = 60 * 24 * 7
    cors_origins: list[str] | str = ["http://localhost:5173"]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip().startswith("["):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
