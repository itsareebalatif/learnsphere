from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    supabase_url: str
    supabase_anon_key: str
    supabase_service_key: str
    database_url: str
    frontend_origin: str = "https://localhost:5173"
    storage_bucket: str = "course-files"
    resend_api_key: str = ""
    email_from_address: str = ""
    frontend_base_url: str = "https://localhost:5173"
    invite_ttl_days: int = 7
    redis_url: str = ""  # Upstash: rediss://default:<pw>@<host>:6379 ; empty = use FastAPI BackgroundTasks
    max_upload_mb: int = 50
    # AI gateway. Cerebras is tried first when its key is set; OpenRouter is the fallback.
    cerebras_api_key: str = ""
    cerebras_base_url: str = "https://api.cerebras.ai/v1"
    cerebras_model: str = "llama3.1-8b"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free"
    ai_timeout_seconds: float = 60.0
    tutor_daily_message_limit: int = 50  # per student per day, protects the AI budget

    
    @property
    def cors_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.frontend_origin.split(",")
            if origin.strip()
        ]


settings = Settings()
