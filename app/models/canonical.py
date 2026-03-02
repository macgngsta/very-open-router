"""Canonical data models for normalized requests/responses across providers."""

import uuid
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class CanonicalMessage(BaseModel):
    """A single message in a conversation."""

    role: Literal["system", "user", "assistant"]
    content: str
    name: Optional[str] = None


class CanonicalToolDefinition(BaseModel):
    """Tool/function definition."""

    name: str
    description: str
    parameters: Dict[str, Any]


class CanonicalRequest(BaseModel):
    """Normalized request format across all providers."""

    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    messages: List[CanonicalMessage]
    model: str = "auto"  # Can be "auto", a specific model name, or tier ("low", "mid", "high")
    max_tokens: int = 4096
    temperature: float = 1.0
    top_p: float = 1.0
    stream: bool = False
    tools: Optional[List[CanonicalToolDefinition]] = None
    system: Optional[str] = None  # Anthropic-style system message
    stop_sequences: Optional[List[str]] = None

    # Metadata
    ingress_protocol: Literal[
        "openai", "anthropic", "openai_chat", "anthropic_messages"
    ]  # v0.2: Support new protocol names
    forced_provider: Optional[str] = None  # Override routing
    forced_tier: Optional[str] = None  # Override tier selection
    forced_mode: Optional[str] = None  # v0.2: Override routing mode (admin only)
    api_key_id: Optional[int] = None  # Tenant ID for multi-tenancy support


class CanonicalUsage(BaseModel):
    """Token usage information."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class CanonicalResponse(BaseModel):
    """Normalized response format."""

    request_id: str
    content: str
    model: str
    provider_id: str
    tier: str
    finish_reason: Optional[str] = None
    usage: Optional[CanonicalUsage] = None
    error: Optional[str] = None
    routing_metadata: Optional[dict] = None


class CanonicalStreamChunk(BaseModel):
    """Normalized streaming chunk."""

    request_id: str
    delta: str
    finish_reason: Optional[str] = None
    usage: Optional[CanonicalUsage] = None
