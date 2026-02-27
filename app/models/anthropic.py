"""Anthropic API data models."""

from typing import Any, Dict, List, Literal, Optional, Union

from pydantic import BaseModel


class ContentBlock(BaseModel):
    """A content block in a message."""

    type: Literal["text", "tool_use", "tool_result"]
    text: Optional[str] = None
    id: Optional[str] = None
    name: Optional[str] = None
    input: Optional[Dict[str, Any]] = None
    tool_use_id: Optional[str] = None
    content: Optional[Union[str, List[Dict[str, Any]]]] = None


class Message(BaseModel):
    """A message in the conversation."""

    role: Literal["user", "assistant"]
    content: Union[str, List[ContentBlock]]


class ToolDefinition(BaseModel):
    """Tool definition for Anthropic."""

    name: str
    description: str
    input_schema: Dict[str, Any]


class MessageRequest(BaseModel):
    """Anthropic Messages API request."""

    model: str
    messages: List[Message]
    max_tokens: int
    system: Optional[Union[str, List[Dict[str, Any]]]] = None
    temperature: Optional[float] = 1.0
    top_p: Optional[float] = None
    top_k: Optional[int] = None
    stop_sequences: Optional[List[str]] = None
    stream: Optional[bool] = False
    tools: Optional[List[ToolDefinition]] = None
    metadata: Optional[Dict[str, Any]] = None


class Usage(BaseModel):
    """Token usage."""

    input_tokens: int
    output_tokens: int


class MessageResponse(BaseModel):
    """Anthropic Messages API response."""

    id: str
    type: Literal["message"] = "message"
    role: Literal["assistant"] = "assistant"
    content: List[ContentBlock]
    model: str
    stop_reason: Optional[str] = None
    stop_sequence: Optional[str] = None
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
    delta: Dict[str, Any]


class ContentBlockStopEvent(BaseModel):
    """content_block_stop event."""

    type: Literal["content_block_stop"] = "content_block_stop"
    index: int


class MessageDeltaEvent(BaseModel):
    """message_delta event."""

    type: Literal["message_delta"] = "message_delta"
    delta: Dict[str, Any]
    usage: Optional[Usage] = None


class MessageStopEvent(BaseModel):
    """message_stop event."""

    type: Literal["message_stop"] = "message_stop"


class PingEvent(BaseModel):
    """ping event."""

    type: Literal["ping"] = "ping"


MessageStreamEvent = Union[
    MessageStartEvent,
    ContentBlockStartEvent,
    ContentBlockDeltaEvent,
    ContentBlockStopEvent,
    MessageDeltaEvent,
    MessageStopEvent,
    PingEvent,
]


class CountTokensRequest(BaseModel):
    """Request for token counting."""

    model: str
    messages: List[Message]
    system: Optional[Union[str, List[Dict[str, Any]]]] = None
    tools: Optional[List[ToolDefinition]] = None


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

    data: List[ModelInfo]
    has_more: bool
    first_id: Optional[str] = None
    last_id: Optional[str] = None
