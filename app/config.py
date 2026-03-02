"""Configuration management for Very Open Router."""

from typing import Optional

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database
    database_path: str = "./data/router.sqlite"
    metrics_database_path: str = "./data/metrics.sqlite"

    # Health check settings
    health_check_interval: float = 5.0  # Check every 5 seconds (was 1.0)
    health_check_jitter: float = 1.0  # Random jitter up to 1 second
    health_check_timeout: float = 0.6

    # OpenAI
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"

    # Anthropic
    anthropic_api_key: Optional[str] = None
    anthropic_base_url: str = "https://api.anthropic.com"

    # AWS Bedrock
    aws_region: str = "us-east-1"
    aws_profile: Optional[str] = None
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_session_token: Optional[str] = None

    # Ollama
    ollama_base_url: str = "http://localhost:11434"

    # Gemini
    gemini_api_key: Optional[str] = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"

    # Azure OpenAI
    azure_openai_api_key: Optional[str] = None
    azure_openai_endpoint: Optional[str] = None
    azure_openai_deployment: Optional[str] = None
    azure_openai_api_version: str = "2024-10-21"

    # OpenAI-compatible providers
    groq_api_key: Optional[str] = None
    together_api_key: Optional[str] = None
    fireworks_api_key: Optional[str] = None
    mistral_api_key: Optional[str] = None
    deepseek_api_key: Optional[str] = None
    xai_api_key: Optional[str] = None
    openrouter_api_key: Optional[str] = None

    # Internal endpoint
    internal_base_url: Optional[str] = None
    internal_api_key: Optional[str] = None

    # Provider enable/disable flags (environment-level master switches)
    openai_enabled: bool = True
    anthropic_enabled: bool = True
    bedrock_enabled: bool = True
    ollama_enabled: bool = True
    gemini_enabled: bool = True
    azure_openai_enabled: bool = False
    groq_enabled: bool = False
    together_enabled: bool = False
    fireworks_enabled: bool = False
    mistral_enabled: bool = False
    deepseek_enabled: bool = False
    xai_enabled: bool = False
    openrouter_enabled: bool = False
    internal_enabled: bool = True

    # Routing settings
    classifier_model: str = "llama3.2:3b"
    classifier_enabled: bool = True

    # Logging
    log_level: str = "INFO"

    # Server
    port: int = 5001
    host: str = "0.0.0.0"

    # Admin authentication
    router_admin_token: Optional[str] = None
    router_cookie_secret: Optional[str] = None

    # Telemetry — external integrations (disabled by default)
    otel_exporter_otlp_endpoint: Optional[str] = None
    otel_service_name: str = "very-open-router"
    prometheus_enabled: bool = False

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


# Global settings instance
settings = Settings()
