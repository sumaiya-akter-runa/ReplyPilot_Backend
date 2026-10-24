from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./replypilot.db"
    secret_key: str = "change-me-in-env"
    access_minutes: int = 60
    refresh_days: int = 14

    # AI: "mock" works with no key, "gemini" or "grok" call the real API
    ai_provider: str = "mock"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"  # check Google's current model list; override in .env
    grok_api_key: str = ""
    grok_model: str = "grok-4.7"  # check xAI's current model list; override in .env

    free_monthly_ai_limit: int = 30
    starter_monthly_ai_limit: int = 300
    cors_origins: str = "*"


settings = Settings()