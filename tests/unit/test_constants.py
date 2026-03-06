"""Unit tests for system constants."""

from app.constants import (
    DEFAULT_MODE,
    DEFAULT_TIER,
    LOGICAL_MODEL_AUTO,
    LOGICAL_MODEL_BALANCED,
    LOGICAL_MODEL_FAST,
    LOGICAL_MODEL_POWERFUL,
    MODE_FAILOVER,
    MODE_PASSTHROUGH,
    MODE_SMART,
    TIER_HIGH,
    TIER_LOW,
    TIER_MID,
    VALID_MODES,
    VALID_TIERS,
)


class TestTierConstants:
    """Tests for tier-related constants."""

    def test_tier_values(self):
        """Test that tier constants have correct values."""
        assert TIER_LOW == "low"
        assert TIER_MID == "mid"
        assert TIER_HIGH == "high"

    def test_valid_tiers_list(self):
        """Test that VALID_TIERS contains all tier values."""
        assert len(VALID_TIERS) == 4
        assert TIER_LOW in VALID_TIERS
        assert TIER_MID in VALID_TIERS
        assert TIER_HIGH in VALID_TIERS

    def test_default_tier(self):
        """Test that default tier is mid."""
        assert DEFAULT_TIER == TIER_MID
        assert DEFAULT_TIER in VALID_TIERS


class TestModeConstants:
    """Tests for routing mode constants."""

    def test_mode_values(self):
        """Test that mode constants have correct values."""
        assert MODE_PASSTHROUGH == "passthrough"
        assert MODE_FAILOVER == "failover"
        assert MODE_SMART == "smart"

    def test_valid_modes_list(self):
        """Test that VALID_MODES contains all mode values."""
        assert len(VALID_MODES) == 3
        assert MODE_PASSTHROUGH in VALID_MODES
        assert MODE_FAILOVER in VALID_MODES
        assert MODE_SMART in VALID_MODES

    def test_default_mode(self):
        """Test that default mode is smart."""
        assert DEFAULT_MODE == MODE_SMART
        assert DEFAULT_MODE in VALID_MODES


class TestLogicalModelConstants:
    """Tests for logical model name constants."""

    def test_auto_logical_model(self):
        """Test auto logical model constant."""
        assert LOGICAL_MODEL_AUTO == "auto"

    def test_capability_logical_models(self):
        """Test that capability logical models have correct values."""
        assert LOGICAL_MODEL_FAST == "fast"
        assert LOGICAL_MODEL_BALANCED == "balanced"
        assert LOGICAL_MODEL_POWERFUL == "powerful"


class TestConstantsConsistency:
    """Tests to verify consistency across related constants."""

    def test_no_duplicate_tier_values(self):
        """Test that all tier values are unique."""
        assert len(VALID_TIERS) == len(set(VALID_TIERS))

    def test_no_duplicate_mode_values(self):
        """Test that all mode values are unique."""
        assert len(VALID_MODES) == len(set(VALID_MODES))

    def test_tier_values_are_strings(self):
        """Test that all tier values are strings."""
        for tier in VALID_TIERS:
            assert isinstance(tier, str)

    def test_mode_values_are_strings(self):
        """Test that all mode values are strings."""
        for mode in VALID_MODES:
            assert isinstance(mode, str)

    def test_logical_model_names_are_strings(self):
        """Test that all logical model names are strings."""
        assert isinstance(LOGICAL_MODEL_AUTO, str)
        assert isinstance(LOGICAL_MODEL_FAST, str)
        assert isinstance(LOGICAL_MODEL_BALANCED, str)
        assert isinstance(LOGICAL_MODEL_POWERFUL, str)
