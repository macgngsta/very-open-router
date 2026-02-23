"""Internal OpenAI-compatible provider adapter."""
from app.providers.openai import OpenAIAdapter


class InternalAdapter(OpenAIAdapter):
    """
    Adapter for internal OpenAI-compatible endpoints.

    This is a thin wrapper around OpenAIAdapter since the internal
    endpoint follows the OpenAI Chat Completions API format.
    """

    def __init__(self, provider_id: str, model_id: str, api_key: str, base_url: str):
        super().__init__(provider_id, model_id, api_key, base_url)
