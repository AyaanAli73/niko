"""Unit tests for configuration validation rules."""

from __future__ import annotations

import unittest

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationValidationError
from jarvis_lite.config.validator import validate_config_dict


class TestConfigValidation(unittest.TestCase):
    def test_valid_defaults_pass(self) -> None:
        issues = validate_config_dict(get_default_config_dict(), raise_on_error=True)
        self.assertEqual(issues, [])

    def test_unknown_key_rejected(self) -> None:
        data = get_default_config_dict()
        data["application"]["unknown_flag"] = True
        with self.assertRaises(ConfigurationValidationError):
            validate_config_dict(data)

    def test_invalid_profile_rejected(self) -> None:
        data = get_default_config_dict()
        data["performance"]["profile"] = "turbo_max"
        with self.assertRaises(ConfigurationValidationError):
            validate_config_dict(data)

    def test_hard_limit_below_soft_limit_rejected(self) -> None:
        data = get_default_config_dict()
        data["performance"]["memory_soft_limit_mb"] = 1024
        data["performance"]["memory_hard_limit_mb"] = 512
        with self.assertRaises(ConfigurationValidationError):
            validate_config_dict(data)

    def test_invalid_log_level_and_volume_rejected(self) -> None:
        data = get_default_config_dict()
        data["logging"]["level"] = "VERBOSE"
        data["voice"]["volume"] = 1.5
        with self.assertRaises(ConfigurationValidationError) as ctx:
            validate_config_dict(data)
        self.assertGreaterEqual(len(ctx.exception.issues), 2)

    def test_cloud_fallback_and_arbitrary_shell_rejected(self) -> None:
        data = get_default_config_dict()
        data["ai"]["allow_cloud_fallback"] = True
        data["automation"]["allow_arbitrary_shell"] = True
        with self.assertRaises(ConfigurationValidationError) as ctx:
            validate_config_dict(data)
        codes = {i.code for i in ctx.exception.issues}
        self.assertIn("SECURITY_POLICY_VIOLATION", codes)

    def test_enabled_future_feature_emits_warning_only(self) -> None:
        data = get_default_config_dict()
        data["speech_recognition"]["enabled"] = True
        issues = validate_config_dict(data, raise_on_error=True)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].severity, "warning")
        self.assertEqual(issues[0].code, "UNIMPLEMENTED_FEATURE_ENABLED")


if __name__ == "__main__":
    unittest.main()
