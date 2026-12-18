"""Unit tests for TOML configuration loading, merging, precedence, and reload."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from jarvis_lite.config.errors import (
    ConfigurationNotFoundError,
    ConfigurationParseError,
    UnsupportedSchemaError,
)
from jarvis_lite.config.manager import ConfigurationManager


def _fixed_resolver(profile: str, _root: Path) -> tuple[str, str, list[str], list[str]]:
    eff = "balanced" if profile == "auto" else profile
    return "balanced", eff, [], []


class TestConfigLoader(unittest.TestCase):
    def test_builtin_defaults_without_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            snap = mgr.load(require_main_config=False)
            self.assertEqual(snap.config.application.name, "JARVIS Lite")
            self.assertEqual(snap.effective_profile, "balanced")
            self.assertIn("builtin_defaults", snap.sources)

    def test_missing_required_main_config_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            with self.assertRaises(ConfigurationNotFoundError):
                mgr.load(require_main_config=True)

    def test_invalid_toml_syntax_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text("schema_version = [unclosed", encoding="utf-8")
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            with self.assertRaises(ConfigurationParseError):
                mgr.load()

    def test_unsupported_schema_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text("schema_version = 99\n", encoding="utf-8")
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            with self.assertRaises(UnsupportedSchemaError):
                mgr.load()

    def test_precedence_local_and_runtime_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            (cfg_dir / "config.toml").write_text(
                'schema_version = 1\n[application]\nlanguage = "english"\n',
                encoding="utf-8",
            )
            (cfg_dir / "config.local.toml").write_text(
                'schema_version = 1\n[application]\nlanguage = "hindi"\n',
                encoding="utf-8",
            )
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            snap = mgr.load(runtime_overrides={"application": {"language": "hinglish"}})
            self.assertEqual(snap.config.application.language, "hinglish")
            self.assertIn("config/config.toml", snap.sources)
            self.assertIn("config/config.local.toml", snap.sources)
            self.assertIn("runtime_overrides", snap.sources)

    def test_failed_reload_preserves_previous_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            main_file = cfg_dir / "config.toml"
            main_file.write_text('schema_version = 1\n[application]\ndebug = true\n', encoding="utf-8")
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)
            snap1 = mgr.load()
            self.assertTrue(snap1.config.application.debug)

            main_file.write_text("invalid = [toml", encoding="utf-8")
            with self.assertRaises(ConfigurationParseError):
                mgr.reload()
            self.assertTrue(mgr.get_config().application.debug)

    def test_init_config_non_destructive_and_force_backup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / "config"
            cfg_dir.mkdir()
            (cfg_dir / "config.example.toml").write_text("schema_version = 1\n", encoding="utf-8")
            mgr = ConfigurationManager(Path(tmp), profile_resolver=_fixed_resolver)

            target, created, backup = mgr.init_config(force=False)
            self.assertTrue(created)
            self.assertIsNone(backup)
            self.assertTrue(target.is_file())

            # Second call without force must not overwrite
            target.write_text("schema_version = 1\n# custom\n", encoding="utf-8")
            _, created2, _ = mgr.init_config(force=False)
            self.assertFalse(created2)
            self.assertIn("# custom", target.read_text(encoding="utf-8"))

            # Force creates backup
            _, created3, backup3 = mgr.init_config(force=True)
            self.assertTrue(created3)
            self.assertIsNotNone(backup3)
            self.assertTrue(backup3.is_file())


if __name__ == "__main__":
    unittest.main()
