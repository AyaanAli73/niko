"""Read-only diagnostics for Part 8.1 UIA screen observation (never observes foreground)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.vision.visual.capture_backend import probe_capture_dependencies
from jarvis_lite.vision.visual.tesseract_assets import (
    probe_tesseract_runtime,
    verify_tessdata_assets,
)
from jarvis_lite.vision.windows.uia_backend import probe_uia_availability


def collect_vision_diagnostics(*, config: JarvisConfig) -> dict[str, Any]:
    uia_ok, uia_note = probe_uia_availability()
    cap_ok, cap_note = probe_capture_dependencies()
    tess_runtime = probe_tesseract_runtime(config)
    tess_assets = verify_tessdata_assets(config, language_mode=config.screen.ocr.language)
    scr = config.screen
    return {
        "enabled": scr.enabled,
        "backend": scr.backend,
        "observation_only": scr.observation_only,
        "uia_enabled": scr.uia.enabled,
        "uia_available": uia_ok,
        "uia_note": uia_note,
        "limits": {
            "tree_view": scr.uia.tree_view,
            "max_depth": scr.uia.max_depth,
            "max_elements": scr.uia.max_elements,
            "max_children_per_node": scr.uia.max_children_per_node,
            "max_property_calls": scr.uia.max_property_calls,
            "observation_timeout_seconds": scr.uia.observation_timeout_seconds,
            "max_response_bytes": scr.uia.max_response_bytes,
            "observation_ttl_seconds": scr.uia.observation_ttl_seconds,
        },
        "privacy_locks": {
            "require_explicit_observation_request": scr.privacy.require_explicit_observation_request,
            "foreground_only": scr.privacy.foreground_only,
            "reject_protected_windows": scr.privacy.reject_protected_windows,
            "exclude_password_fields": scr.privacy.exclude_password_fields,
            "read_editable_values": scr.privacy.read_editable_values,
            "read_document_text": scr.privacy.read_document_text,
            "persist_raw_tree": scr.privacy.persist_raw_tree,
            "log_control_contents": scr.privacy.log_control_contents,
            "allow_model_direct_observation": scr.privacy.allow_model_direct_observation,
        },
        "execution_locks": {
            "enable_semantic_clicking": scr.execution.enable_semantic_clicking,
            "enable_uia_invoke": scr.execution.enable_uia_invoke,
            "enable_uia_set_value": scr.execution.enable_uia_set_value,
        },
        "browser_observation": {
            "enabled": scr.enabled and scr.browser.enabled,
            "browser_flag": scr.browser.enabled,
            "observation_only": scr.browser.observation_only,
            "managed_session_only": scr.browser.managed_session_only,
            "main_frame_only": scr.browser.main_frame_only,
            "limits": {
                "max_dom_depth": scr.browser.max_dom_depth,
                "max_visited_nodes": scr.browser.max_visited_nodes,
                "max_elements": scr.browser.max_elements,
                "max_headings": scr.browser.max_headings,
                "max_links": scr.browser.max_links,
                "max_response_bytes": scr.browser.max_response_bytes,
                "observation_timeout_seconds": scr.browser.observation_timeout_seconds,
                "observation_ttl_seconds": scr.browser.observation_ttl_seconds,
            },
            "privacy_locks": {
                "read_form_values": scr.browser.privacy.read_form_values,
                "read_editable_content": scr.browser.privacy.read_editable_content,
                "read_hidden_fields": scr.browser.privacy.read_hidden_fields,
                "read_browser_storage": scr.browser.privacy.read_browser_storage,
                "allow_cross_origin_frames": scr.browser.privacy.allow_cross_origin_frames,
                "sanitize_urls": scr.browser.privacy.sanitize_urls,
                "persist_page_content": scr.browser.privacy.persist_page_content,
                "log_raw_page_text": scr.browser.privacy.log_raw_page_text,
                "allow_model_direct_observation": scr.browser.privacy.allow_model_direct_observation,
            },
            "execution_locks": {
                "enable_semantic_clicking": scr.browser.execution.enable_semantic_clicking,
                "allow_arbitrary_javascript": scr.browser.execution.allow_arbitrary_javascript,
                "allow_model_generated_selectors": scr.browser.execution.allow_model_generated_selectors,
            },
        },
        "capture": {
            "enabled": scr.enabled and scr.capture.enabled,
            "capture_flag": scr.capture.enabled,
            "backend": scr.capture.backend,
            "dependencies_available": cap_ok,
            "dependency_note": cap_note,
            "foreground_only": scr.capture.foreground_only,
            "allow_full_desktop": scr.capture.allow_full_desktop,
            "allow_background_capture": scr.capture.allow_background_capture,
            "continuous_capture": scr.capture.continuous_capture,
            "save_screenshots": scr.capture.save_screenshots,
            "max_capture_pixels": scr.capture.max_capture_pixels,
            "max_raw_image_bytes": scr.capture.max_raw_image_bytes,
        },
        "ocr": {
            "enabled": scr.enabled and scr.ocr.enabled,
            "ocr_flag": scr.ocr.enabled,
            "provider": scr.ocr.provider,
            "language": scr.ocr.language,
            "runtime": tess_runtime,
            "assets": tess_assets,
            "automatic_downloads": scr.ocr.automatic_downloads,
            "use_gpu": scr.ocr.use_gpu,
            "privacy_locks": {
                "reject_protected_windows": scr.ocr.privacy.reject_protected_windows,
                "save_processed_images": scr.ocr.privacy.save_processed_images,
                "save_raw_ocr_output": scr.ocr.privacy.save_raw_ocr_output,
                "allow_temporary_image_files": scr.ocr.privacy.allow_temporary_image_files,
                "allow_model_direct_observation": scr.ocr.privacy.allow_model_direct_observation,
                "allow_cloud_ocr": scr.ocr.privacy.allow_cloud_ocr,
            },
        },
        "targeting": {
            "enabled": scr.enabled and scr.targeting.enabled,
            "targeting_flag": scr.targeting.enabled,
            "prefer_semantic_targets": scr.targeting.prefer_semantic_targets,
            "deterministic_matching": scr.targeting.deterministic_matching,
            "allow_multilingual_aliases": scr.targeting.allow_multilingual_aliases,
            "allow_fuzzy_execution": scr.targeting.allow_fuzzy_execution,
            "allow_ocr_only_execution": scr.targeting.allow_ocr_only_execution,
            "allow_coordinate_fallback": scr.targeting.allow_coordinate_fallback,
            "selection_ttl_seconds": scr.targeting.selection_ttl_seconds,
            "max_candidates": scr.targeting.max_candidates,
            "max_clarification_candidates": scr.targeting.max_clarification_candidates,
            "execution_mode": scr.execution.execution_mode,
            "enable_semantic_clicking": scr.execution.enable_semantic_clicking,
            "enable_uia_invoke": scr.execution.enable_uia_invoke,
            "max_mutation_retries": scr.execution.max_mutation_retries,
            "verify_after_action": scr.execution.verify_after_action,
            "privacy_locks": {
                "reject_protected_targets": scr.targeting.privacy.reject_protected_targets,
                "reject_unknown_sensitive_scope": scr.targeting.privacy.reject_unknown_sensitive_scope,
                "reject_unapproved_background_targets": scr.targeting.privacy.reject_unapproved_background_targets,
                "persist_target_snapshots": scr.targeting.privacy.persist_target_snapshots,
                "log_raw_screen_contents": scr.targeting.privacy.log_raw_screen_contents,
            },
        },
        "verification": {
            "enabled": scr.enabled and scr.verification.enabled,
            "verification_flag": scr.verification.enabled,
            "require_expected_postcondition": scr.verification.require_expected_postcondition,
            "refresh_after_action": scr.verification.refresh_after_action,
            "verification_timeout_seconds": scr.verification.verification_timeout_seconds,
            "maximum_verification_timeout_seconds": scr.verification.maximum_verification_timeout_seconds,
            "maximum_observation_attempts": scr.verification.maximum_observation_attempts,
            "maximum_mutation_retries": scr.verification.maximum_mutation_retries,
            "privacy_locks": {
                "allow_automatic_screenshot_escalation": scr.verification.privacy.allow_automatic_screenshot_escalation,
                "inspect_new_private_content": scr.verification.privacy.inspect_new_private_content,
                "persist_raw_observations": scr.verification.privacy.persist_raw_observations,
                "log_raw_screen_text": scr.verification.privacy.log_raw_screen_text,
                "allow_model_generated_predicates": scr.verification.privacy.allow_model_generated_predicates,
            },
        },
        "limitations": {
            "reject_secure_desktops": scr.limitations.reject_secure_desktops,
            "reject_protected_interfaces": scr.limitations.reject_protected_interfaces,
            "reject_unverified_custom_controls": scr.limitations.reject_unverified_custom_controls,
            "allow_unsafe_coordinate_fallback": scr.limitations.allow_unsafe_coordinate_fallback,
            "allow_manual_takeover": scr.limitations.allow_manual_takeover,
        },
    }
