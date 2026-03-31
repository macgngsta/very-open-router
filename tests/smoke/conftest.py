"""Smoke test fixtures.

Reuses the integration test infrastructure (test client, mock providers, auth).
"""

from tests.integration.conftest import (  # noqa: F401
    auth_header,
    integration_client,
)
