"""CI smoke tests (R10).

Verify the router starts, accepts requests, and returns expected headers.
Uses respx to mock a single OpenAI-compatible provider. Labeled as 'smoke'
to avoid confusion with existing unit/integration/e2e test categories.
"""

import respx

from tests.integration.conftest import (
    OPENAI_BASE_URL,
    OPENAI_CHAT_RESPONSE,
    OPENAI_STREAM_LINES,
)

CHAT_COMPLETIONS_URL = f"{OPENAI_BASE_URL}/chat/completions"

SIMPLE_CHAT_BODY = {
    "model": "gpt-4o-mini",
    "messages": [{"role": "user", "content": "Smoke test"}],
}


class TestSmokeNonStreaming:
    """Smoke: non-streaming request returns 200 with routing headers."""

    @respx.mock
    def test_returns_200_with_provider_header(self, integration_client, auth_header):
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert "x-router-provider" in resp.headers
        body = resp.json()
        assert body["object"] == "chat.completion"
        assert len(body["choices"]) >= 1

    @respx.mock
    def test_response_has_valid_structure(self, integration_client, auth_header):
        respx.post(CHAT_COMPLETIONS_URL).respond(json=OPENAI_CHAT_RESPONSE)

        resp = integration_client.post(
            "/v1/chat/completions",
            json=SIMPLE_CHAT_BODY,
            headers=auth_header,
        )

        body = resp.json()
        assert "id" in body
        assert "choices" in body
        assert body["choices"][0]["message"]["content"]


class TestSmokeStreaming:
    """Smoke: streaming request returns 200 with SSE chunks."""

    @respx.mock
    def test_streaming_returns_sse_chunks(self, integration_client, auth_header):
        stream_content = "".join(OPENAI_STREAM_LINES)
        respx.post(CHAT_COMPLETIONS_URL).respond(
            content=stream_content,
            headers={"content-type": "text/event-stream"},
        )

        body = {**SIMPLE_CHAT_BODY, "stream": True}
        resp = integration_client.post(
            "/v1/chat/completions",
            json=body,
            headers=auth_header,
        )

        assert resp.status_code == 200
        assert "x-router-provider" in resp.headers

        # Verify SSE chunks are present
        text = resp.text
        assert "data:" in text


class TestSmokeErrorHandling:
    """Smoke: unconfigured model returns appropriate error."""

    @respx.mock
    def test_unknown_model_returns_error(self, integration_client, auth_header):
        resp = integration_client.post(
            "/v1/chat/completions",
            json={
                "model": "nonexistent-model-xyz",
                "messages": [{"role": "user", "content": "test"}],
            },
            headers=auth_header,
        )

        # Should return an error (4xx or 5xx), not hang or crash
        assert resp.status_code >= 400
