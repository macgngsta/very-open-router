"""System-wide constants for Very Open Router.

This module defines constants used throughout the application to ensure
consistency and prevent hardcoded magic strings.
"""

# Tier Constants
# --------------
# Tiers represent model quality/cost categories used for routing decisions.
# The classifier assigns incoming requests to one of these tiers based on
# complexity analysis.

TIER_LOW = "low"  # Small, fast models for simple requests
TIER_MID = "mid"  # Medium models for general-purpose requests
TIER_HIGH = "high"  # Large, capable models for complex requests
TIER_ULTRA = "ultra"  # Most capable models for the hardest tasks

# Valid tier values (used for validation)
VALID_TIERS = [TIER_LOW, TIER_MID, TIER_HIGH, TIER_ULTRA]

# Default tier when classifier fails or is disabled
DEFAULT_TIER = TIER_MID


# Routing Modes
# -------------
# Routing modes determine how requests are dispatched to providers.

MODE_PASSTHROUGH = "passthrough"  # Direct pass-through to specific provider
MODE_FAILOVER = "failover"  # Try providers in priority order
MODE_SMART = "smart"  # Intelligent routing with classification

VALID_MODES = [MODE_PASSTHROUGH, MODE_FAILOVER, MODE_SMART]

DEFAULT_MODE = MODE_SMART


# Special Logical Model Names
# ---------------------------
# These logical model names have special meaning in the routing system.

LOGICAL_MODEL_AUTO = "auto"  # Triggers smart classification and tier selection

# Logical model names — these are the names clients use to request a model.
LOGICAL_MODEL_FAST = "fast"
LOGICAL_MODEL_BALANCED = "balanced"
LOGICAL_MODEL_POWERFUL = "powerful"
LOGICAL_MODEL_FRONTIER = "frontier"
LOGICAL_MODEL_TOOLS = "tools"
LOGICAL_MODEL_VISION = "vision"
LOGICAL_MODEL_THINKING = "thinking"
LOGICAL_MODEL_EMBEDDING = "embedding"
