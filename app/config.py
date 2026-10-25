from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./replypilot.db"
    secret_key: str = "change-me-in-env"
    access_minutes: int = 60
    refresh_days: int = 14

    # AI: "mock" works with no key, "groq" (or "grok" for xAI) calls the real API
    ai_provider: str = "mock"
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"  # check console.groq.com for current model names
    grok_api_key: str = ""
    grok_model: str = "grok-4.7"  # check xAI's current model list; override in .env

    free_monthly_ai_limit: int = 30
    starter_monthly_ai_limit: int = 300
    cors_origins: str = "*"


settings = Settings()
