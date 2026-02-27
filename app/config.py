"""Configuration management for Very Open Router."""
import os
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Database
    database_path: str = "./data/router.sqlite"
    metrics_database_path: Optional[str] = None  # If None, use database_path

    # Health check settings
    health_check_interval: float = 5.0  # Check every 5 seconds (was 1.0)
    health_check_jitter: float = 1.0    # Random jitter up to 1 second
    health_check_timeout: float = 0.6

    # OpenAI
    openai_api_key: Optional[str] = None
    openai_base_url: str = "https://api.openai.com/v1"

    # Anthropic
    anthropic_api_key: Optional[str] = None
    anthropic_base_url: str = "https://api.anthropic.com"

    # AWS Bedrock
    aws_region: str = "us-east-1"
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_session_token: Optional[str] = None

    # Ollama
    ollama_base_url: str = "http://localhost:11434"

    # Gemini
    gemini_api_key: Optional[str] = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"

    # Internal endpoint
    internal_base_url: Optional[str] = None
    internal_api_key: Optional[str] = None

    # Provider enable/disable flags (environment-level master switches)
    openai_enabled: bool = True
    anthropic_enabled: bool = True
    bedrock_enabled: bool = True
    ollama_enabled: bool = True
    gemini_enabled: bool = True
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

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


# Global settings instance
settings = Settings()
