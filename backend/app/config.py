from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "CREATORPILOT AI"
    database_url: str = "postgresql+asyncpg://creatorpilot:creatorpilot@localhost:5432/creatorpilot"
    secret_key: str = "change-me-before-deploying"
    access_token_minutes: int = 60 * 24 * 7
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    hindsight_base_url: str = "http://localhost:8888"
    hindsight_api_key: str = ""
    frontend_origin: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
