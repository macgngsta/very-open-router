"""AWS Bedrock provider adapter (Anthropic Claude models only for v0)."""
import json
from typing import AsyncGenerator, Dict, Any, Optional
import asyncio
from functools import partial

from app.providers.base import ProviderAdapter
from app.providers.registry import register_provider, ProviderConfigSchema, ConfigField
from app.models.canonical import (
    CanonicalRequest, CanonicalResponse, CanonicalStreamChunk,
    CanonicalUsage
)


@register_provider("bedrock")
class BedrockAdapter(ProviderAdapter):
    """Adapter for AWS Bedrock (Anthropic Claude models)."""

    def __init__(
        self,
        provider_id: str,
        model_id: str,
        aws_region: str,
        aws_access_key_id: str,
        aws_secret_access_key: str,
        aws_session_token: Optional[str] = None
    ):
        super().__init__(provider_id, model_id)
        self.aws_region = aws_region
        self.aws_access_key_id = aws_access_key_id
        self.aws_secret_access_key = aws_secret_access_key
        self.aws_session_token = aws_session_token

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        """Return configuration schema for AWS Bedrock provider."""
        return ProviderConfigSchema(
            provider_type="bedrock",
            display_name="AWS Bedrock",
            description="AWS Bedrock with Claude models",
            auth_method="aws_sigv4",
            supports_streaming=True,
            supports_tools=True,
            supports_vision=True,
            config_fields=[
                ConfigField(
                    name="aws_region",
                    type="string",
                    label="AWS Region",
                    description="AWS region for Bedrock service",
                    required=True,
                    default="us-east-1",
                    placeholder="us-east-1",
                    env_var_name="AWS_REGION"
                ),
                ConfigField(
                    name="aws_access_key_id",
                    type="string",
                    label="AWS Access Key ID",
                    description="AWS access key ID for authentication",
                    required=True,
                    placeholder="AKIA...",
                    env_var_name="AWS_ACCESS_KEY_ID",
                    sensitive=True
                ),
                ConfigField(
                    name="aws_secret_access_key",
                    type="password",
                    label="AWS Secret Access Key",
                    description="AWS secret access key for authentication",
                    required=True,
                    env_var_name="AWS_SECRET_ACCESS_KEY",
                    sensitive=True
                ),
                ConfigField(
                    name="aws_session_token",
                    type="password",
                    label="AWS Session Token",
                    description="AWS session token (optional, for temporary credentials)",
                    required=False,
                    env_var_name="AWS_SESSION_TOKEN",
                    sensitive=True
                )
            ]
        )

    def _get_bedrock_client(self):
        """Create Bedrock runtime client."""
        import boto3

        kwargs = {
            'region_name': self.aws_region,
            'aws_access_key_id': self.aws_access_key_id,
            'aws_secret_access_key': self.aws_secret_access_key
        }

        # Add session token if present (for temporary credentials)
        if self.aws_session_token:
            kwargs['aws_session_token'] = self.aws_session_token

        return boto3.client('bedrock-runtime', **kwargs)

    def _canonical_to_bedrock(self, request: CanonicalRequest) -> Dict[str, Any]:
        """Convert canonical request to Bedrock Anthropic format."""
        messages = []

        for msg in request.messages:
            if msg.role != "system":  # System handled separately
                messages.append({
                    "role": msg.role,
                    "content": msg.content
                })

        body = {
            "anthropic_version": "bedrock-2023-05-31",
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "top_p": request.top_p
        }

        # Add system message if present
        if request.system:
            body["system"] = request.system

        # Add stop sequences if present
        if request.stop_sequences:
            body["stop_sequences"] = request.stop_sequences

        return body

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Bedrock request."""
        body = self._canonical_to_bedrock(request)

        # Bedrock client is synchronous, run in thread pool
        loop = asyncio.get_event_loop()
        client = self._get_bedrock_client()

        try:
            response = await loop.run_in_executor(
                None,
                partial(
                    client.invoke_model,
                    modelId=self.model_id,
                    body=json.dumps(body)
                )
            )

            # Parse response
            response_body = json.loads(response['body'].read())

            # Extract content from Anthropic format
            content = ""
            if response_body.get("content"):
                for block in response_body["content"]:
                    if block.get("type") == "text" and block.get("text"):
                        content += block["text"]

            # Extract usage
            usage = None
            if response_body.get("usage"):
                usage_data = response_body["usage"]
                usage = CanonicalUsage(
                    prompt_tokens=usage_data.get("input_tokens", 0),
                    completion_tokens=usage_data.get("output_tokens", 0),
                    total_tokens=usage_data.get("input_tokens", 0) + usage_data.get("output_tokens", 0)
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",  # Will be set by router
                finish_reason=response_body.get("stop_reason"),
                usage=usage
            )

        except Exception as e:
            return CanonicalResponse(
                request_id=request.request_id,
                content="",
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",
                error=f"Bedrock error: {str(e)}"
            )

    async def execute_stream(
        self, request: CanonicalRequest
    ) -> AsyncGenerator[CanonicalStreamChunk, None]:
        """Execute streaming Bedrock request."""
        body = self._canonical_to_bedrock(request)

        loop = asyncio.get_event_loop()
        client = self._get_bedrock_client()

        try:
            response = await loop.run_in_executor(
                None,
                partial(
                    client.invoke_model_with_response_stream,
                    modelId=self.model_id,
                    body=json.dumps(body)
                )
            )

            # Process the event stream
            stream = response['body']

            # Stream is an iterator, process incrementally
            def get_next_chunk():
                """Get next chunk from stream iterator."""
                try:
                    event = next(stream)
                    if 'chunk' in event:
                        return json.loads(event['chunk']['bytes'].decode())
                    return None
                except StopIteration:
                    return 'DONE'

            # Yield chunks as they arrive
            while True:
                chunk = await loop.run_in_executor(None, get_next_chunk)
                if chunk == 'DONE':
                    break
                if chunk is None:
                    continue
                # Handle content_block_delta
                if chunk.get("type") == "content_block_delta":
                    delta = chunk.get("delta", {})
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        yield CanonicalStreamChunk(
                            request_id=request.request_id,
                            delta=delta["text"],
                            finish_reason=None
                        )

                # Handle message_delta (final metadata)
                elif chunk.get("type") == "message_delta":
                    delta = chunk.get("delta", {})
                    finish_reason = delta.get("stop_reason")

                    usage = None
                    if chunk.get("usage"):
                        usage_data = chunk["usage"]
                        usage = CanonicalUsage(
                            prompt_tokens=usage_data.get("input_tokens", 0),
                            completion_tokens=usage_data.get("output_tokens", 0),
                            total_tokens=usage_data.get("input_tokens", 0) + usage_data.get("output_tokens", 0)
                        )

                    if finish_reason or usage:
                        yield CanonicalStreamChunk(
                            request_id=request.request_id,
                            delta="",
                            finish_reason=finish_reason,
                            usage=usage
                        )

        except Exception as e:
            raise Exception(f"Bedrock streaming error: {str(e)}")
