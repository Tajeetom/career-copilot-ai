from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"

    cors_origins: list[str] = ["http://localhost:3000"]

    # Database
    database_url: str = "sqlite+pysqlite:///./career_copilot.db"

    # Auth
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_access_token_ttl_minutes: int = 60
    jwt_refresh_token_ttl_days: int = 30

    # Uploads
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 10

    # AI provider abstraction
    ai_provider_name: str = "openai_compatible"
    ai_base_url: str = "https://api.openai.com/v1"
    ai_api_key: str = "replace_me"

    ai_chat_model: str = "gpt-4o-mini"
    ai_embed_model: str = "text-embedding-3-small"

    # Sentence Transformers
    hf_home: str = "/data/hf"
    sentence_transformer_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # Vector DB (Chroma)
    chroma_persist_dir: str = "/data/chroma"
    chroma_collection_jobs: str = "jobs"
    chroma_collection_resume: str = "resume_profiles"

    # Email notifications
    email_provider: str = "smtp"
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    email_from: str = "no-reply@career-copilot.ai"

    # Job sources config
    job_sources_config_path: str = "/config/job_sources.json"

    # Anthropic (Claude) — for ATS scoring and CV optimization
    anthropic_api_key: str = ""

    # LinkedIn auto-apply credentials
    linkedin_email: str = ""
    linkedin_password: str = ""

    # Observability
    sentry_dsn: str | None = None


settings = Settings()
