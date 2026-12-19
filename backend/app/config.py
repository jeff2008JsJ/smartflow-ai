from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SECRET = "CHANGE_THIS_SECRET_BEFORE_PRODUCTION"


class Settings(BaseSettings):
    app_name: str = "SmartFlow AI API"
    environment: str = "development"
    database_url: str = "postgresql+psycopg://smartflow:smartflow_dev@db:5432/smartflow"
    jwt_secret_key: str = DEFAULT_SECRET
    access_token_minutes: int = 60
    cors_origins: str = "http://localhost:5173"
    public_app_url: str = "http://localhost:5173"
    upload_dir: str = "/data/uploads"
    max_upload_mb: int = 20
    scheduler_enabled: bool = True
    scheduler_interval_seconds: int = 30
    allow_private_webhooks: bool = True
    model_provider: str = "openai"
    model_api_key: str = ""
    model_base_url: str = ""
    model_name: str = ""
    fallback_model_provider: str = ""
    fallback_model_api_key: str = ""
    fallback_model_base_url: str = ""
    fallback_model_name: str = ""
    openai_model: str = "gpt-4o-mini"
    anthropic_model: str = "claude-3-5-haiku-latest"
    groq_model: str = "llama-3.3-70b-versatile"
    gemini_model: str = "gemini-3-flash-preview"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_use_tls: bool = True
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    stripe_price_pro: str = ""
    stripe_price_enterprise: str = ""
    asaas_api_key: str = ""
    asaas_environment: str = "sandbox"
    asaas_webhook_token: str = ""
    asaas_price_pro_brl: float = 199.0
    asaas_price_enterprise_brl: float = 699.0
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def stripe_configured(self) -> bool:
        return bool(self.stripe_secret_key)

    @property
    def asaas_configured(self) -> bool:
        return bool(self.asaas_api_key)

    @property
    def asaas_base_url(self) -> str:
        if self.asaas_environment.lower().strip() == "production":
            return "https://api.asaas.com/v3"
        return "https://api-sandbox.asaas.com/v3"

    @property
    def fallback_configured(self) -> bool:
        p = self.fallback_model_provider.lower().strip()
        if not p:
            return False
        if p == "ollama":
            return bool(self.fallback_model_base_url or self.ollama_base_url)
        if p == self.model_provider.lower().strip():
            return bool(self.fallback_model_api_key or self.model_api_key)
        return bool(self.fallback_model_api_key)

    @property
    def assistant_configured(self) -> bool:
        if self.model_provider.lower().strip() == "ollama":
            primary = bool(self.model_base_url or self.ollama_base_url)
        else:
            primary = bool(self.model_api_key)
        return primary or self.fallback_configured

    @model_validator(mode="after")
    def _secure_production_defaults(self) -> "Settings":
        if self.is_production and "allow_private_webhooks" not in self.model_fields_set:
            self.allow_private_webhooks = False
        return self


settings = Settings()

if settings.is_production and (settings.jwt_secret_key in (DEFAULT_SECRET, "local-dev-change-this-secret") or len(settings.jwt_secret_key) < 32):
    raise RuntimeError("JWT_SECRET_KEY precisa ser trocado por um valor aleatório com 32+ caracteres em produção.")
