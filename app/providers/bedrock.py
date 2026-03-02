"""AWS Bedrock provider adapter."""

import asyncio
import json
import logging
from functools import partial
from typing import Any, AsyncGenerator, Dict, Optional

from app.models.canonical import (
    CanonicalRequest,
    CanonicalResponse,
    CanonicalStreamChunk,
    CanonicalUsage,
)
from app.providers.base import ProviderAdapter
from app.providers.registry import ConfigField, ProviderConfigSchema, register_provider

logger = logging.getLogger(__name__)


@register_provider("bedrock")
class BedrockAdapter(ProviderAdapter):
    """Adapter for AWS Bedrock (Anthropic Claude models).

    Supports two authentication modes:
    1. AWS profile (preferred for local dev / SSO) — set aws_profile
    2. Explicit credentials — set aws_access_key_id + aws_secret_access_key

    When aws_profile is set, boto3 handles credential resolution including
    SSO token refresh, so temporary credentials never go stale.
    """

    def __init__(
        self,
        provider_id: str,
        model_id: str,
        aws_region: str = "us-east-1",
        aws_profile: Optional[str] = None,
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        aws_session_token: Optional[str] = None,
    ):
        super().__init__(provider_id, model_id)
        self.aws_region = aws_region
        self.aws_profile = aws_profile
        self.aws_access_key_id = aws_access_key_id
        self.aws_secret_access_key = aws_secret_access_key
        self.aws_session_token = aws_session_token

    @classmethod
    def get_config_schema(cls) -> ProviderConfigSchema:
        return ProviderConfigSchema(
            provider_type="bedrock",
            display_name="AWS Bedrock",
            description=(
                "AWS Bedrock with Claude models. "
                "Leave credentials blank to use the default AWS credential chain "
                "(instance roles, env vars, SSO profiles)."
            ),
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
                    required=False,
                    default="us-east-1",
                    placeholder="us-east-1",
                    env_var_name="AWS_REGION",
                ),
                ConfigField(
                    name="aws_profile",
                    type="string",
                    label="AWS Profile",
                    description="Named AWS CLI/SSO profile (recommended for local dev)",
                    required=False,
                    placeholder="my-bedrock-profile",
                    env_var_name="AWS_PROFILE",
                ),
                ConfigField(
                    name="aws_access_key_id",
                    type="string",
                    label="AWS Access Key ID",
                    description="Explicit access key (leave blank to use profile or instance role)",
                    required=False,
                    placeholder="AKIA...",
                    env_var_name="AWS_ACCESS_KEY_ID",
                    sensitive=True,
                ),
                ConfigField(
                    name="aws_secret_access_key",
                    type="password",
                    label="AWS Secret Access Key",
                    description="Explicit secret key (leave blank to use profile or instance role)",
                    required=False,
                    env_var_name="AWS_SECRET_ACCESS_KEY",
                    sensitive=True,
                ),
                ConfigField(
                    name="aws_session_token",
                    type="password",
                    label="AWS Session Token",
                    description="Session token for temporary credentials",
                    required=False,
                    env_var_name="AWS_SESSION_TOKEN",
                    sensitive=True,
                ),
            ],
        )

    def _get_boto_session(self):
        """Create a boto3 Session using profile or explicit credentials."""
        import boto3

        if self.aws_profile:
            return boto3.Session(
                profile_name=self.aws_profile,
                region_name=self.aws_region,
            )

        kwargs = {"region_name": self.aws_region}
        if self.aws_access_key_id:
            kwargs["aws_access_key_id"] = self.aws_access_key_id
        if self.aws_secret_access_key:
            kwargs["aws_secret_access_key"] = self.aws_secret_access_key
        if self.aws_session_token:
            kwargs["aws_session_token"] = self.aws_session_token
        return boto3.Session(**kwargs)

    def _get_bedrock_client(self):
        """Create Bedrock runtime client."""
        return self._get_boto_session().client("bedrock-runtime")

    async def test_connection(self) -> Dict[str, Any]:
        """Test Bedrock connectivity via invoke with a tiny prompt."""
        import time

        start_time = time.time()
        try:
            session = self._get_boto_session()
            client = session.client("bedrock-runtime")
            body = json.dumps(
                {
                    "anthropic_version": "bedrock-2023-05-31",
                    "messages": [{"role": "user", "content": "hi"}],
                    "max_tokens": 1,
                }
            )
            loop = asyncio.get_event_loop()
            # Use a known inference-profile-compatible model
            test_model = self.model_id or "us.anthropic.claude-3-5-haiku-20241022-v1:0"
            resp = await loop.run_in_executor(
                None, partial(client.invoke_model, modelId=test_model, body=body)
            )
            json.loads(resp["body"].read())
            latency_ms = (time.time() - start_time) * 1000
            return {
                "success": True,
                "latency_ms": round(latency_ms, 2),
                "error": None,
                "details": {"region": self.aws_region, "profile": self.aws_profile},
            }
        except Exception as e:
            latency_ms = (time.time() - start_time) * 1000
            return {
                "success": False,
                "latency_ms": round(latency_ms, 2),
                "error": str(e),
                "details": {
                    "region": self.aws_region,
                    "profile": self.aws_profile,
                    "exception_type": type(e).__name__,
                },
            }

    def _canonical_to_bedrock(self, request: CanonicalRequest) -> Dict[str, Any]:
        """Convert canonical request to Bedrock Anthropic format."""
        messages = []
        for msg in request.messages:
            if msg.role != "system":
                messages.append({"role": msg.role, "content": msg.content})

        body: Dict[str, Any] = {
            "anthropic_version": "bedrock-2023-05-31",
            "messages": messages,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "top_p": request.top_p,
        }

        if request.system:
            body["system"] = request.system
        if request.stop_sequences:
            body["stop_sequences"] = request.stop_sequences

        return body

    async def execute(self, request: CanonicalRequest) -> CanonicalResponse:
        """Execute non-streaming Bedrock request."""
        body = self._canonical_to_bedrock(request)
        loop = asyncio.get_event_loop()
        client = self._get_bedrock_client()

        try:
            response = await loop.run_in_executor(
                None, partial(client.invoke_model, modelId=self.model_id, body=json.dumps(body))
            )
            response_body = json.loads(response["body"].read())

            content = ""
            if response_body.get("content"):
                for block in response_body["content"]:
                    if block.get("type") == "text" and block.get("text"):
                        content += block["text"]

            usage = None
            if response_body.get("usage"):
                u = response_body["usage"]
                usage = CanonicalUsage(
                    prompt_tokens=u.get("input_tokens", 0),
                    completion_tokens=u.get("output_tokens", 0),
                    total_tokens=u.get("input_tokens", 0) + u.get("output_tokens", 0),
                )

            return CanonicalResponse(
                request_id=request.request_id,
                content=content,
                model=self.model_id,
                provider_id=self.provider_id,
                tier="unknown",
                finish_reason=response_body.get("stop_reason"),
                usage=usage,
            )

        except Exception as e:
            raise RuntimeError(f"Bedrock error: {e}") from e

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
                    body=json.dumps(body),
                ),
            )

            stream = response["body"]

            def get_next_chunk():
                try:
                    event = next(stream)
                    if "chunk" in event:
                        return json.loads(event["chunk"]["bytes"].decode())
                    return None
                except StopIteration:
                    return "DONE"

            while True:
                chunk = await loop.run_in_executor(None, get_next_chunk)
                if chunk == "DONE":
                    break
                if chunk is None:
                    continue

                if chunk.get("type") == "content_block_delta":
                    delta = chunk.get("delta", {})
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        yield CanonicalStreamChunk(
                            request_id=request.request_id,
                            delta=delta["text"],
                            finish_reason=None,
                        )

                elif chunk.get("type") == "message_delta":
                    delta = chunk.get("delta", {})
                    finish_reason = delta.get("stop_reason")
                    usage = None
                    if chunk.get("usage"):
                        u = chunk["usage"]
                        usage = CanonicalUsage(
                            prompt_tokens=u.get("input_tokens", 0),
                            completion_tokens=u.get("output_tokens", 0),
                            total_tokens=u.get("input_tokens", 0) + u.get("output_tokens", 0),
                        )
                    if finish_reason or usage:
                        yield CanonicalStreamChunk(
                            request_id=request.request_id,
                            delta="",
                            finish_reason=finish_reason,
                            usage=usage,
                        )

        except Exception as e:
            raise RuntimeError(f"Bedrock streaming error: {e}") from e
