"""System-wide constants for Very Open Router.

This module defines constants used throughout the application to ensure
consistency and prevent hardcoded magic strings.
"""

# Tier Constants
# --------------
# Tiers represent model quality/cost categories used for routing decisions.
# The classifier assigns incoming requests to one of these tiers based on
# complexity analysis.

TIER_LOW = "low"       # Small, fast models for simple requests
TIER_MID = "mid"       # Medium models for general-purpose requests
TIER_HIGH = "high"     # Large, capable models for complex requests

# Valid tier values (used for validation)
VALID_TIERS = [TIER_LOW, TIER_MID, TIER_HIGH]

# Default tier when classifier fails or is disabled
DEFAULT_TIER = TIER_MID


# Routing Modes
# -------------
# Routing modes determine how requests are dispatched to providers.

MODE_PASSTHROUGH = "passthrough"  # Direct pass-through to specific provider
MODE_FAILOVER = "failover"        # Try providers in priority order
MODE_SMART = "smart"             # Intelligent routing with classification

VALID_MODES = [MODE_PASSTHROUGH, MODE_FAILOVER, MODE_SMART]

DEFAULT_MODE = MODE_SMART


# Special Logical Model Names
# ---------------------------
# These logical model names have special meaning in the routing system.

LOGICAL_MODEL_AUTO = "auto"  # Triggers smart classification and tier selection

# Note: Logical models can also be named after tiers ("low", "mid", "high")
# to allow explicit tier requests without classification.
LOGICAL_MODEL_LOW = TIER_LOW
LOGICAL_MODEL_MID = TIER_MID
LOGICAL_MODEL_HIGH = TIER_HIGH
