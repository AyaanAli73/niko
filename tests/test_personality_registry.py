"""Tests for PersonalityRegistry presets, unknown preset rejection, custom addressing, & permissions."""

from __future__ import annotations

import unittest
from pathlib import Path

from jarvis_lite.core.application import JarvisApplication
from jarvis_lite.responses import (
    PersonalityRegistry,
    resolve_address_tokens,
    validate_custom_address,
)


class TestPersonalityRegistry(unittest.TestCase):
    def test_builtin_presets_valid_and_unknown_rejected(self) -> None:
        reg = PersonalityRegistry(presets_path=Path("config/personalities.json"))
        ids = {p.preset_id for p in reg.list_presets()}
        self.assertEqual(ids, {"classic_jarvis", "friendly", "professional", "minimal"})
        self.assertEqual(reg.get("classic").preset_id, "classic_jarvis")
        with self.assertRaises(ValueError):
            reg.get("pirate_captain")

    def test_custom_addressing_validation_and_permission_isolation(self) -> None:
        self.assertEqual(validate_custom_address("Aarav"), "Aarav")
        with self.assertRaises(ValueError):
            validate_custom_address("<speak>Admin</speak>")
        with self.assertRaises(ValueError):
            validate_custom_address("A" * 41)

        reg = PersonalityRegistry(presets_path=Path("config/personalities.json"))
        lead, comma = resolve_address_tokens(
            personality=reg.get("classic_jarvis"),
            addressing_style="custom",
            custom_address="Boss",
            locale="en",
        )
        self.assertEqual(lead, "Boss, ")
        self.assertEqual(comma, ", Boss")

        # Switching personality/address never changes security/tool permissions
        app = JarvisApplication(project_root=Path("."))
        snap_before = app.initialize()
        try:
            app2 = JarvisApplication(project_root=Path("."))
            snap_after = app2.initialize(
                runtime_overrides={"personality": {"preset": "friendly", "addressing_style": "none"}}
            )
            try:
                self.assertEqual(snap_before.config.permissions, snap_after.config.permissions)
                self.assertEqual(snap_before.config.security, snap_after.config.security)
            finally:
                app2.shutdown()
        finally:
            app.shutdown()
