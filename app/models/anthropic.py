"""Anthropic API data models."""

from typing import Any, Literal

from pydantic import BaseModel


class ContentBlock(BaseModel):
    """A content block in a message."""

    type: Literal["text", "tool_use", "tool_result"]
    text: str | None = None
    id: str | None = None
    name: str | None = None
    input: dict[str, Any] | None = None
    tool_use_id: str | None = None
    content: str | list[dict[str, Any]] | None = None


class Message(BaseModel):
    """A message in the conversation."""

    role: Literal["user", "assistant"]
    content: str | list[ContentBlock]


class ToolDefinition(BaseModel):
    """Tool definition for Anthropic."""

    name: str
    description: str
    input_schema: dict[str, Any]


class MessageRequest(BaseModel):
    """Anthropic Messages API request."""

    model: str
    messages: list[Message]
    max_tokens: int
    system: str | list[dict[str, Any]] | None = None
    temperature: float | None = 1.0
    top_p: float | None = None
    top_k: int | None = None
    stop_sequences: list[str] | None = None
    stream: bool | None = False
    tools: list[ToolDefinition] | None = None
    metadata: dict[str, Any] | None = None


class Usage(BaseModel):
    """Token usage."""

    input_tokens: int
    output_tokens: int


class MessageResponse(BaseModel):
    """Anthropic Messages API response."""

    id: str
    type: Literal["message"] = "message"
    role: Literal["assistant"] = "assistant"
    content: list[ContentBlock]
    model: str
    stop_reason: str | None = None
    stop_sequence: str | None = None
    usage: Usage


class MessageStreamEventType(BaseModel):
    """Base for streaming events."""

    type: str


class MessageStartEvent(BaseModel):
    """message_start event."""

    type: Literal["message_start"] = "message_start"
    message: MessageResponse


class ContentBlockStartEvent(BaseModel):
    """content_block_start event."""

    type: Literal["content_block_start"] = "content_block_start"
    index: int
    content_block: ContentBlock


class ContentBlockDeltaEvent(BaseModel):
    """content_block_delta event."""

    type: Literal["content_block_delta"] = "content_block_delta"
    index: int
    delta: dict[str, Any]


class ContentBlockStopEvent(BaseModel):
    """content_block_stop event."""

    type: Literal["content_block_stop"] = "content_block_stop"
    index: int


class MessageDeltaEvent(BaseModel):
    """message_delta event."""

    type: Literal["message_delta"] = "message_delta"
    delta: dict[str, Any]
    usage: Usage | None = None


class MessageStopEvent(BaseModel):
    """message_stop event."""

    type: Literal["message_stop"] = "message_stop"


class PingEvent(BaseModel):
    """ping event."""

    type: Literal["ping"] = "ping"


MessageStreamEvent = (
    MessageStartEvent
    | ContentBlockStartEvent
    | ContentBlockDeltaEvent
    | ContentBlockStopEvent
    | MessageDeltaEvent
    | MessageStopEvent
    | PingEvent
)


class CountTokensRequest(BaseModel):
    """Request for token counting."""

    model: str
    messages: list[Message]
    system: str | list[dict[str, Any]] | None = None
    tools: list[ToolDefinition] | None = None


class CountTokensResponse(BaseModel):
    """Response for token counting."""

    input_tokens: int


class ModelInfo(BaseModel):
    """Model information."""

    type: Literal["model"] = "model"
    id: str
    display_name: str
    created_at: str


class ModelListResponse(BaseModel):
    """List of models."""

    data: list[ModelInfo]
    has_more: bool
    first_id: str | None = None
    last_id: str | None = None
