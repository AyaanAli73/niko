"""Tests for Part 8.5 verification privacy locks & screen_verification health check."""

from __future__ import annotations

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.core.health import run_health_check


def test_verification_privacy_defaults_locked_and_health_present() -> None:
    cfg = ConfigurationManager().load().config
    assert cfg.screen.verification.maximum_mutation_retries == 0
    assert cfg.screen.verification.privacy.allow_automatic_screenshot_escalation is False
    assert cfg.screen.verification.privacy.inspect_new_private_content is False
    assert cfg.screen.verification.privacy.persist_raw_observations is False
    assert cfg.screen.verification.privacy.log_raw_screen_text is False
    assert cfg.screen.verification.privacy.allow_model_generated_predicates is False
    assert cfg.screen.limitations.allow_unsafe_coordinate_fallback is False
    assert cfg.screen.evaluation.save_screenshots is False

    report = run_health_check()
    ids = {c.identifier: c for c in report.components}
    assert "screen_verification" in ids
    assert ids["screen_verification"].verified is True
