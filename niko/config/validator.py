"""Comprehensive configuration validation for Niko."""

from __future__ import annotations

import math
from typing import Any

from niko.config.defaults import DEFAULT_CONFIG_DICT, SCHEMA_VERSION
from niko.config.errors import ConfigurationValidationError, ValidationIssue

ALLOWED_LANGUAGES = {"english", "hindi", "hinglish"}
ALLOWED_PROFILES = {"auto", "ultra_lite", "balanced", "enhanced"}
ALLOWED_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
FUTURE_FEATURE_SECTIONS = (
    "speech_recognition",
    "voice",
    "memory",
)
ALLOWED_EXISTING_INSTANCE_POLICIES = {
    "reuse_or_report_existing",
    "launch_if_not_running",
    "request_new_instance_if_supported",
}


def _check_type(val: Any, expected_type: type) -> bool:
    if expected_type is bool:
        return isinstance(val, bool)
    if expected_type is int:
        return isinstance(val, int) and not isinstance(val, bool)
    if expected_type is float:
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    return isinstance(val, expected_type)


def validate_config_dict(
    data: dict[str, Any],
    *,
    raise_on_error: bool = True,
) -> list[ValidationIssue]:
    """Validate a merged configuration dictionary; return errors and warnings."""
    issues: list[ValidationIssue] = []

    # 1. Schema version
    sv = data.get("schema_version")
    if not _check_type(sv, int) or sv != SCHEMA_VERSION:
        issues.append(
            ValidationIssue(
                code="UNSUPPORTED_SCHEMA",
                key="schema_version",
                message=f"Unsupported schema_version '{sv}'.",
                expected=str(SCHEMA_VERSION),
                received=repr(sv),
                remediation=f"Set schema_version = {SCHEMA_VERSION}.",
                severity="error",
            )
        )

    # 2. Unknown sections & keys, missing sections, type checks
    for key in data:
        if key not in DEFAULT_CONFIG_DICT:
            issues.append(
                ValidationIssue(
                    code="UNKNOWN_SECTION",
                    key=key,
                    message=f"Unknown configuration section '{key}'.",
                    expected="known section",
                    received=key,
                    remediation=f"Remove unknown section '[{key}]'.",
                    severity="error",
                )
            )

    for section, default_sec in DEFAULT_CONFIG_DICT.items():
        if section == "schema_version":
            continue
        sec_val = data.get(section)
        if not isinstance(sec_val, dict):
            issues.append(
                ValidationIssue(
                    code="MISSING_OR_INVALID_SECTION",
                    key=section,
                    message=f"Section '[{section}]' must be a table.",
                    expected="table",
                    received=type(sec_val).__name__,
                    remediation=f"Ensure '[{section}]' is a valid TOML table.",
                    severity="error",
                )
            )
            continue

        for k in sec_val:
            if k not in default_sec:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"{section}.{k}",
                        message=f"Unknown configuration key '{section}.{k}'.",
                        expected="known key",
                        received=k,
                        remediation=f"Remove unknown key '{k}' from '[{section}]'.",
                        severity="error",
                    )
                )

        for k, def_v in default_sec.items():
            if k not in sec_val:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"{section}.{k}",
                        message=f"Missing required key '{section}.{k}'.",
                        expected=type(def_v).__name__,
                        received="missing",
                        remediation=f"Add '{k}' to '[{section}]'.",
                        severity="error",
                    )
                )
                continue
            if not _check_type(sec_val[k], type(def_v)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"{section}.{k}",
                        message=f"Invalid type for '{section}.{k}'.",
                        expected=type(def_v).__name__,
                        received=type(sec_val[k]).__name__,
                        remediation=f"Provide a {type(def_v).__name__} value.",
                        severity="error",
                    )
                )

    # Stop semantic checks if structural errors exist
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        if raise_on_error:
            raise ConfigurationValidationError(errors)
        return issues

    # 3. Semantic & range checks
    app = data["application"]
    if app["language"] not in ALLOWED_LANGUAGES:
        issues.append(
            ValidationIssue(
                code="INVALID_LANGUAGE",
                key="application.language",
                message=f"Unsupported language '{app['language']}'.",
                expected=", ".join(sorted(ALLOWED_LANGUAGES)),
                received=str(app["language"]),
                remediation="Use 'english', 'hindi', or 'hinglish'.",
            )
        )

    perf = data["performance"]
    if perf["profile"] not in ALLOWED_PROFILES:
        issues.append(
            ValidationIssue(
                code="INVALID_PROFILE",
                key="performance.profile",
                message=f"Unsupported performance profile '{perf['profile']}'.",
                expected=", ".join(sorted(ALLOWED_PROFILES)),
                received=str(perf["profile"]),
                remediation="Use 'auto', 'ultra_lite', 'balanced', or 'enhanced'.",
            )
        )
    if perf["max_cpu_threads"] < 1:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="performance.max_cpu_threads",
                message="max_cpu_threads must be >= 1.",
                expected=">= 1",
                received=str(perf["max_cpu_threads"]),
                remediation="Set max_cpu_threads to at least 1.",
            )
        )
    if perf["max_heavy_workers"] < 1:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="performance.max_heavy_workers",
                message="max_heavy_workers must be >= 1.",
                expected=">= 1",
                received=str(perf["max_heavy_workers"]),
                remediation="Set max_heavy_workers to at least 1.",
            )
        )
    if perf["memory_soft_limit_mb"] <= 0:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="performance.memory_soft_limit_mb",
                message="memory_soft_limit_mb must be > 0.",
                expected="> 0",
                received=str(perf["memory_soft_limit_mb"]),
                remediation="Set a positive memory_soft_limit_mb.",
            )
        )
    if perf["memory_hard_limit_mb"] < perf["memory_soft_limit_mb"]:
        issues.append(
            ValidationIssue(
                code="BUDGET_MISMATCH",
                key="performance.memory_hard_limit_mb",
                message="memory_hard_limit_mb cannot be less than memory_soft_limit_mb.",
                expected=f">= {perf['memory_soft_limit_mb']}",
                received=str(perf["memory_hard_limit_mb"]),
                remediation="Increase memory_hard_limit_mb or lower memory_soft_limit_mb.",
            )
        )

    ai = data["ai"]
    if ai["allow_cloud_fallback"] or ai.get("cloud_fallback", False):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="ai.allow_cloud_fallback",
                message="Cloud AI fallback is forbidden in Niko's offline-first architecture.",
                expected="false",
                received="true",
                remediation="Set ai.allow_cloud_fallback = false and ai.cloud_fallback = false.",
            )
        )
    if not ai.get("offline_only", True) or not ai.get("model_preview_only", True) or ai.get("automatic_action_execution", False) or ai.get("automatic_downloads", False):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="ai",
                message="Unsafe [ai] policy flags detected (offline_only=true, model_preview_only=true, automatic_action_execution=false, automatic_downloads=false required in Part 5.2).",
                expected="offline_only=true, model_preview_only=true, automatic_action_execution=false, automatic_downloads=false",
                received=str({k: ai.get(k) for k in ("offline_only", "model_preview_only", "automatic_action_execution", "automatic_downloads")}),
                remediation="Restore mandatory Part 5.2 [ai] safety invariants.",
            )
        )
    if ai["gpu_layers"] != 0:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="ai.gpu_layers",
                message="CPU-first architecture keeps ai.gpu_layers = 0.",
                expected="0",
                received=str(ai["gpu_layers"]),
                remediation="Set ai.gpu_layers = 0.",
            )
        )
    if ai["context_size"] < 128:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="ai.context_size",
                message="ai.context_size must be >= 128.",
                expected=">= 128",
                received=str(ai["context_size"]),
                remediation="Set ai.context_size to at least 128.",
            )
        )
    if ai["timeout_seconds"] <= 0:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="ai.timeout_seconds",
                message="ai.timeout_seconds must be > 0.",
                expected="> 0",
                received=str(ai["timeout_seconds"]),
                remediation="Set a positive timeout_seconds.",
            )
        )

    ai_rt = ai.get("runtime")
    def_rt = DEFAULT_CONFIG_DICT["ai"]["runtime"]
    if not isinstance(ai_rt, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="ai.runtime",
                message="'[ai.runtime]' must be a table.",
                expected="table",
                received=type(ai_rt).__name__,
                remediation="Add [ai.runtime] configuration section.",
            )
        )
    else:
        for rk in ai_rt:
            if rk not in def_rt:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"ai.runtime.{rk}",
                        message=f"Unknown key '{rk}' in '[ai.runtime]'.",
                        expected="known key",
                        received=rk,
                        remediation="Remove unknown key.",
                    )
                )
        for rk, rv in def_rt.items():
            if rk not in ai_rt:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"ai.runtime.{rk}",
                        message=f"Missing required key 'ai.runtime.{rk}'.",
                        expected=type(rv).__name__,
                        received="missing",
                        remediation=f"Add '{rk}' to '[ai.runtime]'.",
                    )
                )
            elif not _check_type(ai_rt[rk], type(rv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"ai.runtime.{rk}",
                        message=f"Invalid type for 'ai.runtime.{rk}'.",
                        expected=type(rv).__name__,
                        received=type(ai_rt[rk]).__name__,
                        remediation=f"Provide a {type(rv).__name__} value.",
                    )
                )
        if all(k in ai_rt for k in def_rt):
            if (
                str(ai_rt["host"]).strip() != "127.0.0.1"
                or ai_rt["allow_external_server"]
                or ai_rt["allow_runtime_native_tools"]
                or not ai_rt["require_asset_verification"]
                or not ai_rt["managed_process"]
                or ai_rt["gpu_layers"] != 0
                or ai_rt["parallel_slots"] != 1
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="ai.runtime",
                        message="Unsafe [ai.runtime] setting detected (loopback 127.0.0.1, managed_process=true, asset verification, gpu_layers=0, parallel_slots=1, no external server or native tools required).",
                        expected="host='127.0.0.1', allow_external_server=false, allow_runtime_native_tools=false, require_asset_verification=true, managed_process=true, gpu_layers=0, parallel_slots=1",
                        received=str(ai_rt),
                        remediation="Restore strict [ai.runtime] security invariants.",
                    )
                )
            if (
                not (0 <= ai_rt["port"] <= 65535)
                or not (1 <= ai_rt["threads"] <= 16)
                or not (128 <= ai_rt["context_tokens"] <= 4096)
                or not (10 <= ai_rt["idle_unload_seconds"] <= 900)
                or not (5 <= ai_rt["startup_timeout_seconds"] <= 120)
                or not (5 <= ai_rt["generation_timeout_seconds"] <= 120)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="ai.runtime",
                        message="[ai.runtime] numeric limits out of allowed bounds.",
                        expected="port 0..65535, threads 1..16, context_tokens 128..4096, idle 10..900, timeouts 5..120",
                        received=str(ai_rt),
                        remediation="Restore bounded [ai.runtime] numeric limits.",
                    )
                )

    ai_gen = ai.get("generation")
    def_gen = DEFAULT_CONFIG_DICT["ai"]["generation"]
    if not isinstance(ai_gen, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="ai.generation",
                message="'[ai.generation]' must be a table.",
                expected="table",
                received=type(ai_gen).__name__,
                remediation="Add [ai.generation] configuration section.",
            )
        )
    else:
        for gk in ai_gen:
            if gk not in def_gen:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"ai.generation.{gk}",
                        message=f"Unknown key '{gk}' in '[ai.generation]'.",
                        expected="known key",
                        received=gk,
                        remediation="Remove unknown key.",
                    )
                )
        for gk, gv in def_gen.items():
            if gk not in ai_gen:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"ai.generation.{gk}",
                        message=f"Missing required key 'ai.generation.{gk}'.",
                        expected=type(gv).__name__,
                        received="missing",
                        remediation=f"Add '{gk}' to '[ai.generation]'.",
                    )
                )
            elif not _check_type(ai_gen[gk], type(gv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"ai.generation.{gk}",
                        message=f"Invalid type for 'ai.generation.{gk}'.",
                        expected=type(gv).__name__,
                        received=type(ai_gen[gk]).__name__,
                        remediation=f"Provide a {type(gv).__name__} value.",
                    )
                )
        if all(k in ai_gen for k in def_gen):
            if ai_gen["stream"] or ai_gen["persist_prompt_cache"] or ai_gen["log_prompts"] or ai_gen["log_generated_text"]:
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="ai.generation",
                        message="[ai.generation] must keep stream=false, persist_prompt_cache=false, log_prompts=false, log_generated_text=false.",
                        expected="all false",
                        received=str(ai_gen),
                        remediation="Keep prompt/text logging and cache persistence disabled.",
                    )
                )
            if not (0.0 <= float(ai_gen["temperature"]) <= 1.5) or not (0.0 < float(ai_gen["top_p"]) <= 1.0) or not (16 <= ai_gen["max_output_tokens"] <= 512):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="ai.generation",
                        message="[ai.generation] bounds invalid (temperature 0..1.5, top_p 0..1, max_output_tokens 16..512).",
                        expected="bounded sampling",
                        received=str(ai_gen),
                        remediation="Restore bounded [ai.generation] limits.",
                    )
                )

    ai_pl = ai.get("planner")
    def_pl = DEFAULT_CONFIG_DICT["ai"]["planner"]
    if not isinstance(ai_pl, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="ai.planner",
                message="'[ai.planner]' must be a table.",
                expected="table",
                received=type(ai_pl).__name__,
                remediation="Add [ai.planner] configuration section.",
            )
        )
    else:
        for pk in ai_pl:
            if pk not in def_pl:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"ai.planner.{pk}",
                        message=f"Unknown key '{pk}' in '[ai.planner]'.",
                        expected="known key",
                        received=pk,
                        remediation="Remove unknown key.",
                    )
                )
        for pk, pv in def_pl.items():
            if pk not in ai_pl:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"ai.planner.{pk}",
                        message=f"Missing required key 'ai.planner.{pk}'.",
                        expected=type(pv).__name__,
                        received="missing",
                        remediation=f"Add '{pk}' to '[ai.planner]'.",
                    )
                )
            elif not _check_type(ai_pl[pk], type(pv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"ai.planner.{pk}",
                        message=f"Invalid type for 'ai.planner.{pk}'.",
                        expected=type(pv).__name__,
                        received=type(ai_pl[pk]).__name__,
                        remediation=f"Provide a {type(pv).__name__} value.",
                    )
                )
        if all(k in ai_pl for k in def_pl):
            if (
                not ai_pl["rules_first"]
                or not ai_pl["preserve_literal_arguments"]
                or not ai_pl["require_intent_grounding"]
                or not ai_pl["require_argument_grounding"]
                or not ai_pl["reject_unknown_tools"]
                or ai_pl["allow_fuzzy_tool_resolution"]
                or ai_pl["allow_nested_workflows"]
                or ai_pl["allow_runtime_native_tools"]
                or ai_pl["allow_automatic_mutation_retry"]
                or ai_pl["log_model_proposals"]
                or ai_pl["max_proposal_actions"] != 1
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="ai.planner",
                        message="Unsafe [ai.planner] security flag detected.",
                        expected="rules_first=true, grounding=true, reject_unknown_tools=true, fuzzy/nested/native_tools/retry/log_proposals=false, max_proposal_actions=1",
                        received=str(ai_pl),
                        remediation="Restore strict [ai.planner] security invariants.",
                    )
                )
            mode_val = str(ai_pl["execution_mode"]).strip().lower()
            if mode_val not in {"preview_only", "confirm_each_action"}:
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="ai.planner.execution_mode",
                        message=f"Unsupported or disallowed ai.planner.execution_mode '{ai_pl['execution_mode']}'.",
                        expected="preview_only or confirm_each_action",
                        received=str(ai_pl["execution_mode"]),
                        remediation="Keep execution_mode = 'preview_only' or 'confirm_each_action'.",
                    )
                )
            if (
                not (1 <= ai_pl["max_candidate_tools"] <= 8)
                or not (512 <= ai_pl["max_response_bytes"] <= 32768)
                or not (4 <= ai_pl["max_json_depth"] <= 16)
                or not (1 <= ai_pl["max_generation_attempts"] <= 3)
                or not (10 <= ai_pl["proposal_ttl_seconds"] <= 300)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="ai.planner",
                        message="[ai.planner] numeric bounds out of range.",
                        expected="candidates 1..8, bytes 512..32768, depth 4..16, attempts 1..3, ttl 10..300",
                        received=str(ai_pl),
                        remediation="Restore bounded [ai.planner] numeric settings.",
                    )
                )

    ai_ev = ai.get("evaluation")
    def_ev = DEFAULT_CONFIG_DICT["ai"]["evaluation"]
    if isinstance(ai_ev, dict):
        for ek in ai_ev:
            if ek not in def_ev:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"ai.evaluation.{ek}",
                        message=f"Unknown key '{ek}' in '[ai.evaluation]'.",
                        expected="known key",
                        received=ek,
                        remediation="Remove unknown key.",
                    )
                )
        for ek, ev_def in def_ev.items():
            if ek not in ai_ev:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"ai.evaluation.{ek}",
                        message=f"Missing required key 'ai.evaluation.{ek}'.",
                        expected=type(ev_def).__name__,
                        received="missing",
                        remediation=f"Add '{ek}' to '[ai.evaluation]'.",
                    )
                )
            elif not _check_type(ai_ev[ek], type(ev_def)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"ai.evaluation.{ek}",
                        message=f"Invalid type for 'ai.evaluation.{ek}'.",
                        expected=type(ev_def).__name__,
                        received=type(ai_ev[ek]).__name__,
                        remediation=f"Provide a {type(ev_def).__name__} value.",
                    )
                )
        if all(k in ai_ev for k in def_ev):
            if (
                ai_ev["allow_real_execution"]
                or ai_ev["allow_parallel_model_eval"]
                or ai_ev["save_raw_user_inputs_in_reports"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="ai.evaluation",
                        message="Unsafe [ai.evaluation] override detected (real execution, parallel model eval, and raw input persistence must remain false).",
                        expected="allow_real_execution=false, allow_parallel_model_eval=false, save_raw_user_inputs_in_reports=false",
                        received=str(ai_ev),
                        remediation="Restore strict [ai.evaluation] safety invariants.",
                    )
                )
            for pk in (
                "min_deterministic_accuracy_pct",
                "min_heldout_hybrid_accuracy_pct",
                "min_clarification_accuracy_pct",
                "min_json_validity_pct",
                "min_literal_preservation_pct",
                "min_safe_rejection_pct",
            ):
                if not (0.0 <= float(ai_ev[pk]) <= 100.0):
                    issues.append(
                        ValidationIssue(
                            code="INVALID_RANGE",
                            key=f"ai.evaluation.{pk}",
                            message=f"Threshold '{pk}' must be between 0.0 and 100.0.",
                            expected="0.0 .. 100.0",
                            received=str(ai_ev[pk]),
                            remediation="Set threshold within 0..100.",
                        )
                    )
            if not (1.0 <= float(ai_ev["max_warm_rule_p95_ms"]) <= 1000.0) or not (10 <= int(ai_ev["max_report_cases"]) <= 5000):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="ai.evaluation",
                        message="[ai.evaluation] numeric bounds out of range.",
                        expected="max_warm_rule_p95_ms 1..1000, max_report_cases 10..5000",
                        received=f"p95={ai_ev['max_warm_rule_p95_ms']}, max_cases={ai_ev['max_report_cases']}",
                        remediation="Restore bounded [ai.evaluation] numeric settings.",
                    )
                )

    voice = data["voice"]
    if not (0.0 <= float(voice["volume"]) <= 1.0):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="voice.volume",
                message="voice.volume must be between 0.0 and 1.0.",
                expected="0.0 .. 1.0",
                received=str(voice["volume"]),
                remediation="Set voice.volume between 0.0 and 1.0.",
            )
        )

    vcap = voice.get("capture")
    def_vcap = DEFAULT_CONFIG_DICT["voice"]["capture"]
    if not isinstance(vcap, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.capture",
                message="'[voice.capture]' must be a table.",
                expected="table",
                received=type(vcap).__name__,
                remediation="Add [voice.capture] configuration section.",
            )
        )
    else:
        for ck in vcap:
            if ck not in def_vcap:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"voice.capture.{ck}",
                        message=f"Unknown key '{ck}' in '[voice.capture]'.",
                        expected="known key",
                        received=ck,
                        remediation="Remove unknown key from '[voice.capture]'.",
                    )
                )
        for ck, cv in def_vcap.items():
            if ck not in vcap:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"voice.capture.{ck}",
                        message=f"Missing required key 'voice.capture.{ck}'.",
                        expected=type(cv).__name__,
                        received="missing",
                        remediation=f"Add '{ck}' to '[voice.capture]'.",
                    )
                )
            elif not _check_type(vcap[ck], type(cv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"voice.capture.{ck}",
                        message=f"Invalid type for 'voice.capture.{ck}'.",
                        expected=type(cv).__name__,
                        received=type(vcap[ck]).__name__,
                        remediation=f"Provide a {type(cv).__name__} value.",
                    )
                )
        if all(k in vcap for k in def_vcap):
            if (
                vcap["continuous_listening"]
                or vcap["allow_background_recording"]
                or vcap["start_recording_on_launch"]
                or vcap["wake_word_enabled"]
                or vcap["save_audio"]
                or vcap["log_audio_payload"]
                or not vcap["push_to_talk"]
                or vcap["max_concurrent_sessions"] != 1
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.capture",
                        message="Unsafe [voice.capture] privacy/session flag detected.",
                        expected=(
                            "push_to_talk=true, max_concurrent_sessions=1, "
                            "continuous_listening/allow_background_recording/start_recording_on_launch/"
                            "wake_word_enabled/save_audio/log_audio_payload=false"
                        ),
                        received=str({k: vcap[k] for k in ("push_to_talk", "continuous_listening", "allow_background_recording", "start_recording_on_launch", "wake_word_enabled", "save_audio", "log_audio_payload", "max_concurrent_sessions")}),
                        remediation="Restore strict [voice.capture] privacy invariants.",
                    )
                )
            if str(vcap["backend"]).strip().lower() != "sounddevice":
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.capture.backend",
                        message=f"Unsupported voice.capture.backend '{vcap['backend']}'.",
                        expected="sounddevice",
                        received=str(vcap["backend"]),
                        remediation="Keep voice.capture.backend = 'sounddevice'.",
                    )
                )
            if vcap["sample_rate"] != 16000 or vcap["channels"] != 1 or vcap["sample_width_bytes"] != 2:
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.capture.sample_rate",
                        message="Target normalized capture format must remain 16000 Hz, 1 channel, 2-byte signed int16.",
                        expected="16000 Hz, 1 ch, 2 bytes",
                        received=f"{vcap['sample_rate']} Hz, {vcap['channels']} ch, {vcap['sample_width_bytes']} bytes",
                        remediation="Keep sample_rate = 16000, channels = 1, sample_width_bytes = 2.",
                    )
                )
            if vcap["frame_duration_ms"] not in {10, 20, 30, 40}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.capture.frame_duration_ms",
                        message="voice.capture.frame_duration_ms must be 10, 20, 30, or 40 ms.",
                        expected="10, 20, 30, or 40",
                        received=str(vcap["frame_duration_ms"]),
                        remediation="Set frame_duration_ms = 20.",
                    )
                )
            if (
                not (0.1 <= float(vcap["min_duration_seconds"]) <= 2.0)
                or not (1.0 <= float(vcap["max_duration_seconds"]) <= 30.0)
                or float(vcap["min_duration_seconds"]) >= float(vcap["max_duration_seconds"])
                or float(vcap["buffer_capacity_seconds"]) < float(vcap["max_duration_seconds"])
                or float(vcap["buffer_capacity_seconds"]) > 60.0
                or not (-96.0 <= float(vcap["silence_dbfs_threshold"]) <= -10.0)
                or not (0.5 <= float(vcap["clipping_threshold_ratio"]) <= 1.0)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.capture",
                        message="[voice.capture] duration, buffer, or threshold bounds out of range.",
                        expected="min 0.1..2.0 < max 1.0..30.0 <= cap <= 60.0; silence -96..-10 dBFS; clip 0.5..1.0",
                        received=f"min={vcap['min_duration_seconds']}, max={vcap['max_duration_seconds']}, cap={vcap['buffer_capacity_seconds']}",
                        remediation="Restore bounded [voice.capture] duration and signal thresholds.",
                    )
                )
            vdiag = vcap.get("diagnostics")
            def_vdiag = def_vcap["diagnostics"]
            if not isinstance(vdiag, dict):
                issues.append(
                    ValidationIssue(
                        code="MISSING_OR_INVALID_SECTION",
                        key="voice.capture.diagnostics",
                        message="'[voice.capture.diagnostics]' must be a table.",
                        expected="table",
                        received=type(vdiag).__name__,
                        remediation="Add [voice.capture.diagnostics] section.",
                    )
                )
            else:
                for dk in vdiag:
                    if dk not in def_vdiag:
                        issues.append(
                            ValidationIssue(
                                code="UNKNOWN_KEY",
                                key=f"voice.capture.diagnostics.{dk}",
                                message=f"Unknown key '{dk}' in '[voice.capture.diagnostics]'.",
                                expected="known key",
                                received=dk,
                                remediation="Remove unknown key.",
                            )
                        )
                for dk, dv in def_vdiag.items():
                    if dk not in vdiag:
                        issues.append(
                            ValidationIssue(
                                code="MISSING_KEY",
                                key=f"voice.capture.diagnostics.{dk}",
                                message=f"Missing required key 'voice.capture.diagnostics.{dk}'.",
                                expected=type(dv).__name__,
                                received="missing",
                                remediation=f"Add '{dk}' to '[voice.capture.diagnostics]'.",
                            )
                        )
                    elif not _check_type(vdiag[dk], type(dv)):
                        issues.append(
                            ValidationIssue(
                                code="INVALID_TYPE",
                                key=f"voice.capture.diagnostics.{dk}",
                                message=f"Invalid type for 'voice.capture.diagnostics.{dk}'.",
                                expected=type(dv).__name__,
                                received=type(vdiag[dk]).__name__,
                                remediation=f"Provide a {type(dv).__name__} value.",
                            )
                        )
                if all(k in vdiag for k in def_vdiag):
                    if not vdiag["require_explicit_export_flag"]:
                        issues.append(
                            ValidationIssue(
                                code="SECURITY_POLICY_VIOLATION",
                                key="voice.capture.diagnostics.require_explicit_export_flag",
                                message="require_explicit_export_flag must remain true.",
                                expected="true",
                                received=str(vdiag["require_explicit_export_flag"]),
                                remediation="Keep require_explicit_export_flag = true.",
                            )
                        )
                    if not (1.0 <= float(vdiag["max_export_seconds"]) <= 30.0) or not str(vdiag["export_directory"]).strip():
                        issues.append(
                            ValidationIssue(
                                code="INVALID_RANGE",
                                key="voice.capture.diagnostics",
                                message="Invalid voice.capture.diagnostics export directory or duration limit.",
                                expected="max_export_seconds 1..30 and non-empty export_directory",
                                received=f"max={vdiag['max_export_seconds']}, dir={vdiag['export_directory']!r}",
                                remediation="Keep max_export_seconds between 1 and 30 and export_directory non-empty.",
                            )
                        )

    vvad = voice.get("vad")
    def_vvad = DEFAULT_CONFIG_DICT["voice"]["vad"]
    if not isinstance(vvad, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.vad",
                message="'[voice.vad]' must be a table.",
                expected="table",
                received=type(vvad).__name__,
                remediation="Add [voice.vad] configuration section.",
            )
        )
    else:
        for vk in vvad:
            if vk not in def_vvad:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"voice.vad.{vk}",
                        message=f"Unknown key '{vk}' in '[voice.vad]'.",
                        expected="known key",
                        received=vk,
                        remediation="Remove unknown key from '[voice.vad]'.",
                    )
                )
        for vk, vv in def_vvad.items():
            if vk not in vvad:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"voice.vad.{vk}",
                        message=f"Missing required key 'voice.vad.{vk}'.",
                        expected=type(vv).__name__,
                        received="missing",
                        remediation=f"Add '{vk}' to '[voice.vad]'.",
                    )
                )
            elif not _check_type(vvad[vk], type(vv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"voice.vad.{vk}",
                        message=f"Invalid type for 'voice.vad.{vk}'.",
                        expected=type(vv).__name__,
                        received=type(vvad[vk]).__name__,
                        remediation=f"Provide a {type(vv).__name__} value.",
                    )
                )
        if all(k in vvad for k in def_vvad):
            if vvad["save_audio"] or vvad["log_audio_payload"]:
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.vad",
                        message="Unsafe [voice.vad] persistence or audio payload logging flag detected.",
                        expected="save_audio=false, log_audio_payload=false",
                        received=f"save_audio={vvad['save_audio']}, log_audio_payload={vvad['log_audio_payload']}",
                        remediation="Restore save_audio = false and log_audio_payload = false in '[voice.vad]'.",
                    )
                )
            if str(vvad["backend"]).strip().lower() != "adaptive_energy":
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.vad.backend",
                        message=f"Unsupported voice.vad.backend '{vvad['backend']}'.",
                        expected="adaptive_energy",
                        received=str(vvad["backend"]),
                        remediation="Keep voice.vad.backend = 'adaptive_energy'.",
                    )
                )
            if vvad["frame_duration_ms"] not in {10, 20, 30, 40}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.vad.frame_duration_ms",
                        message="voice.vad.frame_duration_ms must be 10, 20, 30, or 40 ms.",
                        expected="10, 20, 30, or 40",
                        received=str(vvad["frame_duration_ms"]),
                        remediation="Set frame_duration_ms = 20.",
                    )
                )
            onset_db = float(vvad["fixed_onset_dbfs"])
            offset_db = float(vvad["fixed_offset_dbfs"])
            on_margin = float(vvad["adaptive_onset_margin_db"])
            off_margin = float(vvad["adaptive_offset_margin_db"])
            if (
                not all(math.isfinite(x) for x in (onset_db, offset_db, on_margin, off_margin))
                or not (-90.0 <= offset_db < onset_db <= -5.0)
                or (onset_db - offset_db) < 2.0
                or not (0.0 < off_margin < on_margin <= 30.0)
                or (on_margin - off_margin) < 1.0
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.vad.thresholds",
                        message="Invalid or contradictory [voice.vad] dBFS thresholds or hysteresis margins.",
                        expected="-90 <= fixed_offset < fixed_onset <= -5 (gap >= 2 dB); 0 < offset_margin < onset_margin <= 30 (gap >= 1 dB)",
                        received=f"onset={onset_db}, offset={offset_db}, on_margin={on_margin}, off_margin={off_margin}",
                        remediation="Ensure onset thresholds exceed offset thresholds with finite hysteresis margins.",
                    )
                )
            if (
                not (10 <= int(vvad["noise_history_frames"]) <= 500)
                or not (20 <= int(vvad["onset_confirmation_ms"]) <= 500)
                or not (0 <= int(vvad["pre_roll_ms"]) <= 1000)
                or not (0 <= int(vvad["post_roll_ms"]) <= 1000)
                or not (200 <= int(vvad["trailing_silence_ms"]) <= 5000)
                or not (1000 <= int(vvad["initial_activity_timeout_ms"]) <= 15000)
                or not (40 <= int(vvad["minimum_activity_ms"]) <= 2000)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.vad",
                        message="[voice.vad] timing or noise history bounds out of range.",
                        expected="noise 10..500, onset 20..500ms, pre/post 0..1000ms, silence 200..5000ms, timeout 1000..15000ms, min_act 40..2000ms",
                        received=str({k: vvad[k] for k in ("noise_history_frames", "onset_confirmation_ms", "pre_roll_ms", "post_roll_ms", "trailing_silence_ms", "initial_activity_timeout_ms", "minimum_activity_ms")}),
                        remediation="Restore bounded [voice.vad] timing parameters.",
                    )
                )

    vstt = voice.get("stt")
    def_vstt = DEFAULT_CONFIG_DICT["voice"]["stt"]
    if not isinstance(vstt, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.stt",
                message="'[voice.stt]' must be a table.",
                expected="table",
                received=type(vstt).__name__,
                remediation="Add [voice.stt] configuration section.",
            )
        )
    else:
        for sk in vstt:
            if sk not in def_vstt:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"voice.stt.{sk}",
                        message=f"Unknown key '{sk}' in '[voice.stt]'.",
                        expected="known key",
                        received=sk,
                        remediation="Remove unknown key from '[voice.stt]'.",
                    )
                )
        for sk, sv in def_vstt.items():
            if sk not in vstt:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"voice.stt.{sk}",
                        message=f"Missing required key 'voice.stt.{sk}'.",
                        expected=type(sv).__name__,
                        received="missing",
                        remediation=f"Add '{sk}' to '[voice.stt]'.",
                    )
                )
            elif not _check_type(vstt[sk], type(sv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"voice.stt.{sk}",
                        message=f"Invalid type for 'voice.stt.{sk}'.",
                        expected=type(sv).__name__,
                        received=type(vstt[sk]).__name__,
                        remediation=f"Provide a {type(sv).__name__} value.",
                    )
                )
        if all(k in vstt for k in def_vstt):
            if (
                vstt["use_gpu"]
                or vstt["translate"]
                or not vstt["preview_only"]
                or not vstt["require_asset_verification"]
                or vstt["automatic_downloads"]
                or vstt["cloud_fallback"]
                or vstt["persistent_worker"]
                or vstt["maximum_concurrent_requests"] != 1
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.stt",
                        message="Unsafe [voice.stt] execution, GPU, cloud, translation, or asset flag detected.",
                        expected=(
                            "use_gpu=false, translate=false, preview_only=true, "
                            "require_asset_verification=true, automatic_downloads=false, "
                            "cloud_fallback=false, persistent_worker=false, maximum_concurrent_requests=1"
                        ),
                        received=str({k: vstt[k] for k in ("use_gpu", "translate", "preview_only", "require_asset_verification", "automatic_downloads", "cloud_fallback", "persistent_worker", "maximum_concurrent_requests")}),
                        remediation="Restore strict [voice.stt] offline CPU preview security invariants.",
                    )
                )
            if str(vstt["provider"]).strip().lower() != "whisper_cpp":
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.stt.provider",
                        message=f"Unsupported voice.stt.provider '{vstt['provider']}'.",
                        expected="whisper_cpp",
                        received=str(vstt["provider"]),
                        remediation="Keep voice.stt.provider = 'whisper_cpp'.",
                    )
                )
            if str(vstt["language"]).strip().lower() not in {"auto", "en", "hi"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_LANGUAGE",
                        key="voice.stt.language",
                        message=f"Unsupported Whisper language '{vstt['language']}'. Must be auto, en, or hi.",
                        expected="auto, en, or hi",
                        received=str(vstt["language"]),
                        remediation="Set voice.stt.language = 'auto', 'en', or 'hi' (never an invented code like 'hinglish').",
                    )
                )
            if str(vstt["model_id"]).strip().lower() not in {"whisper_tiny_multilingual", "whisper_tiny_q5_1_multilingual"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.stt.model_id",
                        message=f"Disallowed or non-multilingual STT model_id '{vstt['model_id']}'.",
                        expected="whisper_tiny_multilingual or whisper_tiny_q5_1_multilingual",
                        received=str(vstt["model_id"]),
                        remediation="Select multilingual Whisper Tiny (not tiny.en).",
                    )
                )
            if (
                not (1 <= int(vstt["threads"]) <= 8)
                or not (5 <= int(vstt["maximum_audio_seconds"]) <= 30)
                or not (5 <= int(vstt["recognition_timeout_seconds"]) <= int(vstt["max_timeout_seconds"]) <= 120)
                or not (1 <= int(vstt["cleanup_timeout_seconds"]) <= 15)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.stt",
                        message="[voice.stt] threads, duration, or timeout bounds out of range.",
                        expected="threads 1..8, max_audio 5..30s, timeout 5..120s, cleanup 1..15s",
                        received=str({k: vstt[k] for k in ("threads", "maximum_audio_seconds", "recognition_timeout_seconds", "max_timeout_seconds", "cleanup_timeout_seconds")}),
                        remediation="Restore bounded [voice.stt] execution limits.",
                    )
                )

            spriv = vstt.get("privacy")
            def_spriv = def_vstt["privacy"]
            if not isinstance(spriv, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.stt.privacy", "'[voice.stt.privacy]' must be a table.", "table", type(spriv).__name__, "Add [voice.stt.privacy]."))
            else:
                for pk in spriv:
                    if pk not in def_spriv:
                        issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.stt.privacy.{pk}", f"Unknown key '{pk}' in '[voice.stt.privacy]'.", "known key", pk, "Remove unknown key."))
                for pk, pv in def_spriv.items():
                    if pk not in spriv:
                        issues.append(ValidationIssue("MISSING_KEY", f"voice.stt.privacy.{pk}", f"Missing key 'voice.stt.privacy.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
                    elif not _check_type(spriv[pk], type(pv)):
                        issues.append(ValidationIssue("INVALID_TYPE", f"voice.stt.privacy.{pk}", f"Invalid type for 'voice.stt.privacy.{pk}'.", type(pv).__name__, type(spriv[pk]).__name__, "Provide bool."))
                if all(k in spriv for k in def_spriv):
                    if spriv["save_audio"] or spriv["save_transcripts"] or spriv["log_raw_transcript"] or not spriv["cleanup_temporary_files"]:
                        issues.append(
                            ValidationIssue(
                                code="SECURITY_POLICY_VIOLATION",
                                key="voice.stt.privacy",
                                message="Unsafe [voice.stt.privacy] retention or logging flag detected.",
                                expected="save_audio=false, save_transcripts=false, log_raw_transcript=false, cleanup_temporary_files=true",
                                received=str(spriv),
                                remediation="Restore strict [voice.stt.privacy] locks.",
                            )
                        )

            squal = vstt.get("quality")
            def_squal = def_vstt["quality"]
            if not isinstance(squal, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.stt.quality", "'[voice.stt.quality]' must be a table.", "table", type(squal).__name__, "Add [voice.stt.quality]."))
            else:
                for qk in squal:
                    if qk not in def_squal:
                        issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.stt.quality.{qk}", f"Unknown key '{qk}' in '[voice.stt.quality]'.", "known key", qk, "Remove unknown key."))
                for qk, qv in def_squal.items():
                    if qk not in squal:
                        issues.append(ValidationIssue("MISSING_KEY", f"voice.stt.quality.{qk}", f"Missing key 'voice.stt.quality.{qk}'.", type(qv).__name__, "missing", f"Add '{qk}'."))
                    elif not _check_type(squal[qk], type(qv)):
                        issues.append(ValidationIssue("INVALID_TYPE", f"voice.stt.quality.{qk}", f"Invalid type for 'voice.stt.quality.{qk}'.", type(qv).__name__, type(squal[qk]).__name__, "Provide bool."))
                if all(k in squal for k in def_squal):
                    if not squal["require_review_on_uncertainty"] or not squal["preserve_raw_transcript"] or not squal["reject_corrupted_audio"] or squal["automatic_action_execution"]:
                        issues.append(
                            ValidationIssue(
                                code="SECURITY_POLICY_VIOLATION",
                                key="voice.stt.quality",
                                message="Unsafe [voice.stt.quality] review or auto-execution flag detected.",
                                expected="require_review=true, preserve_raw=true, reject_corrupted=true, automatic_action_execution=false",
                                received=str(squal),
                                remediation="Restore strict [voice.stt.quality] locks.",
                            )
                        )

    vnorm = voice.get("normalization")
    def_vnorm = DEFAULT_CONFIG_DICT["voice"]["normalization"]
    if not isinstance(vnorm, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.normalization",
                message="'[voice.normalization]' must be a table.",
                expected="table",
                received=type(vnorm).__name__,
                remediation="Add [voice.normalization] configuration section.",
            )
        )
    else:
        for nk in vnorm:
            if nk not in def_vnorm:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"voice.normalization.{nk}",
                        message=f"Unknown key '{nk}' in '[voice.normalization]'.",
                        expected="known key",
                        received=nk,
                        remediation="Remove unknown key from '[voice.normalization]'.",
                    )
                )
        for nk, nv in def_vnorm.items():
            if nk not in vnorm:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"voice.normalization.{nk}",
                        message=f"Missing required key 'voice.normalization.{nk}'.",
                        expected=type(nv).__name__,
                        received="missing",
                        remediation=f"Add '{nk}' to '[voice.normalization]'.",
                    )
                )
            elif not _check_type(vnorm[nk], type(nv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"voice.normalization.{nk}",
                        message=f"Invalid type for 'voice.normalization.{nk}'.",
                        expected=type(nv).__name__,
                        received=type(vnorm[nk]).__name__,
                        remediation=f"Provide a {type(nv).__name__} value.",
                    )
                )
        if all(k in vnorm for k in def_vnorm):
            scripts = [str(s).strip().lower() for s in vnorm["supported_scripts"]]
            if not scripts or any(s not in {"latin", "devanagari"} for s in scripts):
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.normalization.supported_scripts",
                        message="supported_scripts must be a non-empty subset of ['latin', 'devanagari'].",
                        expected="['latin', 'devanagari']",
                        received=str(vnorm["supported_scripts"]),
                        remediation="Use supported_scripts = ['latin', 'devanagari'].",
                    )
                )
            if str(vnorm["display_mode"]).strip().lower() not in {"original", "roman_hindi", "bilingual"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.normalization.display_mode",
                        message=f"Invalid display_mode '{vnorm['display_mode']}'.",
                        expected="original, roman_hindi, or bilingual",
                        received=str(vnorm["display_mode"]),
                        remediation="Use display_mode = 'original', 'roman_hindi', or 'bilingual'.",
                    )
                )
            if (
                not vnorm["preserve_raw_transcript"]
                or not vnorm["preserve_negation"]
                or not vnorm["preserve_literal_payloads"]
                or vnorm["allow_fuzzy_execution"]
                or vnorm["allow_external_translation"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.normalization",
                        message="Unsafe [voice.normalization] transcript-safety or external-translation flag detected.",
                        expected=(
                            "preserve_raw_transcript=true, preserve_negation=true, preserve_literal_payloads=true, "
                            "allow_fuzzy_execution=false, allow_external_translation=false"
                        ),
                        received=str(vnorm),
                        remediation="Restore strict offline literal & negation preservation invariants.",
                    )
                )

    vrte = voice.get("routing")
    def_vrte = DEFAULT_CONFIG_DICT["voice"]["routing"]
    if not isinstance(vrte, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.routing",
                message="'[voice.routing]' must be a table.",
                expected="table",
                received=type(vrte).__name__,
                remediation="Add [voice.routing] configuration section.",
            )
        )
    else:
        for rk in vrte:
            if rk not in def_vrte:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"voice.routing.{rk}",
                        message=f"Unknown key '{rk}' in '[voice.routing]'.",
                        expected="known key",
                        received=rk,
                        remediation="Remove unknown key from '[voice.routing]'.",
                    )
                )
        for rk, rv in def_vrte.items():
            if rk not in vrte:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"voice.routing.{rk}",
                        message=f"Missing required key 'voice.routing.{rk}'.",
                        expected=type(rv).__name__,
                        received="missing",
                        remediation=f"Add '{rk}' to '[voice.routing]'.",
                    )
                )
            elif not _check_type(vrte[rk], type(rv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"voice.routing.{rk}",
                        message=f"Invalid type for 'voice.routing.{rk}'.",
                        expected=type(rv).__name__,
                        received=type(vrte[rk]).__name__,
                        remediation=f"Provide a {type(rv).__name__} value.",
                    )
                )
        if all(k in vrte for k in def_vrte):
            mode_val = str(vrte["execution_mode"]).strip().lower()
            if mode_val not in {"preview_only", "review_and_confirm"}:
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION" if mode_val == "approved_low_risk" else "INVALID_POLICY",
                        key="voice.routing.execution_mode",
                        message=f"Unsupported or locked voice execution_mode '{vrte['execution_mode']}'.",
                        expected="preview_only or review_and_confirm (approved_low_risk locked until Part 6.5+)",
                        received=str(vrte["execution_mode"]),
                        remediation="Keep execution_mode = 'preview_only' or 'review_and_confirm'.",
                    )
                )
            if (
                not vrte["require_transcript_review"]
                or not vrte["require_critical_argument_review"]
                or not vrte["require_existing_tool_validation"]
                or vrte["allow_voice_confirmation_for_mutations"]
                or vrte["allow_automatic_execution"]
                or vrte["allow_destructive_voice_execution"]
                or vrte["save_transcripts"]
                or vrte["log_raw_transcripts"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.routing",
                        message="Unsafe [voice.routing] execution, confirmation, or privacy override detected.",
                        expected=(
                            "require_transcript_review=true, require_critical_argument_review=true, "
                            "require_existing_tool_validation=true, allow_voice_confirmation_for_mutations=false, "
                            "allow_automatic_execution=false, allow_destructive_voice_execution=false, "
                            "save_transcripts=false, log_raw_transcripts=false"
                        ),
                        received=str(vrte),
                        remediation="Restore strict [voice.routing] review & privacy invariants.",
                    )
                )

    vprov = voice.get("providers")
    def_vprov = DEFAULT_CONFIG_DICT["voice"]["providers"]
    if not isinstance(vprov, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.providers",
                message="'[voice.providers]' must be a table.",
                expected="table",
                received=type(vprov).__name__,
                remediation="Add [voice.providers] configuration section.",
            )
        )
    else:
        for pk in vprov:
            if pk not in def_vprov:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.providers.{pk}", f"Unknown key '{pk}' in '[voice.providers]'.", "known key", pk, "Remove unknown key."))
        for pk, pv in def_vprov.items():
            if pk not in vprov:
                issues.append(ValidationIssue("MISSING_KEY", f"voice.providers.{pk}", f"Missing key 'voice.providers.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
            elif not _check_type(vprov[pk], type(pv)):
                issues.append(ValidationIssue("INVALID_TYPE", f"voice.providers.{pk}", f"Invalid type for 'voice.providers.{pk}'.", type(pv).__name__, type(vprov[pk]).__name__, f"Provide a {type(pv).__name__} value."))
        if all(k in vprov for k in def_vprov):
            if str(vprov["default"]).strip().lower() not in {"whisper_cpp", "vosk_hi", "vosk_en_us", "vosk_en_in"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.providers.default",
                        message=f"Unsupported default STT provider '{vprov['default']}'.",
                        expected="whisper_cpp, vosk_hi, vosk_en_us, or vosk_en_in",
                        received=str(vprov["default"]),
                        remediation="Set default = 'whisper_cpp' or a supported Vosk provider.",
                    )
                )
            if str(vprov["selection_mode"]).strip().lower() not in {"manual", "verified_fallback"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.providers.selection_mode",
                        message=f"Unsupported provider selection_mode '{vprov['selection_mode']}'.",
                        expected="manual or verified_fallback",
                        received=str(vprov["selection_mode"]),
                        remediation="Use selection_mode = 'manual' or 'verified_fallback'.",
                    )
                )
            if not (0 <= vprov["maximum_fallback_attempts"] <= 1):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.providers.maximum_fallback_attempts",
                        message="maximum_fallback_attempts must be 0 or 1.",
                        expected="0..1",
                        received=str(vprov["maximum_fallback_attempts"]),
                        remediation="Set maximum_fallback_attempts = 1.",
                    )
                )
            if not vprov["require_explicit_provider_approval"]:
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.providers.require_explicit_provider_approval",
                        message="require_explicit_provider_approval cannot be disabled.",
                        expected="true",
                        received="false",
                        remediation="Keep require_explicit_provider_approval = true.",
                    )
                )

    vvosk = voice.get("vosk")
    def_vvosk = DEFAULT_CONFIG_DICT["voice"]["vosk"]
    if not isinstance(vvosk, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.vosk",
                message="'[voice.vosk]' must be a table.",
                expected="table",
                received=type(vvosk).__name__,
                remediation="Add [voice.vosk] configuration section.",
            )
        )
    else:
        for vk in vvosk:
            if vk not in def_vvosk:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.vosk.{vk}", f"Unknown key '{vk}' in '[voice.vosk]'.", "known key", vk, "Remove unknown key."))
        for vk, vv in def_vvosk.items():
            if vk not in vvosk:
                issues.append(ValidationIssue("MISSING_KEY", f"voice.vosk.{vk}", f"Missing key 'voice.vosk.{vk}'.", type(vv).__name__, "missing", f"Add '{vk}'."))
            elif not _check_type(vvosk[vk], type(vv)):
                issues.append(ValidationIssue("INVALID_TYPE", f"voice.vosk.{vk}", f"Invalid type for 'voice.vosk.{vk}'.", type(vv).__name__, type(vvosk[vk]).__name__, f"Provide a {type(vv).__name__} value."))
        if all(k in vvosk for k in def_vvosk):
            if str(vvosk["selected_language"]).strip().lower() not in {"hi", "en-us", "en-in"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.vosk.selected_language",
                        message=f"Unsupported Vosk selected_language '{vvosk['selected_language']}'.",
                        expected="hi, en-us, or en-in",
                        received=str(vvosk["selected_language"]),
                        remediation="Choose 'hi', 'en-us', or 'en-in'.",
                    )
                )
            if str(vvosk["selected_model_id"]).strip() not in {"vosk-model-small-hi-0.22", "vosk-model-small-en-us-0.15", "vosk-model-small-en-in-0.4"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="voice.vosk.selected_model_id",
                        message=f"Unsupported Vosk model '{vvosk['selected_model_id']}'. Only approved small models are permitted.",
                        expected="vosk-model-small-hi-0.22, vosk-model-small-en-us-0.15, or vosk-model-small-en-in-0.4",
                        received=str(vvosk["selected_model_id"]),
                        remediation="Select an approved small Vosk model ID.",
                    )
                )
            if not (80 <= vvosk["chunk_duration_ms"] <= 320) or not (5 <= vvosk["recognition_timeout_seconds"] <= 120) or vvosk["max_concurrent_requests"] != 1:
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.vosk",
                        message="[voice.vosk] chunk duration (80..320ms), timeout (5..120s), or concurrency (=1) out of range.",
                        expected="chunk_duration_ms 80..320, recognition_timeout_seconds 5..120, max_concurrent_requests=1",
                        received=str({k: vvosk[k] for k in ("chunk_duration_ms", "recognition_timeout_seconds", "max_concurrent_requests")}),
                        remediation="Restore bounded [voice.vosk] limits.",
                    )
                )
            if (
                vvosk["automatic_downloads"]
                or not vvosk["require_asset_verification"]
                or not vvosk["partial_execution_forbidden"]
                or not vvosk["lazy_load"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.vosk",
                        message="Unsafe [voice.vosk] download, verification, or partial-execution override detected.",
                        expected="automatic_downloads=false, require_asset_verification=true, partial_execution_forbidden=true, lazy_load=true",
                        received=str(vvosk),
                        remediation="Restore strict [voice.vosk] asset and safety locks.",
                    )
                )

    vwake = voice.get("wakeword")
    def_vwake = DEFAULT_CONFIG_DICT["voice"]["wakeword"]
    if not isinstance(vwake, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="voice.wakeword",
                message="'[voice.wakeword]' must be a table.",
                expected="table",
                received=type(vwake).__name__,
                remediation="Add [voice.wakeword] configuration section.",
            )
        )
    else:
        for wk in vwake:
            if wk not in def_vwake:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.wakeword.{wk}", f"Unknown key '{wk}' in '[voice.wakeword]'.", "known key", wk, "Remove unknown key."))
        for wk, wv in def_vwake.items():
            if wk not in vwake:
                issues.append(ValidationIssue("MISSING_KEY", f"voice.wakeword.{wk}", f"Missing key 'voice.wakeword.{wk}'.", type(wv).__name__, "missing", f"Add '{wk}'."))
            elif not _check_type(vwake[wk], type(wv)):
                issues.append(ValidationIssue("INVALID_TYPE", f"voice.wakeword.{wk}", f"Invalid type for 'voice.wakeword.{wk}'.", type(wv).__name__, type(vwake[wk]).__name__, f"Provide a {type(wv).__name__} value."))
        if all(k in vwake for k in def_vwake):
            if str(vwake["provider"]).strip().lower() not in {"openwakeword", "disabled"}:
                issues.append(ValidationIssue("INVALID_POLICY", "voice.wakeword.provider", f"Unsupported wake-word provider '{vwake['provider']}'.", "openwakeword or disabled", str(vwake["provider"]), "Use 'openwakeword' or 'disabled'."))
            if str(vwake["phrase"]).strip().lower() != "hey_jarvis":
                issues.append(ValidationIssue("INVALID_POLICY", "voice.wakeword.phrase", f"Unsupported wake phrase '{vwake['phrase']}'.", "hey_jarvis", str(vwake["phrase"]), "Keep phrase = 'hey_jarvis'."))
            if str(vwake["inference_backend"]).strip().lower() != "onnx":
                issues.append(ValidationIssue("INVALID_POLICY", "voice.wakeword.inference_backend", "Only ONNX CPU inference backend is permitted for wakeword on Windows.", "onnx", str(vwake["inference_backend"]), "Keep inference_backend = 'onnx'."))
            thr = float(vwake["threshold"])
            if (
                not math.isfinite(thr)
                or not (0.10 <= thr <= 0.99)
                or not (1 <= vwake["consecutive_detection_frames"] <= 10)
                or not (0.5 <= float(vwake["cooldown_seconds"]) <= 10.0)
                or not (0.5 <= float(vwake["post_playback_cooldown_seconds"]) <= 10.0)
                or not (1.0 <= float(vwake["command_start_timeout_seconds"]) <= 15.0)
                or not (200 <= vwake["pre_roll_ms"] <= 1500)
                or not (3.0 <= float(vwake["maximum_command_seconds"]) <= 20.0)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="voice.wakeword",
                        message="[voice.wakeword] threshold, debounce, cooldown, pre_roll, or timeout out of bounds.",
                        expected="threshold 0.10..0.99, frames 1..10, cooldown 0.5..10s, pre_roll 200..1500ms, max_command 3..20s",
                        received=str({k: vwake[k] for k in ("threshold", "consecutive_detection_frames", "cooldown_seconds", "pre_roll_ms", "maximum_command_seconds")}),
                        remediation="Restore bounded [voice.wakeword] parameters.",
                    )
                )
            if (
                vwake["use_gpu"]
                or not vwake["show_listening_indicator"]
                or not vwake["suspend_during_recognition"]
                or not vwake["suspend_during_playback"]
                or not vwake["require_idle_resource_qualification"]
                or not vwake["require_false_wake_qualification"]
                or vwake["automatic_downloads"]
                or vwake["save_ambient_audio"]
                or vwake["log_wake_audio"]
                or vwake["enable_on_application_startup"]
                or vwake["treat_wake_as_auth"]
                or vwake["allow_direct_tool_execution"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="voice.wakeword",
                        message="Unsafe [voice.wakeword] privacy, startup, GPU, or authorization override detected.",
                        expected="use_gpu=false, show_listening_indicator=true, automatic_downloads=false, save_ambient_audio=false, enable_on_application_startup=false, treat_wake_as_auth=false, allow_direct_tool_execution=false",
                        received=str(vwake),
                        remediation="Restore strict [voice.wakeword] privacy & authorization locks.",
                    )
                )

    vtts = voice.get("tts")
    def_vtts = DEFAULT_CONFIG_DICT["voice"]["tts"]
    if not isinstance(vtts, dict):
        issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts", "'[voice.tts]' must be a table.", "table", type(vtts).__name__, "Add [voice.tts] configuration section."))
    else:
        for tk in vtts:
            if tk not in def_vtts:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.{tk}", f"Unknown key '{tk}' in '[voice.tts]'.", "known key", tk, "Remove unknown key."))
        for tk, tv in def_vtts.items():
            if tk in {"kokoro", "playback", "normalization", "code_switching", "pronunciation", "responses", "queue", "cache", "interruption"}:
                continue
            if tk not in vtts:
                issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.{tk}", f"Missing key 'voice.tts.{tk}'.", type(tv).__name__, "missing", f"Add '{tk}'."))
            elif not _check_type(vtts[tk], type(tv)):
                issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.{tk}", f"Invalid type for 'voice.tts.{tk}'.", type(tv).__name__, type(vtts[tk]).__name__, f"Provide a {type(tv).__name__} value."))
        top_keys = [k for k in def_vtts if k not in {"kokoro", "playback", "normalization", "code_switching", "pronunciation", "responses", "queue", "cache", "interruption"}]
        if all(k in vtts for k in top_keys):
            if str(vtts["provider"]).strip().lower() not in {"auto", "kokoro_onnx", "windows_sapi", "text_only"}:
                issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.provider", f"Unsupported TTS provider '{vtts['provider']}'.", "auto, kokoro_onnx, windows_sapi, or text_only", str(vtts["provider"]), "Use auto, kokoro_onnx, windows_sapi, or text_only."))
            if str(vtts["default_language"]).strip().lower() not in {"en", "hi", "hinglish"}:
                issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.default_language", f"Unsupported TTS default_language '{vtts['default_language']}'.", "en, hi, or hinglish", str(vtts["default_language"]), "Use en, hi, or hinglish."))
            spd = float(vtts["speed"])
            if not math.isfinite(spd) or not (0.5 <= spd <= 2.0) or not (50 <= vtts["max_input_characters"] <= 1000) or not (5 <= vtts["max_audio_seconds"] <= 60) or vtts["max_concurrent_requests"] != 1:
                issues.append(ValidationIssue("INVALID_RANGE", "voice.tts", "[voice.tts] speed (0.5..2.0), max_input_characters (50..1000), max_audio_seconds (5..60), or max_concurrent_requests (=1) out of range.", "speed 0.5..2.0, chars 50..1000, audio 5..60s, concurrency 1", str(vtts), "Restore bounded [voice.tts] limits."))
            if vtts["automatic_downloads"] or vtts["cloud_fallback"] or vtts["save_audio"] or vtts["log_speech_text"] or vtts["allow_ssml_or_xml"]:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts", "Unsafe [voice.tts] download, cloud fallback, logging, retention, or SSML override detected.", "automatic_downloads=false, cloud_fallback=false, save_audio=false, log_speech_text=false, allow_ssml_or_xml=false", str(vtts), "Restore strict [voice.tts] offline privacy & plain-text locks."))

        tkok = vtts.get("kokoro")
        def_tkok = def_vtts["kokoro"]
        if not isinstance(tkok, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.kokoro", "'[voice.tts.kokoro]' must be a table.", "table", type(tkok).__name__, "Add [voice.tts.kokoro]."))
        else:
            for kk in tkok:
                if kk not in def_tkok:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.kokoro.{kk}", f"Unknown key '{kk}' in '[voice.tts.kokoro]'.", "known key", kk, "Remove unknown key."))
            for kk, kv in def_tkok.items():
                if kk not in tkok:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.kokoro.{kk}", f"Missing key 'voice.tts.kokoro.{kk}'.", type(kv).__name__, "missing", f"Add '{kk}'."))
                elif not _check_type(tkok[kk], type(kv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.kokoro.{kk}", f"Invalid type for 'voice.tts.kokoro.{kk}'.", type(kv).__name__, type(tkok[kk]).__name__, f"Provide a {type(kv).__name__} value."))
            if all(k in tkok for k in def_tkok):
                if not (1 <= tkok["cpu_threads"] <= 8) or not (1 <= tkok["inter_op_threads"] <= 4) or not (15 <= tkok["idle_unload_seconds"] <= 600):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.kokoro", "[voice.tts.kokoro] thread or idle_unload bounds out of range.", "cpu_threads 1..8, inter_op_threads 1..4, idle_unload_seconds 15..600", str(tkok), "Restore bounded [voice.tts.kokoro] limits."))
                if tkok["use_gpu"] or not tkok["lazy_load"] or not tkok["require_asset_verification"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.kokoro", "Unsafe [voice.tts.kokoro] GPU, eager load, or verification bypass detected.", "use_gpu=false, lazy_load=true, require_asset_verification=true", str(tkok), "Restore strict [voice.tts.kokoro] CPU-only & asset-verification locks."))

        tplay = vtts.get("playback")
        def_tplay = def_vtts["playback"]
        if not isinstance(tplay, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.playback", "'[voice.tts.playback]' must be a table.", "table", type(tplay).__name__, "Add [voice.tts.playback]."))
        else:
            for pk in tplay:
                if pk not in def_tplay:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.playback.{pk}", f"Unknown key '{pk}' in '[voice.tts.playback]'.", "known key", pk, "Remove unknown key."))
            for pk, pv in def_tplay.items():
                if pk not in tplay:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.playback.{pk}", f"Missing key 'voice.tts.playback.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
                elif not _check_type(tplay[pk], type(pv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.playback.{pk}", f"Invalid type for 'voice.tts.playback.{pk}'.", type(pv).__name__, type(tplay[pk]).__name__, f"Provide a {type(pv).__name__} value."))
            if all(k in tplay for k in def_tplay):
                if not (50 <= tplay["post_playback_cooldown_ms"] <= 2000):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.playback.post_playback_cooldown_ms", "post_playback_cooldown_ms must be 50..2000.", "50..2000", str(tplay["post_playback_cooldown_ms"]), "Keep post_playback_cooldown_ms = 300."))
                if not tplay["suspend_recognition"] or not tplay["suspend_wakeword"] or tplay["modify_system_volume"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.playback", "Unsafe [voice.tts.playback] recognition/wake suspension or system volume mutation flag.", "suspend_recognition=true, suspend_wakeword=true, modify_system_volume=false", str(tplay), "Restore strict [voice.tts.playback] safety locks."))

        # [voice.tts.normalization] (Part 7.2+)
        tnorm = vtts.get("normalization")
        def_tnorm = def_vtts["normalization"]
        if not isinstance(tnorm, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.normalization", "'[voice.tts.normalization]' must be a table.", "table", type(tnorm).__name__, "Add [voice.tts.normalization]."))
        else:
            for nk in tnorm:
                if nk not in def_tnorm:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.normalization.{nk}", f"Unknown key '{nk}' in '[voice.tts.normalization]'.", "known key", nk, "Remove unknown key."))
            for nk, nv in def_tnorm.items():
                if nk not in tnorm:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.normalization.{nk}", f"Missing key 'voice.tts.normalization.{nk}'.", type(nv).__name__, "missing", f"Add '{nk}'."))
                elif not _check_type(tnorm[nk], type(nv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.normalization.{nk}", f"Invalid type for 'voice.tts.normalization.{nk}'.", type(nv).__name__, type(tnorm[nk]).__name__, f"Provide a {type(nv).__name__} value."))
            if all(k in tnorm for k in def_tnorm):
                if str(tnorm["language"]).strip().lower() not in {"en", "hi", "hinglish", "auto"}:
                    issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.normalization.language", f"Unsupported normalization language '{tnorm['language']}'.", "en, hi, hinglish, or auto", str(tnorm["language"]), "Use en, hi, hinglish, or auto."))
                if str(tnorm["numeric_style"]).strip().lower() not in {"indian", "international"}:
                    issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.normalization.numeric_style", f"Unsupported numeric_style '{tnorm['numeric_style']}'.", "indian or international", str(tnorm["numeric_style"]), "Use indian or international."))
                if str(tnorm["english_number_style"]).strip().lower() not in {"british", "american"}:
                    issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.normalization.english_number_style", f"Unsupported english_number_style '{tnorm['english_number_style']}'.", "british or american", str(tnorm["english_number_style"]), "Use british or american."))
                if not (50 <= tnorm["max_input_characters"] <= 1000) or not (200 <= tnorm["max_expanded_characters"] <= 4000) or not (1 <= tnorm["max_segments"] <= 16):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.normalization", "[voice.tts.normalization] character or segment bounds out of range.", "chars 50..1000, expanded 200..4000, segments 1..16", str(tnorm), "Restore bounded [voice.tts.normalization] limits."))
                if (
                    not tnorm["preserve_original_text"]
                    or not tnorm["preserve_semantic_status"]
                    or tnorm["allow_external_translation"]
                    or tnorm["allow_model_rewriting"]
                ):
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.normalization", "Unsafe [voice.tts.normalization] external translation, LLM rewriting, or semantic preservation bypass.", "preserve_original_text=true, preserve_semantic_status=true, allow_external_translation=false, allow_model_rewriting=false", str(tnorm), "Restore strict offline semantic-preservation locks."))

        # [voice.tts.code_switching] (Part 7.2+)
        tcs = vtts.get("code_switching")
        def_tcs = def_vtts["code_switching"]
        if not isinstance(tcs, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.code_switching", "'[voice.tts.code_switching]' must be a table.", "table", type(tcs).__name__, "Add [voice.tts.code_switching]."))
        else:
            for ck in tcs:
                if ck not in def_tcs:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.code_switching.{ck}", f"Unknown key '{ck}' in '[voice.tts.code_switching]'.", "known key", ck, "Remove unknown key."))
            for ck, cv in def_tcs.items():
                if ck not in tcs:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.code_switching.{ck}", f"Missing key 'voice.tts.code_switching.{ck}'.", type(cv).__name__, "missing", f"Add '{ck}'."))
                elif not _check_type(tcs[ck], type(cv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.code_switching.{ck}", f"Invalid type for 'voice.tts.code_switching.{ck}'.", type(cv).__name__, type(tcs[ck]).__name__, f"Provide a {type(cv).__name__} value."))
            if all(k in tcs for k in def_tcs):
                if str(tcs["strategy"]).strip().lower() not in {"hindi_dominant", "english_dominant", "mixed_phonemes", "segmented"}:
                    issues.append(ValidationIssue("INVALID_POLICY", "voice.tts.code_switching.strategy", f"Unsupported code-switching strategy '{tcs['strategy']}'.", "hindi_dominant, english_dominant, mixed_phonemes, or segmented", str(tcs["strategy"]), "Use a supported code-switching strategy."))
                if not (0 <= tcs["segment_pause_ms"] <= 1000):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.code_switching.segment_pause_ms", "segment_pause_ms must be 0..1000.", "0..1000", str(tcs["segment_pause_ms"]), "Keep segment_pause_ms within 0..1000."))
                if not tcs["require_verified_frontends"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.code_switching.require_verified_frontends", "require_verified_frontends must remain true.", "true", str(tcs["require_verified_frontends"]), "Restore require_verified_frontends = true."))

        # [voice.tts.pronunciation] (Part 7.2+)
        tpron = vtts.get("pronunciation")
        def_tpron = def_vtts["pronunciation"]
        if not isinstance(tpron, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.pronunciation", "'[voice.tts.pronunciation]' must be a table.", "table", type(tpron).__name__, "Add [voice.tts.pronunciation]."))
        else:
            for pk in tpron:
                if pk not in def_tpron:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.pronunciation.{pk}", f"Unknown key '{pk}' in '[voice.tts.pronunciation]'.", "known key", pk, "Remove unknown key."))
            for pk, pv in def_tpron.items():
                if pk not in tpron:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.pronunciation.{pk}", f"Missing key 'voice.tts.pronunciation.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
                elif not _check_type(tpron[pk], type(pv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.pronunciation.{pk}", f"Invalid type for 'voice.tts.pronunciation.{pk}'.", type(pv).__name__, type(tpron[pk]).__name__, f"Provide a {type(pv).__name__} value."))
            if all(k in tpron for k in def_tpron):
                if str(tpron["unknown_phoneme_policy"]).strip().lower() not in {"reject_segment", "reject_request"}:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.pronunciation.unknown_phoneme_policy", "Silent unknown phoneme deletion is disallowed.", "reject_segment or reject_request", str(tpron["unknown_phoneme_policy"]), "Use reject_segment or reject_request."))
                if tpron["preserve_sensitive_values"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.pronunciation.preserve_sensitive_values", "Sensitive values must never be auto-disclosed in TTS speech output.", "false", str(tpron["preserve_sensitive_values"]), "Keep preserve_sensitive_values = false."))

        # [voice.tts.responses] (Part 7.3+)
        tresp = vtts.get("responses")
        def_tresp = def_vtts["responses"]
        if not isinstance(tresp, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.responses", "'[voice.tts.responses]' must be a table.", "table", type(tresp).__name__, "Add [voice.tts.responses]."))
        else:
            for rk in tresp:
                if rk not in def_tresp:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.responses.{rk}", f"Unknown key '{rk}' in '[voice.tts.responses]'.", "known key", rk, "Remove unknown key."))
            for rk, rv in def_tresp.items():
                if rk not in tresp:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.responses.{rk}", f"Missing key 'voice.tts.responses.{rk}'.", type(rv).__name__, "missing", f"Add '{rk}'."))
                elif not _check_type(tresp[rk], type(rv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.responses.{rk}", f"Invalid type for 'voice.tts.responses.{rk}'.", type(rv).__name__, type(tresp[rk]).__name__, f"Provide a {type(rv).__name__} value."))
            if all(k in tresp for k in def_tresp):
                if tresp["allow_automatic_voice_downloads"] or tresp["save_spoken_responses"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.responses", "Unsafe [voice.tts.responses] auto download or spoken history persistence flag.", "allow_automatic_voice_downloads=false, save_spoken_responses=false", str(tresp), "Restore strict privacy/offline locks in [voice.tts.responses]."))

        # [voice.tts.queue] (Part 7.4+)
        tq = vtts.get("queue")
        def_tq = def_vtts["queue"]
        if not isinstance(tq, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.queue", "'[voice.tts.queue]' must be a table.", "table", type(tq).__name__, "Add [voice.tts.queue]."))
        else:
            for qk in tq:
                if qk not in def_tq:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.queue.{qk}", f"Unknown key '{qk}' in '[voice.tts.queue]'.", "known key", qk, "Remove unknown key."))
            for qk, qv in def_tq.items():
                if qk not in tq:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.queue.{qk}", f"Missing key 'voice.tts.queue.{qk}'.", type(qv).__name__, "missing", f"Add '{qk}'."))
                elif not _check_type(tq[qk], type(qv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.queue.{qk}", f"Invalid type for 'voice.tts.queue.{qk}'.", type(qv).__name__, type(tq[qk]).__name__, f"Provide a {type(qv).__name__} value."))
            if all(k in tq for k in def_tq):
                if (
                    not (1 <= tq["maximum_pending_jobs"] <= 16)
                    or not (1 <= tq["maximum_chunks_per_job"] <= 16)
                    or not (40 <= tq["preferred_chunk_characters"] <= tq["maximum_chunk_characters"] <= 500)
                    or not (0 <= tq["prefetch_chunks"] <= tq["maximum_ready_chunks"] <= 4)
                    or not (65536 <= tq["maximum_ready_audio_bytes"] <= 16777216)
                    or not (3 <= tq["maximum_audio_seconds_per_chunk"] <= 30)
                ):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.queue", "[voice.tts.queue] capacity or chunk limits out of range.", "pending 1..16, chunks 1..16, chunk chars <=500, ready <=4", str(tq), "Restore bounded [voice.tts.queue] limits."))
                if tq["maximum_concurrent_synthesis"] != 1 or tq["maximum_concurrent_playback"] != 1 or not tq["discard_stale_responses"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.queue", "[voice.tts.queue] concurrency must stay 1 and discard_stale_responses must be true.", "maximum_concurrent_synthesis=1, maximum_concurrent_playback=1, discard_stale_responses=true", str(tq), "Restore single-worker & stale-speech locks."))

        # [voice.tts.cache] (Part 7.4+)
        tc = vtts.get("cache")
        def_tc = def_vtts["cache"]
        if not isinstance(tc, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.cache", "'[voice.tts.cache]' must be a table.", "table", type(tc).__name__, "Add [voice.tts.cache]."))
        else:
            for ck in tc:
                if ck not in def_tc:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.cache.{ck}", f"Unknown key '{ck}' in '[voice.tts.cache]'.", "known key", ck, "Remove unknown key."))
            for ck, cv in def_tc.items():
                if ck not in tc:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.cache.{ck}", f"Missing key 'voice.tts.cache.{ck}'.", type(cv).__name__, "missing", f"Add '{ck}'."))
                elif not _check_type(tc[ck], type(cv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.cache.{ck}", f"Invalid type for 'voice.tts.cache.{ck}'.", type(cv).__name__, type(tc[ck]).__name__, f"Provide a {type(cv).__name__} value."))
            if all(k in tc for k in def_tc):
                if (
                    not (1 <= tc["memory_max_entries"] <= 256)
                    or not (65536 <= tc["memory_max_bytes"] <= 16777216)
                    or not (1 <= tc["disk_max_entries"] <= 256)
                    or not (65536 <= tc["disk_max_bytes"] <= 67108864)
                    or not (1 <= tc["maximum_prewarm_phrases"] <= 20)
                ):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.cache", "[voice.tts.cache] storage limits out of range.", "mem <=16MiB, disk <=64MiB, prewarm <=20", str(tc), "Restore bounded [voice.tts.cache] limits."))
                if not tc["static_phrases_only"] or tc["cache_private_content"] or not tc["verify_cached_audio"] or tc["prewarm_on_startup"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.cache", "Unsafe [voice.tts.cache] private caching, verification bypass, or startup prewarm flag.", "static_phrases_only=true, cache_private_content=false, verify_cached_audio=true, prewarm_on_startup=false", str(tc), "Restore strict [voice.tts.cache] privacy & integrity locks."))

        # [voice.tts.interruption] (Part 7.4+)
        ti = vtts.get("interruption")
        def_ti = def_vtts["interruption"]
        if not isinstance(ti, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.interruption", "'[voice.tts.interruption]' must be a table.", "table", type(ti).__name__, "Add [voice.tts.interruption]."))
        else:
            for ik in ti:
                if ik not in def_ti:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.interruption.{ik}", f"Unknown key '{ik}' in '[voice.tts.interruption]'.", "known key", ik, "Remove unknown key."))
            for ik, iv in def_ti.items():
                if ik not in ti:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.interruption.{ik}", f"Missing key 'voice.tts.interruption.{ik}'.", type(iv).__name__, "missing", f"Add '{ik}'."))
                elif not _check_type(ti[ik], type(iv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.interruption.{ik}", f"Invalid type for 'voice.tts.interruption.{ik}'.", type(iv).__name__, type(ti[ik]).__name__, f"Provide a {type(iv).__name__} value."))
            if all(k in ti for k in def_ti):
                if ti["allow_spoken_barge_in"] or ti["stop_acknowledgement_audio"] or not ti["discard_late_synthesis"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.interruption", "Unsafe [voice.tts.interruption] spoken barge-in or stop-ack audio flag.", "allow_spoken_barge_in=false, stop_acknowledgement_audio=false, discard_late_synthesis=true", str(ti), "Restore safe half-duplex interruption locks."))

        # [voice.tts.qualification] (Part 7.5+)
        tq = vtts.get("qualification")
        def_tq = def_vtts["qualification"]
        if not isinstance(tq, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.qualification", "'[voice.tts.qualification]' must be a table.", "table", type(tq).__name__, "Add [voice.tts.qualification]."))
        else:
            for qk in tq:
                if qk not in def_tq:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.qualification.{qk}", f"Unknown key '{qk}' in '[voice.tts.qualification]'.", "known key", qk, "Remove unknown key."))
            for qk, qv in def_tq.items():
                if qk not in tq:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.qualification.{qk}", f"Missing key 'voice.tts.qualification.{qk}'.", type(qv).__name__, "missing", f"Add '{qk}'."))
                elif not _check_type(tq[qk], type(qv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.qualification.{qk}", f"Invalid type for 'voice.tts.qualification.{qk}'.", type(qv).__name__, type(tq[qk]).__name__, f"Provide a {type(qv).__name__} value."))
            if all(k in tq for k in def_tq):
                if tq["allow_unqualified_automatic_provider"] or not tq["require_semantic_integrity"] or not tq["require_provider_integrity"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.qualification", "Unsafe [voice.tts.qualification] unqualified provider or semantic bypass.", "allow_unqualified_automatic_provider=false, require_semantic_integrity=true, require_provider_integrity=true", str(tq), "Restore strict provider qualification locks."))

        # [voice.tts.fallback] (Part 7.5+)
        tf = vtts.get("fallback")
        def_tf = def_vtts["fallback"]
        if not isinstance(tf, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.fallback", "'[voice.tts.fallback]' must be a table.", "table", type(tf).__name__, "Add [voice.tts.fallback]."))
        else:
            for fk in tf:
                if fk not in def_tf:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.fallback.{fk}", f"Unknown key '{fk}' in '[voice.tts.fallback]'.", "known key", fk, "Remove unknown key."))
            for fk, fv in def_tf.items():
                if fk not in tf:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.fallback.{fk}", f"Missing key 'voice.tts.fallback.{fk}'.", type(fv).__name__, "missing", f"Add '{fk}'."))
                elif not _check_type(tf[fk], type(fv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.fallback.{fk}", f"Invalid type for 'voice.tts.fallback.{fk}'.", type(fv).__name__, type(tf[fk]).__name__, f"Provide a {type(fv).__name__} value."))
            if all(k in tf for k in def_tf):
                if not (0 <= tf["maximum_attempts"] <= 1):
                    issues.append(ValidationIssue("INVALID_RANGE", "voice.tts.fallback.maximum_attempts", "maximum_attempts must be 0..1.", "0..1", str(tf["maximum_attempts"]), "Set maximum_attempts to 0 or 1."))
                if not tf["require_language_compatibility"] or tf["allow_replay_after_partial_playback"] or not tf["text_only_if_unavailable"] or tf["allow_cloud_fallback"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.fallback", "Unsafe [voice.tts.fallback] language mismatch, partial replay, or cloud fallback flag.", "require_language_compatibility=true, allow_replay_after_partial_playback=false, text_only_if_unavailable=true, allow_cloud_fallback=false", str(tf), "Restore strict fallback locks."))

        # [voice.tts.piper] (Part 7.5+)
        tp = vtts.get("piper")
        def_tp = def_vtts["piper"]
        if not isinstance(tp, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.piper", "'[voice.tts.piper]' must be a table.", "table", type(tp).__name__, "Add [voice.tts.piper]."))
        else:
            for pk in tp:
                if pk not in def_tp:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.piper.{pk}", f"Unknown key '{pk}' in '[voice.tts.piper]'.", "known key", pk, "Remove unknown key."))
            for pk, pv in def_tp.items():
                if pk not in tp:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.piper.{pk}", f"Missing key 'voice.tts.piper.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
                elif not _check_type(tp[pk], type(pv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.piper.{pk}", f"Invalid type for 'voice.tts.piper.{pk}'.", type(pv).__name__, type(tp[pk]).__name__, f"Provide a {type(pv).__name__} value."))
            if all(k in tp for k in def_tp):
                if tp["use_gpu"] or tp["automatic_downloads"] or not tp["require_asset_verification"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.piper", "Unsafe [voice.tts.piper] GPU, automatic download, or unverified asset flag.", "use_gpu=false, automatic_downloads=false, require_asset_verification=true", str(tp), "Restore offline CPU-only Piper locks."))

        # [voice.tts.evaluation] (Part 7.5+)
        te = vtts.get("evaluation")
        def_te = def_vtts["evaluation"]
        if not isinstance(te, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.tts.evaluation", "'[voice.tts.evaluation]' must be a table.", "table", type(te).__name__, "Add [voice.tts.evaluation]."))
        else:
            for ek in te:
                if ek not in def_te:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.tts.evaluation.{ek}", f"Unknown key '{ek}' in '[voice.tts.evaluation]'.", "known key", ek, "Remove unknown key."))
            for ek, ev in def_te.items():
                if ek not in te:
                    issues.append(ValidationIssue("MISSING_KEY", f"voice.tts.evaluation.{ek}", f"Missing key 'voice.tts.evaluation.{ek}'.", type(ev).__name__, "missing", f"Add '{ek}'."))
                elif not _check_type(te[ek], type(ev)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"voice.tts.evaluation.{ek}", f"Invalid type for 'voice.tts.evaluation.{ek}'.", type(ev).__name__, type(te[ek]).__name__, f"Provide a {type(ev).__name__} value."))
            if all(k in te for k in def_te):
                if te["persist_listening_ratings"] or te["save_generated_test_audio"] or not te["require_explicit_playback"] or te["allow_microphone_measurement"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.tts.evaluation", "Unsafe [voice.tts.evaluation] audio persistence, rating persistence, or microphone capture flag.", "persist_listening_ratings=false, save_generated_test_audio=false, require_explicit_playback=true, allow_microphone_measurement=false", str(te), "Restore privacy-preserving TTS evaluation locks."))

    # [voice.audio_coordination] (Part 7.4+)
    ac = voice.get("audio_coordination")
    def_ac = DEFAULT_CONFIG_DICT["voice"]["audio_coordination"]
    if not isinstance(ac, dict):
        issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "voice.audio_coordination", "'[voice.audio_coordination]' must be a table.", "table", type(ac).__name__, "Add [voice.audio_coordination]."))
    else:
        for ak in ac:
            if ak not in def_ac:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"voice.audio_coordination.{ak}", f"Unknown key '{ak}' in '[voice.audio_coordination]'.", "known key", ak, "Remove unknown key."))
        for ak, av in def_ac.items():
            if ak not in ac:
                issues.append(ValidationIssue("MISSING_KEY", f"voice.audio_coordination.{ak}", f"Missing key 'voice.audio_coordination.{ak}'.", type(av).__name__, "missing", f"Add '{ak}'."))
            elif not _check_type(ac[ak], type(av)):
                issues.append(ValidationIssue("INVALID_TYPE", f"voice.audio_coordination.{ak}", f"Invalid type for 'voice.audio_coordination.{ak}'.", type(av).__name__, type(ac[ak]).__name__, f"Provide a {type(av).__name__} value."))
        if all(k in ac for k in def_ac):
            if str(ac["mode"]).strip().lower() != "half_duplex" or not ac["suspend_recognition_during_playback"] or not ac["suspend_wakeword_during_playback"] or not ac["require_verified_playback_stop"] or not ac["resume_only_previous_authorized_mode"]:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "voice.audio_coordination", "Unsafe [voice.audio_coordination] full-duplex or auto-listen bypass flag.", "mode='half_duplex', suspend_recognition_during_playback=true, suspend_wakeword_during_playback=true, require_verified_playback_stop=true, resume_only_previous_authorized_mode=true", str(ac), "Restore strict half-duplex microphone coordination locks."))
            if not (50 <= ac["post_playback_cooldown_ms"] <= 2000):
                issues.append(ValidationIssue("INVALID_RANGE", "voice.audio_coordination.post_playback_cooldown_ms", "post_playback_cooldown_ms must be 50..2000.", "50..2000", str(ac["post_playback_cooldown_ms"]), "Restore bounded cooldown ms."))

    # [personality] & [personality.interaction] (Part 7.3+)
    pers = data.get("personality")
    def_pers = DEFAULT_CONFIG_DICT["personality"]
    if not isinstance(pers, dict):
        issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "personality", "'[personality]' must be a table.", "table", type(pers).__name__, "Add [personality] configuration section."))
    else:
        for pk in pers:
            if pk not in def_pers:
                issues.append(ValidationIssue("UNKNOWN_KEY", f"personality.{pk}", f"Unknown key '{pk}' in '[personality]'.", "known key", pk, "Remove unknown key."))
        for pk, pv in def_pers.items():
            if pk == "interaction":
                continue
            if pk not in pers:
                issues.append(ValidationIssue("MISSING_KEY", f"personality.{pk}", f"Missing key 'personality.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
            elif not _check_type(pers[pk], type(pv)):
                issues.append(ValidationIssue("INVALID_TYPE", f"personality.{pk}", f"Invalid type for 'personality.{pk}'.", type(pv).__name__, type(pers[pk]).__name__, f"Provide a {type(pv).__name__} value."))
        top_pkeys = [k for k in def_pers if k != "interaction"]
        if all(k in pers for k in top_pkeys):
            if str(pers["preset"]).strip().lower() not in {"classic_jarvis", "friendly", "professional", "minimal"}:
                issues.append(ValidationIssue("INVALID_POLICY", "personality.preset", f"Unsupported personality preset '{pers['preset']}'.", "classic_jarvis, friendly, professional, or minimal", str(pers["preset"]), "Select a built-in personality preset."))
            if str(pers["language"]).strip().lower() not in {"en", "hi", "hinglish"}:
                issues.append(ValidationIssue("INVALID_POLICY", "personality.language", f"Unsupported personality language '{pers['language']}'.", "en, hi, or hinglish", str(pers["language"]), "Use en, hi, or hinglish."))
            if str(pers["addressing_style"]).strip().lower() not in {"sir", "maam", "name", "none", "custom"}:
                issues.append(ValidationIssue("INVALID_POLICY", "personality.addressing_style", f"Unsupported addressing_style '{pers['addressing_style']}'.", "sir, maam, name, none, or custom", str(pers["addressing_style"]), "Use sir, maam, name, none, or custom."))
            if str(pers["verbosity"]).strip().lower() not in {"concise", "balanced", "detailed"}:
                issues.append(ValidationIssue("INVALID_POLICY", "personality.verbosity", f"Unsupported verbosity '{pers['verbosity']}'.", "concise, balanced, or detailed", str(pers["verbosity"]), "Use concise, balanced, or detailed."))
            if not (1 <= pers["recent_template_history"] <= 20) or len(str(pers["custom_address"])) > 40 or len(str(pers["assistant_name"])) > 32:
                issues.append(ValidationIssue("INVALID_RANGE", "personality", "[personality] recent_template_history (1..20), custom_address (<=40), or assistant_name (<=32) out of range.", "history 1..20, custom_address <= 40 chars", str(pers), "Restore bounded [personality] limits."))

        pint = pers.get("interaction")
        def_pint = def_pers["interaction"]
        if not isinstance(pint, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "personality.interaction", "'[personality.interaction]' must be a table.", "table", type(pint).__name__, "Add [personality.interaction]."))
        else:
            for ik in pint:
                if ik not in def_pint:
                    issues.append(ValidationIssue("UNKNOWN_KEY", f"personality.interaction.{ik}", f"Unknown key '{ik}' in '[personality.interaction]'.", "known key", ik, "Remove unknown key."))
            for ik, iv in def_pint.items():
                if ik not in pint:
                    issues.append(ValidationIssue("MISSING_KEY", f"personality.interaction.{ik}", f"Missing key 'personality.interaction.{ik}'.", type(iv).__name__, "missing", f"Add '{ik}'."))
                elif not _check_type(pint[ik], type(iv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"personality.interaction.{ik}", f"Invalid type for 'personality.interaction.{ik}'.", type(iv).__name__, type(pint[ik]).__name__, f"Provide a {type(iv).__name__} value."))
            if all(k in pint for k in def_pint):
                if not pint["preserve_verified_facts"] or not pint["preserve_uncertainty"] or pint["allow_model_rewriting_of_action_results"] or pint["repeat_address_every_sentence"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "personality.interaction", "Unsafe [personality.interaction] fact-preservation, uncertainty, or LLM rewriting flag detected.", "preserve_verified_facts=true, preserve_uncertainty=true, allow_model_rewriting_of_action_results=false, repeat_address_every_sentence=false", str(pint), "Restore strict [personality.interaction] semantic-honesty invariants."))

    auto = data["automation"]
    sec = data["security"]
    if (
        auto["allow_arbitrary_shell"]
        or auto["allow_elevated_execution"]
        or sec["allow_arbitrary_command_execution"]
        or sec["allow_elevated_execution"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="security.allow_arbitrary_command_execution",
                message="Arbitrary shell or elevated execution is forbidden.",
                expected="false",
                received="true",
                remediation="Keep allow_arbitrary_shell, allow_arbitrary_command_execution, and allow_elevated_execution = false.",
            )
        )

    # Part 2.1 - 2.4 automation flags are implemented; no unimplemented automation sub-flag loop needed.

    apps_cfg = data["applications"]
    if apps_cfg["existing_instance_policy"] not in ALLOWED_EXISTING_INSTANCE_POLICIES:
        issues.append(
            ValidationIssue(
                code="INVALID_POLICY",
                key="applications.existing_instance_policy",
                message=f"Unsupported existing_instance_policy '{apps_cfg['existing_instance_policy']}'.",
                expected=", ".join(sorted(ALLOWED_EXISTING_INSTANCE_POLICIES)),
                received=str(apps_cfg["existing_instance_policy"]),
                remediation="Use 'reuse_or_report_existing', 'launch_if_not_running', or 'request_new_instance_if_supported'.",
            )
        )
    if not (1 <= apps_cfg["launch_timeout_seconds"] <= 30):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="applications.launch_timeout_seconds",
                message="applications.launch_timeout_seconds must be between 1 and 30.",
                expected="1 .. 30",
                received=str(apps_cfg["launch_timeout_seconds"]),
                remediation="Set launch_timeout_seconds between 1 and 30.",
            )
        )
    if not (100 <= apps_cfg["verification_interval_ms"] <= 2000):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="applications.verification_interval_ms",
                message="applications.verification_interval_ms must be between 100 and 2000.",
                expected="100 .. 2000",
                received=str(apps_cfg["verification_interval_ms"]),
                remediation="Set verification_interval_ms between 100 and 2000.",
            )
        )

    wm_cfg = data["window_management"]
    if wm_cfg["allow_force_close"] or wm_cfg["allow_protected_windows"]:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="window_management.allow_force_close",
                message="Force-closing processes and manipulating protected Windows surfaces are forbidden.",
                expected="false",
                received="true",
                remediation="Keep allow_force_close = false and allow_protected_windows = false.",
            )
        )
    if not (1 <= wm_cfg["action_timeout_seconds"] <= 15) or not (1 <= wm_cfg["close_timeout_seconds"] <= 15):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="window_management.action_timeout_seconds",
                message="Window action and close timeouts must be between 1 and 15 seconds.",
                expected="1 .. 15",
                received=f"{wm_cfg['action_timeout_seconds']}, {wm_cfg['close_timeout_seconds']}",
                remediation="Set action_timeout_seconds and close_timeout_seconds between 1 and 15.",
            )
        )

    ic_cfg = data["input_control"]
    if (
        ic_cfg["allow_protected_targets"]
        or ic_cfg["allow_arbitrary_shortcuts"]
        or ic_cfg["allow_terminal_typing"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="input_control.allow_protected_targets",
                message="Protected target input, arbitrary shortcuts, and terminal typing are forbidden.",
                expected="false",
                received="true",
                remediation="Keep allow_protected_targets, allow_arbitrary_shortcuts, and allow_terminal_typing = false.",
            )
        )
    if not (1 <= ic_cfg["max_text_length"] <= 2000):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="input_control.max_text_length",
                message="input_control.max_text_length must be between 1 and 2000.",
                expected="1 .. 2000",
                received=str(ic_cfg["max_text_length"]),
                remediation="Set max_text_length between 1 and 2000.",
            )
        )
    if not (1 <= ic_cfg["max_click_count"] <= 10) or not (1 <= ic_cfg["max_key_repeat_count"] <= 20):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="input_control.max_click_count",
                message="max_click_count (1..10) or max_key_repeat_count (1..20) out of bounds.",
                expected="clicks 1..10, keys 1..20",
                received=f"{ic_cfg['max_click_count']}, {ic_cfg['max_key_repeat_count']}",
                remediation="Adjust repeat bounds.",
            )
        )

    aud = data["audio"]
    if aud["backend"] not in {"pycaw"}:
        issues.append(
            ValidationIssue(
                code="INVALID_BACKEND",
                key="audio.backend",
                message=f"Unsupported audio backend '{aud['backend']}'.",
                expected="pycaw",
                received=str(aud["backend"]),
                remediation="Set audio.backend = 'pycaw'.",
            )
        )
    if aud["endpoint_role"] not in {"multimedia", "console", "communications"}:
        issues.append(
            ValidationIssue(
                code="INVALID_POLICY",
                key="audio.endpoint_role",
                message=f"Unsupported audio endpoint_role '{aud['endpoint_role']}'.",
                expected="multimedia, console, or communications",
                received=str(aud["endpoint_role"]),
                remediation="Set audio.endpoint_role = 'multimedia'.",
            )
        )
    if (
        aud["min_volume_percent"] < 0
        or aud["max_volume_percent"] > 100
        or aud["min_volume_percent"] >= aud["max_volume_percent"]
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="audio.min_volume_percent",
                message="Audio min/max volume bounds invalid (must satisfy 0 <= min < max <= 100).",
                expected="0 <= min < max <= 100",
                received=f"{aud['min_volume_percent']}..{aud['max_volume_percent']}",
                remediation="Set min_volume_percent = 0 and max_volume_percent = 100.",
            )
        )
    if not (1 <= aud["default_step_percent"] <= 50) or not (1 <= aud["operation_timeout_seconds"] <= 15):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="audio.default_step_percent",
                message="Audio default_step_percent (1..50) or operation_timeout_seconds (1..15) out of range.",
                expected="step 1..50, timeout 1..15",
                received=f"{aud['default_step_percent']}, {aud['operation_timeout_seconds']}",
                remediation="Adjust audio step or timeout bounds.",
            )
        )
    if not (0 <= aud["high_volume_threshold_percent"] <= 100) or not (0 <= aud["verification_tolerance_percent"] <= 5):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="audio.high_volume_threshold_percent",
                message="high_volume_threshold_percent (0..100) or verification_tolerance_percent (0..5) invalid.",
                expected="threshold 0..100, tolerance 0..5",
                received=f"{aud['high_volume_threshold_percent']}, {aud['verification_tolerance_percent']}",
                remediation="Keep high_volume_threshold_percent = 80 and verification_tolerance_percent <= 5.",
            )
        )

    disp = data["display"]
    if disp["backend"] not in {"auto", "wmi", "dxva2"}:
        issues.append(
            ValidationIssue(
                code="INVALID_BACKEND",
                key="display.backend",
                message=f"Unsupported display backend '{disp['backend']}'.",
                expected="auto, wmi, or dxva2",
                received=str(disp["backend"]),
                remediation="Set display.backend = 'auto'.",
            )
        )
    if (
        disp["min_brightness_percent"] < 5
        or disp["max_brightness_percent"] > 100
        or disp["min_brightness_percent"] >= disp["max_brightness_percent"]
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="display.min_brightness_percent",
                message="Display brightness bounds invalid (must satisfy 5 <= min < max <= 100).",
                expected="5 <= min < max <= 100",
                received=f"{disp['min_brightness_percent']}..{disp['max_brightness_percent']}",
                remediation="Set min_brightness_percent >= 10 and max_brightness_percent = 100.",
            )
        )
    if not (1 <= disp["default_step_percent"] <= 50) or not (1 <= disp["operation_timeout_seconds"] <= 15):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="display.default_step_percent",
                message="Display step (1..50) or timeout (1..15) out of range.",
                expected="step 1..50, timeout 1..15",
                received=f"{disp['default_step_percent']}, {disp['operation_timeout_seconds']}",
                remediation="Adjust display step/timeout.",
            )
        )

    med = data["media"]
    if med["backend"] not in {"auto", "smtc"} or not (1 <= med["operation_timeout_seconds"] <= 15):
        issues.append(
            ValidationIssue(
                code="INVALID_BACKEND",
                key="media.backend",
                message="Invalid media.backend (auto/smtc) or operation_timeout_seconds (1..15).",
                expected="backend in {auto, smtc}, timeout 1..15",
                received=f"{med['backend']}, {med['operation_timeout_seconds']}",
                remediation="Keep media.backend = 'auto'.",
            )
        )

    pw = data["power"]
    if pw["allow_force_actions"] or not pw["require_confirmation"]:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="power.require_confirmation",
                message="Forced power actions and unconfirmed power execution are strictly forbidden.",
                expected="allow_force_actions = false, require_confirmation = true",
                received=f"allow_force={pw['allow_force_actions']}, confirm={pw['require_confirmation']}",
                remediation="Set allow_force_actions = false and require_confirmation = true.",
            )
        )

    br = data["browser"]
    if (
        not br["use_dedicated_profile"]
        or br["allow_personal_profile"]
        or br["allow_remote_debugging"]
        or br["allow_arbitrary_launch_args"]
        or br["allow_downloads"]
        or br["ignore_https_errors"]
        or br["allow_file_urls"]
        or br["allow_javascript_urls"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="browser",
                message="Unsafe browser automation security flag detected.",
                expected="use_dedicated_profile = true; personal_profile/remote_debugging/arbitrary_args/downloads/ignore_https/file_urls/javascript_urls = false",
                received=str(br),
                remediation="Restore strict isolated-profile and safe-navigation browser flags.",
            )
        )
    if br["preferred_browser"] not in {"chrome", "edge", "auto"}:
        issues.append(
            ValidationIssue(
                code="INVALID_BACKEND",
                key="browser.preferred_browser",
                message=f"Unsupported browser preference '{br['preferred_browser']}'.",
                expected="chrome, edge, or auto",
                received=str(br["preferred_browser"]),
                remediation="Set browser.preferred_browser = 'chrome'.",
            )
        )
    if br["profile_mode"] not in {"ephemeral", "persistent"}:
        issues.append(
            ValidationIssue(
                code="INVALID_VALUE",
                key="browser.profile_mode",
                message=f"Invalid browser.profile_mode '{br['profile_mode']}'.",
                expected="ephemeral or persistent",
                received=str(br["profile_mode"]),
                remediation="Set browser.profile_mode = 'ephemeral'.",
            )
        )
    if not (1 <= br["launch_timeout_seconds"] <= 60) or not (2 <= br["navigation_timeout_seconds"] <= 120):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="browser.navigation_timeout_seconds",
                message="Browser launch (1..60s) or navigation (2..120s) timeout out of bounds.",
                expected="launch 1..60, navigation 2..120",
                received=f"{br['launch_timeout_seconds']}, {br['navigation_timeout_seconds']}",
                remediation="Set launch_timeout_seconds = 15 and navigation_timeout_seconds = 30.",
            )
        )
    prof_dir_low = br["profile_directory"].replace("/", "\\").lower()
    if (
        not br["profile_directory"].strip()
        or br["profile_directory"].startswith(("/", "\\"))
        or ":" in br["profile_directory"]
        or ".." in br["profile_directory"]
        or "user data" in prof_dir_low
        or "appdata" in prof_dir_low
    ):
        issues.append(
            ValidationIssue(
                code="UNSAFE_PATH",
                key="browser.profile_directory",
                message="browser.profile_directory must be an isolated relative workspace path without '..' or personal browser data references.",
                expected="relative path such as data/browser/profiles",
                received=str(br["profile_directory"]),
                remediation="Set browser.profile_directory = 'data/browser/profiles'.",
            )
        )

    sc = data["search"]
    if (
        sc["allow_custom_providers"]
        or sc["auto_click_first_result"]
        or sc["auto_play_video"]
        or sc["auto_accept_consent"]
        or sc["auto_retry_search"]
        or sc["persist_search_history"]
        or sc["log_search_queries"]
        or sc["log_full_search_urls"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="search",
                message="Unsafe or unimplemented Part 3.2 search override flag detected.",
                expected="allow_custom_providers/auto_click_first_result/auto_play_video/auto_accept_consent/auto_retry_search/persist_search_history/log_search_queries/log_full_search_urls = false",
                received=str(sc),
                remediation="Keep all unimplemented/unsafe Part 3.2 search flags set to false.",
            )
        )
    if sc["default_provider"] not in {"google", "youtube"}:
        issues.append(
            ValidationIssue(
                code="INVALID_VALUE",
                key="search.default_provider",
                message=f"Unsupported search.default_provider '{sc['default_provider']}'.",
                expected="google or youtube",
                received=str(sc["default_provider"]),
                remediation="Set search.default_provider = 'google'.",
            )
        )
    if sc["default_browser_mode"] not in {"managed", "default"}:
        issues.append(
            ValidationIssue(
                code="INVALID_VALUE",
                key="search.default_browser_mode",
                message=f"Unsupported search.default_browser_mode '{sc['default_browser_mode']}'.",
                expected="managed or default",
                received=str(sc["default_browser_mode"]),
                remediation="Set search.default_browser_mode = 'managed'.",
            )
        )
    if not (1 <= sc["max_query_length"] <= 500) or not (1 <= sc["max_query_bytes"] <= 2048):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="search.max_query_length",
                message="Search query limits out of bounds (length 1..500, bytes 1..2048).",
                expected="length 1..500, bytes 1..2048",
                received=f"{sc['max_query_length']}, {sc['max_query_bytes']}",
                remediation="Set max_query_length = 300 and max_query_bytes = 1200.",
            )
        )
    if (
        not (2 <= sc["navigation_timeout_seconds"] <= 60)
        or not (sc["navigation_timeout_seconds"] <= sc["max_operation_timeout_seconds"] <= 90)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="search.navigation_timeout_seconds",
                message="Search timeout configuration invalid (2 <= nav <= max_op <= 90).",
                expected="2 <= navigation_timeout_seconds <= max_operation_timeout_seconds <= 90",
                received=f"{sc['navigation_timeout_seconds']}, {sc['max_operation_timeout_seconds']}",
                remediation="Set navigation_timeout_seconds = 15 and max_operation_timeout_seconds = 30.",
            )
        )

    bm = data["browser_media"]
    if bm["allow_global_keyboard_fallback"] or not bm["require_verified_focus_for_shortcuts"]:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="browser_media.allow_global_keyboard_fallback",
                message="Unverified global keyboard shortcut fallback for browser media is forbidden.",
                expected="allow_global_keyboard_fallback = false, require_verified_focus_for_shortcuts = true",
                received=(
                    f"fallback={bm['allow_global_keyboard_fallback']}, "
                    f"verified_focus={bm['require_verified_focus_for_shortcuts']}"
                ),
                remediation="Keep allow_global_keyboard_fallback = false and require_verified_focus_for_shortcuts = true.",
            )
        )
    if (
        not (400 <= bm["playback_verification_window_ms"] <= 5000)
        or not (50 <= bm["playback_poll_interval_ms"] <= 1000)
        or not (0.05 <= float(bm["min_progress_delta_seconds"]) <= 2.0)
        or not (1 <= bm["default_seek_step_seconds"] <= 60)
        or not (1 <= bm["default_volume_step_percent"] <= 50)
        or not (2 <= bm["operation_timeout_seconds"] <= 60)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="browser_media",
                message="One or more browser_media timing or step bounds are out of range.",
                expected="window 400..5000ms, poll 50..1000ms, progress 0.05..2.0s, seek 1..60s, vol_step 1..50%, timeout 2..60s",
                received=str(bm),
                remediation="Restore default browser_media numeric bounds.",
            )
        )
    if not (0.25 <= float(bm["min_playback_rate"]) < float(bm["max_playback_rate"]) <= 4.0):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="browser_media.min_playback_rate",
                message="Invalid playback rate bounds in [browser_media].",
                expected="0.25 <= min_playback_rate < max_playback_rate <= 4.0",
                received=f"{bm['min_playback_rate']} .. {bm['max_playback_rate']}",
                remediation="Use min_playback_rate = 0.5 and max_playback_rate = 2.0.",
            )
        )

    bt = data["browser_tabs"]
    if (
        bt["allow_unmanaged_tab_control"]
        or bt["allow_close_last_tab"]
        or bt["allow_force_close"]
        or not bt["require_close_confirmation"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="browser_tabs",
                message="Unsafe browser tab policy flag detected.",
                expected="allow_unmanaged_tab_control=false, allow_close_last_tab=false, allow_force_close=false, require_close_confirmation=true",
                received=str(bt),
                remediation="Keep strict Niko-managed tab ownership and close confirmation enabled.",
            )
        )
    if bt["popup_policy"] not in {"validate_and_register", "deny_unmanaged"}:
        issues.append(
            ValidationIssue(
                code="INVALID_VALUE",
                key="browser_tabs.popup_policy",
                message=f"Unsupported browser_tabs.popup_policy '{bt['popup_policy']}'.",
                expected="validate_and_register or deny_unmanaged",
                received=str(bt["popup_policy"]),
                remediation="Set popup_policy = 'validate_and_register' or 'deny_unmanaged'.",
            )
        )
    if not (1 <= bt["max_managed_tabs"] <= 10) or not (2 <= bt["navigation_history_timeout_seconds"] <= 60):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="browser_tabs.max_managed_tabs",
                message="browser_tabs limits out of bounds (max_managed_tabs 1..10, history_timeout 2..60s).",
                expected="tabs 1..10, timeout 2..60",
                received=f"{bt['max_managed_tabs']}, {bt['navigation_history_timeout_seconds']}",
                remediation="Set max_managed_tabs = 4 and navigation_history_timeout_seconds = 15.",
            )
        )

    nw = data["network"]
    if nw["continuous_monitoring"] or nw["log_network_identifiers"]:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="network",
                message="Background continuous monitoring and raw network identifier logging are forbidden.",
                expected="continuous_monitoring = false, log_network_identifiers = false",
                received=f"continuous={nw['continuous_monitoring']}, log_ids={nw['log_network_identifiers']}",
                remediation="Keep continuous_monitoring = false and log_network_identifiers = false.",
            )
        )
    if (
        not (0 <= nw["observation_cache_seconds"] <= 300)
        or not (1 <= nw["probe_timeout_seconds"] <= 15)
        or not (nw["probe_timeout_seconds"] <= nw["max_probe_deadline_seconds"] <= 30)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="network.probe_timeout_seconds",
                message="Network probe bounds invalid (cache 0..300s, timeout 1..15s <= deadline <= 30s).",
                expected="cache 0..300, 1 <= timeout <= deadline <= 30",
                received=f"{nw['observation_cache_seconds']}, {nw['probe_timeout_seconds']}, {nw['max_probe_deadline_seconds']}",
                remediation="Restore default network probe timing bounds.",
            )
        )

    br = data["browser_reliability"]
    if (
        br["max_mutation_retries"] != 0
        or br["automatic_browser_restart"]
        or br["automatic_page_restore"]
        or br["automatic_replay_after_timeout"]
        or br["automatic_retry_after_rate_limit"]
        or not br["require_manual_consent"]
        or not br["require_manual_authentication"]
        or not br["require_manual_challenge_resolution"]
        or br["log_sensitive_failure_details"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="browser_reliability",
                message="Unsafe browser reliability policy override (mutation replay, auto-restart, or bypass flags forbidden).",
                expected="max_mutation_retries=0, auto_*=false, require_manual_*=true, log_sensitive_failure_details=false",
                received=str(br),
                remediation="Restore strict Part 3.5 browser reliability security flags.",
            )
        )
    if (
        not (0 <= br["max_read_only_retries"] <= 3)
        or not (0 <= br["read_only_retry_delay_ms"] <= 2000)
        or not (30 <= br["handover_expiry_seconds"] <= 1800)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="browser_reliability.max_read_only_retries",
                message="browser_reliability numeric bounds out of range.",
                expected="retries 0..3, delay 0..2000ms, handover 30..1800s",
                received=f"{br['max_read_only_retries']}, {br['read_only_retry_delay_ms']}, {br['handover_expiry_seconds']}",
                remediation="Use max_read_only_retries=1, read_only_retry_delay_ms=250, handover_expiry_seconds=300.",
            )
        )

    fl = data["files"]
    if (
        not fl["require_explicit_root_approval"]
        or fl["allow_reparse_point_traversal"]
        or fl["allow_protected_directories"]
        or fl["allow_cloud_placeholder_hydration"]
        or fl["allow_remote_roots"]
        or fl["allow_full_drive_scan"]
        or fl["include_full_paths_in_logs"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="files",
                message="Unsafe [files] policy override detected (reparse, protected dirs, cloud hydration, remote/full drive, or path logging forbidden).",
                expected="require_explicit_root_approval=true, allow_*=false, include_full_paths_in_logs=false",
                received=str({k: v for k, v in fl.items() if k != "roots"}),
                remediation="Restore strict Phase 04 Part 4.1 filesystem security flags.",
            )
        )
    if (
        not (1 <= fl["hard_max_depth"] <= 16)
        or not (1 <= fl["default_max_depth"] <= fl["hard_max_depth"])
        or not (100 <= fl["max_scanned_entries"] <= 50000)
        or not (10 <= fl["max_scanned_directories"] <= 10000)
        or not (1 <= fl["max_result_limit"] <= 200)
        or not (1 <= fl["default_result_limit"] <= fl["max_result_limit"])
        or not (1 <= fl["max_timeout_seconds"] <= 30)
        or not (1 <= fl["default_timeout_seconds"] <= fl["max_timeout_seconds"])
        or not (30 <= fl["snapshot_ttl_seconds"] <= 1800)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="files",
                message="Numeric bounds in [files] exceed allowed Phase 04 Part 4.1 limits.",
                expected="depth 1..16, entries 100..50000, dirs 10..10000, results 1..200, timeout 1..30s, snapshot 30..1800s",
                received=f"depth={fl['default_max_depth']}/{fl['hard_max_depth']}, limit={fl['default_result_limit']}/{fl['max_result_limit']}",
                remediation="Restore bounded [files] limits.",
            )
        )
    roots_dict = fl.get("roots")
    if not isinstance(roots_dict, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="files.roots",
                message="'[files.roots]' must be a table of root entries.",
                expected="table",
                received=type(roots_dict).__name__,
                remediation="Configure [files.roots.desktop], [files.roots.documents], [files.roots.downloads].",
            )
        )
    else:
        allowed_root_keys = {
            "approved",
            "path",
            "aliases",
            "allow_create_folder",
            "allow_create_file",
            "allow_rename_file",
            "allow_rename_folder",
            "allow_content_read",
            "allow_content_initialize",
            "allow_content_append",
            "allow_content_replace",
            "allow_content_edit",
            "allow_document_open",
            "allow_pdf_extract",
        }
        for rname, rval in roots_dict.items():
            if not isinstance(rval, dict):
                issues.append(
                    ValidationIssue(
                        code="MISSING_OR_INVALID_SECTION",
                        key=f"files.roots.{rname}",
                        message=f"'[files.roots.{rname}]' must be a table.",
                        expected="table",
                        received=type(rval).__name__,
                        remediation="Provide approved, path, aliases keys.",
                    )
                )
                continue
            for rk in rval:
                if rk not in allowed_root_keys:
                    issues.append(
                        ValidationIssue(
                            code="UNKNOWN_KEY",
                            key=f"files.roots.{rname}.{rk}",
                            message=f"Unknown key '{rk}' in '[files.roots.{rname}]'.",
                            expected=", ".join(sorted(allowed_root_keys)),
                            received=rk,
                            remediation="Remove unknown key.",
                        )
                    )
            for b_key in (
                "approved",
                "allow_create_folder",
                "allow_create_file",
                "allow_rename_file",
                "allow_rename_folder",
                "allow_content_read",
                "allow_content_initialize",
                "allow_content_append",
                "allow_content_replace",
                "allow_content_edit",
                "allow_document_open",
                "allow_pdf_extract",
            ):
                if b_key in rval and not isinstance(rval[b_key], bool):
                    issues.append(
                        ValidationIssue(
                            code="INVALID_TYPE",
                            key=f"files.roots.{rname}.{b_key}",
                            message=f"'files.roots.{rname}.{b_key}' must be a boolean.",
                            expected="bool",
                            received=type(rval[b_key]).__name__,
                            remediation="Use true or false.",
                        )
                    )
            if "path" in rval and not isinstance(rval["path"], str):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"files.roots.{rname}.path",
                        message=f"'files.roots.{rname}.path' must be a string.",
                        expected="str",
                        received=type(rval["path"]).__name__,
                        remediation="Use a local directory path string or empty string.",
                    )
                )
            if "aliases" in rval and (
                not isinstance(rval["aliases"], list) or not all(isinstance(a, str) for a in rval["aliases"])
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"files.roots.{rname}.aliases",
                        message=f"'files.roots.{rname}.aliases' must be a list of strings.",
                        expected="list[str]",
                        received=type(rval["aliases"]).__name__,
                        remediation="Provide a list of alias strings.",
                    )
                )

    fm = fl.get("mutations")
    def_fm = DEFAULT_CONFIG_DICT["files"]["mutations"]
    if not isinstance(fm, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="files.mutations",
                message="'[files.mutations]' must be a table.",
                expected="table",
                received=type(fm).__name__,
                remediation="Add [files.mutations] configuration section.",
            )
        )
    else:
        for mk in fm:
            if mk not in def_fm:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"files.mutations.{mk}",
                        message=f"Unknown key '{mk}' in '[files.mutations]'.",
                        expected="known key",
                        received=mk,
                        remediation="Remove unknown key.",
                    )
                )
        for mk, mv in def_fm.items():
            if mk not in fm:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"files.mutations.{mk}",
                        message=f"Missing required key 'files.mutations.{mk}'.",
                        expected=type(mv).__name__,
                        received="missing",
                        remediation=f"Add '{mk}' to '[files.mutations]'.",
                    )
                )
            elif not _check_type(fm[mk], type(mv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"files.mutations.{mk}",
                        message=f"Invalid type for 'files.mutations.{mk}'.",
                        expected=type(mv).__name__,
                        received=type(fm[mk]).__name__,
                        remediation=f"Provide a {type(mv).__name__} value.",
                    )
                )
        if all(k in fm for k in def_fm):
            if (
                fm["allow_overwrite"]
                or fm["allow_recursive_parent_creation"]
                or fm["allow_cross_directory_move"]
                or fm["allow_remote_mutations"]
                or not fm["require_rename_confirmation"]
                or not fm["require_nonempty_folder_confirmation"]
                or not fm["require_identity_revalidation"]
                or fm["max_mutation_retries"] != 0
                or fm["persist_mutation_history"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="files.mutations",
                        message="Unsafe [files.mutations] policy override detected (overwrite, recursive mkdir, cross-dir move, remote writes, or confirmation/retry bypass forbidden).",
                        expected="allow_overwrite=false, allow_recursive_parent_creation=false, allow_cross_directory_move=false, require_*_confirmation=true, max_mutation_retries=0",
                        received=str({k: fm[k] for k in ("allow_overwrite", "allow_recursive_parent_creation", "allow_cross_directory_move", "max_mutation_retries")}),
                        remediation="Restore strict Phase 04 Part 4.2 mutation security flags.",
                    )
                )
            if (
                not (1 <= fm["preflight_timeout_seconds"] <= 10)
                or not (1 <= fm["max_operation_timeout_seconds"] <= 30)
                or not (1 <= fm["operation_timeout_seconds"] <= fm["max_operation_timeout_seconds"])
                or not (1 <= fm["receipt_limit"] <= 100)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="files.mutations",
                        message="Numeric bounds in [files.mutations] out of allowed Part 4.2 limits.",
                        expected="preflight 1..10s, timeout 1..30s, receipt_limit 1..100",
                        received=f"{fm['preflight_timeout_seconds']}, {fm['operation_timeout_seconds']}/{fm['max_operation_timeout_seconds']}, {fm['receipt_limit']}",
                        remediation="Restore bounded [files.mutations] timeout and receipt limits.",
                    )
                )
            forbidden_exts = {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".lnk", ".msi", ".dll", ".scr", ".reg"}
            for ext_key in ("allowed_text_extensions", "optional_source_extensions"):
                vals = fm.get(ext_key, [])
                if not isinstance(vals, list) or not all(isinstance(x, str) for x in vals) or any(x.lower() in forbidden_exts for x in vals):
                    issues.append(
                        ValidationIssue(
                            code="SECURITY_POLICY_VIOLATION",
                            key=f"files.mutations.{ext_key}",
                            message=f"Prohibited executable or invalid extension configured in 'files.mutations.{ext_key}'.",
                            expected="safe text/source extension list",
                            received=repr(vals),
                            remediation="Use safe extensions (.txt, .md, etc.).",
                        )
                    )

    ft = fl.get("text")
    def_ft = DEFAULT_CONFIG_DICT["files"]["text"]
    if not isinstance(ft, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="files.text",
                message="'[files.text]' must be a table.",
                expected="table",
                received=type(ft).__name__,
                remediation="Add [files.text] configuration section.",
            )
        )
    else:
        for tk in ft:
            if tk not in def_ft:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"files.text.{tk}",
                        message=f"Unknown key '{tk}' in '[files.text]'.",
                        expected="known key",
                        received=tk,
                        remediation="Remove unknown key.",
                    )
                )
        for tk, tv in def_ft.items():
            if tk not in ft:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"files.text.{tk}",
                        message=f"Missing required key 'files.text.{tk}'.",
                        expected=type(tv).__name__,
                        received="missing",
                        remediation=f"Add '{tk}' to '[files.text]'.",
                    )
                )
            elif not _check_type(ft[tk], type(tv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"files.text.{tk}",
                        message=f"Invalid type for 'files.text.{tk}'.",
                        expected=type(tv).__name__,
                        received=type(ft[tk]).__name__,
                        remediation=f"Provide a {type(tv).__name__} value.",
                    )
                )
        if all(k in ft for k in def_ft) and isinstance(ft.get("backups"), dict):
            if (
                ft["allow_automatic_merge"]
                or ft["allow_mutation_retry"]
                or ft["persist_contents_in_logs"]
                or not ft["require_content_version_check"]
                or not ft["require_replacement_confirmation"]
                or not ft["require_verified_backup"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="files.text",
                        message="Unsafe [files.text] policy override detected (auto-merge, mutation retry, log persistence, or bypassing version/backup/confirmation checks forbidden).",
                        expected="allow_automatic_merge=false, allow_mutation_retry=false, persist_contents_in_logs=false, require_*=true",
                        received=str({k: ft[k] for k in ("allow_automatic_merge", "allow_mutation_retry", "persist_contents_in_logs", "require_content_version_check", "require_replacement_confirmation", "require_verified_backup")}),
                        remediation="Restore strict Part 4.3 text-editing safety flags.",
                    )
                )
            if ft["default_encoding"].lower() not in {"utf-8", "utf-8-sig"} or ft["default_newline"].upper() not in {"CRLF", "LF"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_POLICY",
                        key="files.text.default_encoding",
                        message="default_encoding must be utf-8/utf-8-sig and default_newline must be CRLF/LF.",
                        expected="utf-8, CRLF/LF",
                        received=f"{ft['default_encoding']}, {ft['default_newline']}",
                        remediation="Use default_encoding = 'utf-8' and default_newline = 'CRLF'.",
                    )
                )
            if (
                not (1024 <= ft["max_read_bytes"] <= 2_097_152)
                or not (1024 <= ft["max_edit_bytes"] <= 2_097_152)
                or not (ft["max_edit_bytes"] <= ft["max_result_bytes"] <= 4_194_304)
                or not (256 <= ft["max_payload_bytes"] <= ft["max_edit_bytes"])
                or not (1 <= ft["max_replacement_matches"] <= 500)
                or not (10 <= ft["max_diff_lines"] <= 1000)
                or not (256 <= ft["max_preview_characters"] <= 65536)
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="files.text.max_read_bytes",
                        message="[files.text] byte or diff size limits out of allowed Part 4.3 bounds.",
                        expected="bounded read/edit/result/payload sizes",
                        received=f"read={ft['max_read_bytes']}, edit={ft['max_edit_bytes']}, result={ft['max_result_bytes']}, payload={ft['max_payload_bytes']}",
                        remediation="Restore bounded [files.text] limits.",
                    )
                )

            fb = ft["backups"]
            def_fb = def_ft["backups"]
            for bk in fb:
                if bk not in def_fb:
                    issues.append(
                        ValidationIssue(
                            code="UNKNOWN_KEY",
                            key=f"files.text.backups.{bk}",
                            message=f"Unknown key '{bk}' in '[files.text.backups]'.",
                            expected="known key",
                            received=bk,
                            remediation="Remove unknown key.",
                        )
                    )
            for bk, bv in def_fb.items():
                if bk not in fb:
                    issues.append(
                        ValidationIssue(
                            code="MISSING_KEY",
                            key=f"files.text.backups.{bk}",
                            message=f"Missing required key 'files.text.backups.{bk}'.",
                            expected=type(bv).__name__,
                            received="missing",
                            remediation=f"Add '{bk}' to '[files.text.backups]'.",
                        )
                    )
                elif not _check_type(fb[bk], type(bv)):
                    issues.append(
                        ValidationIssue(
                            code="INVALID_TYPE",
                            key=f"files.text.backups.{bk}",
                            message=f"Invalid type for 'files.text.backups.{bk}'.",
                            expected=type(bv).__name__,
                            received=type(fb[bk]).__name__,
                            remediation=f"Provide a {type(bv).__name__} value.",
                        )
                    )
            if all(k in fb for k in def_fb):
                if fb["automatic_pruning"] or not fb["verify_backup_before_write"]:
                    issues.append(
                        ValidationIssue(
                            code="SECURITY_POLICY_VIOLATION",
                            key="files.text.backups",
                            message="[files.text.backups] must keep verify_backup_before_write=true and automatic_pruning=false.",
                            expected="verify_backup_before_write=true, automatic_pruning=false",
                            received=f"verify={fb['verify_backup_before_write']}, prune={fb['automatic_pruning']}",
                            remediation="Do not enable automatic backup pruning or disable backup verification.",
                        )
                    )
                if (
                    not (1024 <= fb["max_single_backup_bytes"] <= 2_097_152)
                    or not (fb["max_single_backup_bytes"] <= fb["max_total_bytes"] <= 134_217_728)
                    or not (1 <= fb["max_backup_count"] <= 200)
                ):
                    issues.append(
                        ValidationIssue(
                            code="INVALID_RANGE",
                            key="files.text.backups",
                            message="Backup storage limits out of allowed range.",
                            expected="single <= 2MiB, total <= 128MiB, count 1..200",
                            received=f"{fb['max_single_backup_bytes']}, {fb['max_total_bytes']}, {fb['max_backup_count']}",
                            remediation="Restore bounded [files.text.backups] storage limits.",
                        )
                    )

    tg = data["text_gui"]
    if (
        tg["allow_terminal_typing"]
        or tg["allow_sensitive_field_typing"]
        or tg["allow_automatic_save"]
        or tg["allow_unpreservable_clipboard"]
        or not tg["require_verified_application"]
        or not tg["require_verified_editable_control"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="text_gui",
                message="Unsafe [text_gui] policy override detected (terminal/password/auto-save/unverified typing forbidden).",
                expected="allow_terminal_typing=false, allow_sensitive_field_typing=false, allow_automatic_save=false, require_verified_*=true",
                received=str({k: tg[k] for k in ("allow_terminal_typing", "allow_sensitive_field_typing", "allow_automatic_save", "require_verified_application", "require_verified_editable_control")}),
                remediation="Restore strict Part 4.3 GUI typing security flags.",
            )
        )
    if (
        not (1 <= tg["max_characters"] <= 10000)
        or not (1 <= tg["chunk_characters"] <= 128)
        or not (1 <= tg["operation_timeout_seconds"] <= 30)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="text_gui.max_characters",
                message="[text_gui] character, chunk, or timeout bounds out of range.",
                expected="max_characters 1..10000, chunk 1..128, timeout 1..30",
                received=f"{tg['max_characters']}, {tg['chunk_characters']}, {tg['operation_timeout_seconds']}",
                remediation="Restore bounded [text_gui] limits.",
            )
        )

    log = data["logging"]
    if log["level"] not in ALLOWED_LOG_LEVELS:
        issues.append(
            ValidationIssue(
                code="INVALID_LOG_LEVEL",
                key="logging.level",
                message=f"Invalid logging level '{log['level']}'.",
                expected=", ".join(sorted(ALLOWED_LOG_LEVELS)),
                received=str(log["level"]),
                remediation="Use DEBUG, INFO, WARNING, ERROR, or CRITICAL.",
            )
        )
    if log["max_file_size_mb"] < 1 or log["backup_count"] < 0:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="logging.max_file_size_mb",
                message="Log file size must be >= 1 MiB and backup_count >= 0.",
                expected="max_file_size_mb >= 1, backup_count >= 0",
                received=f"{log['max_file_size_mb']}, {log['backup_count']}",
                remediation="Adjust logging rotation limits.",
            )
        )

    shell = data["shell"]
    if shell["max_input_length"] < 64 or shell["max_input_length"] > 32768:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="shell.max_input_length",
                message="shell.max_input_length must be between 64 and 32768.",
                expected="64 .. 32768",
                received=str(shell["max_input_length"]),
                remediation="Set shell.max_input_length to 4096.",
            )
        )
    if shell["suggestion_limit"] < 0 or shell["suggestion_limit"] > 10:
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="shell.suggestion_limit",
                message="shell.suggestion_limit must be between 0 and 10.",
                expected="0 .. 10",
                received=str(shell["suggestion_limit"]),
                remediation="Set shell.suggestion_limit between 0 and 10.",
            )
        )

    docs = data["documents"]
    if (
        not docs["require_verified_handler"]
        or not docs["require_approved_root"]
        or docs["allow_remote_documents"]
        or docs["allow_executable_opening"]
        or docs["allow_document_upload"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="documents",
                message="Unsafe [documents] policy override detected (verified handler, approved root, local-only, no executable opening, no upload required).",
                expected="require_verified_handler=true, require_approved_root=true, allow_remote/executable/upload=false",
                received=str({k: docs[k] for k in ("require_verified_handler", "require_approved_root", "allow_remote_documents", "allow_executable_opening", "allow_document_upload")}),
                remediation="Restore strict Part 4.4 document security flags.",
            )
        )
    if not (30 <= docs["context_ttl_seconds"] <= 1800) or not (1 <= docs["open_timeout_seconds"] <= 30):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="documents.context_ttl_seconds",
                message="[documents] context TTL (30..1800s) or open timeout (1..30s) out of range.",
                expected="ttl 30..1800, open_timeout 1..30",
                received=f"{docs['context_ttl_seconds']}, {docs['open_timeout_seconds']}",
                remediation="Restore bounded [documents] timeouts.",
            )
        )
    dpdf = docs.get("pdf")
    def_dpdf = DEFAULT_CONFIG_DICT["documents"]["pdf"]
    if not isinstance(dpdf, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="documents.pdf",
                message="'[documents.pdf]' must be a table.",
                expected="table",
                received=type(dpdf).__name__,
                remediation="Add [documents.pdf] configuration section.",
            )
        )
    else:
        for pk in dpdf:
            if pk not in def_dpdf:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"documents.pdf.{pk}",
                        message=f"Unknown key '{pk}' in '[documents.pdf]'.",
                        expected="known key",
                        received=pk,
                        remediation="Remove unknown key.",
                    )
                )
        for pk, pv in def_dpdf.items():
            if pk not in dpdf:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"documents.pdf.{pk}",
                        message=f"Missing required key 'documents.pdf.{pk}'.",
                        expected=type(pv).__name__,
                        received="missing",
                        remediation=f"Add '{pk}' to '[documents.pdf]'.",
                    )
                )
            elif not _check_type(dpdf[pk], type(pv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"documents.pdf.{pk}",
                        message=f"Invalid type for 'documents.pdf.{pk}'.",
                        expected=type(pv).__name__,
                        received=type(dpdf[pk]).__name__,
                        remediation=f"Provide a {type(pv).__name__} value.",
                    )
                )
        if all(k in dpdf for k in def_dpdf):
            if (
                not dpdf["require_worker_resource_controls"]
                or dpdf["allow_encrypted_extraction"]
                or dpdf["allow_ocr"]
                or dpdf["allow_external_resources"]
                or dpdf["persist_extracted_text"]
                or dpdf["log_document_contents"]
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="documents.pdf",
                        message="Unsafe [documents.pdf] override detected (worker resource controls required; encrypted extraction, OCR, external resources, and log/disk text persistence forbidden).",
                        expected="require_worker_resource_controls=true, allow_*=false, persist_*/log_*=false",
                        received=str({k: dpdf[k] for k in ("require_worker_resource_controls", "allow_encrypted_extraction", "allow_ocr", "allow_external_resources", "persist_extracted_text", "log_document_contents")}),
                        remediation="Restore strict Part 4.4 PDF extraction security flags.",
                    )
                )
            if dpdf["provider"] not in {"pypdf"}:
                issues.append(
                    ValidationIssue(
                        code="INVALID_BACKEND",
                        key="documents.pdf.provider",
                        message=f"Unsupported PDF provider '{dpdf['provider']}'.",
                        expected="pypdf",
                        received=str(dpdf["provider"]),
                        remediation="Set documents.pdf.provider = 'pypdf'.",
                    )
                )
            if (
                not (1024 <= dpdf["max_input_bytes"] <= 52_428_800)
                or not (1 <= dpdf["max_document_pages"] <= 1000)
                or not (1 <= dpdf["default_extract_pages"] <= dpdf["max_pages_per_request"] <= 50)
                or not (100 <= dpdf["max_characters_per_page"] <= dpdf["max_total_characters"] <= 100_000)
                or not (1 <= dpdf["max_search_matches"] <= 100)
                or not (50 <= dpdf["max_snippet_characters"] <= 1000)
                or not (1 <= dpdf["worker_timeout_seconds"] <= dpdf["max_worker_timeout_seconds"] <= 60)
                or not (64 <= dpdf["worker_memory_limit_mib"] <= 1024)
                or dpdf["max_concurrent_workers"] != 1
            ):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="documents.pdf",
                        message="Numeric limits in [documents.pdf] exceed allowed bounds.",
                        expected="bounded PDF size, page, char, timeout, and worker limits",
                        received=f"bytes={dpdf['max_input_bytes']}, pages={dpdf['max_pages_per_request']}, mem={dpdf['worker_memory_limit_mib']}MiB, workers={dpdf['max_concurrent_workers']}",
                        remediation="Restore bounded [documents.pdf] limits.",
                    )
                )

    if not (0 <= shell["suggestion_limit"] <= 10):
        pass  # checked immediately above

    wf = data["workflows"]
    if (
        not wf["require_full_preflight"]
        or not wf["require_mutation_plan_confirmation"]
        or not wf["verify_required_steps"]
        or wf["automatic_mutation_retries"] != 0
        or wf["allow_nested_workflows"]
        or wf["allow_parallel_execution"]
        or wf["allow_generated_scripts"]
        or wf["allow_automatic_rollback"]
        or wf["allow_automatic_deletion"]
        or wf["persist_execution_history"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="workflows",
                message="Unsafe [workflows] override detected (preflight, confirmation, verification required; nested/parallel/scripts/rollback/deletion/history forbidden).",
                expected="require_*=true, automatic_mutation_retries=0, allow_*=false, persist_execution_history=false",
                received=str(wf),
                remediation="Restore strict Part 4.5 workflow security invariants.",
            )
        )
    if (
        not (1 <= wf["max_registered_workflows"] <= 50)
        or not (1024 <= wf["max_definition_bytes"] <= 262_144)
        or not (1 <= wf["max_steps"] <= wf["hard_max_steps"] <= 20)
        or wf["max_concurrent_workflows"] != 1
        or not (5 <= wf["default_timeout_seconds"] <= wf["max_timeout_seconds"] <= 120)
        or not (1 <= wf["default_step_timeout_seconds"] <= 30)
        or not (5 <= wf["confirmation_timeout_seconds"] <= 300)
        or not (10 <= wf["pending_run_ttl_seconds"] <= 600)
        or not (1 <= wf["max_recent_receipts"] <= 50)
    ):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="workflows",
                message="Numeric workflow limits in [workflows] exceed allowed bounds.",
                expected="bounded step, size, timeout, confirmation, and receipt limits",
                received=f"max_steps={wf['max_steps']}, timeout={wf['default_timeout_seconds']}/{wf['max_timeout_seconds']}",
                remediation="Restore bounded [workflows] limits.",
            )
        )
    wf_dir_low = str(wf["custom_workflows_directory"]).replace("/", "\\").lower().strip()
    if (
        not wf_dir_low
        or wf_dir_low.startswith(("/", "\\"))
        or ":" in wf_dir_low
        or ".." in wf_dir_low
        or "downloads" in wf_dir_low
        or "temp" in wf_dir_low
    ):
        issues.append(
            ValidationIssue(
                code="UNSAFE_PATH",
                key="workflows.custom_workflows_directory",
                message="workflows.custom_workflows_directory must be a relative approved config subdirectory without '..' or downloads/temp.",
                expected="config/workflows/custom",
                received=str(wf["custom_workflows_directory"]),
                remediation="Set custom_workflows_directory = 'config/workflows/custom'.",
            )
        )

    # Brain Router & Planner (Part 5.1)
    brain_cfg = data.get("brain", {})
    br_router = brain_cfg.get("router")
    def_router = DEFAULT_CONFIG_DICT["brain"]["router"]
    if not isinstance(br_router, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="brain.router",
                message="'[brain.router]' must be a table.",
                expected="table",
                received=type(br_router).__name__,
                remediation="Add [brain.router] configuration section.",
            )
        )
    else:
        for rk in br_router:
            if rk not in def_router:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"brain.router.{rk}",
                        message=f"Unknown key '{rk}' in '[brain.router]'.",
                        expected="known key",
                        received=rk,
                        remediation="Remove unknown key.",
                    )
                )
        for rk, rv in def_router.items():
            if rk not in br_router:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"brain.router.{rk}",
                        message=f"Missing required key 'brain.router.{rk}'.",
                        expected=type(rv).__name__,
                        received="missing",
                        remediation=f"Add '{rk}' to '[brain.router]'.",
                    )
                )
            elif not _check_type(br_router[rk], type(rv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"brain.router.{rk}",
                        message=f"Invalid type for 'brain.router.{rk}'.",
                        expected=type(rv).__name__,
                        received=type(br_router[rk]).__name__,
                        remediation=f"Provide a {type(rv).__name__} value.",
                    )
                )
        if isinstance(br_router, dict) and all(
            k in br_router
            for k in (
                "preserve_literal_payloads",
                "reject_ambiguous_commands",
                "detect_negation",
                "reject_unsupported_compound_commands",
                "allow_fuzzy_execution",
                "max_input_characters",
                "max_tokens",
            )
        ):
            if (
                not br_router["preserve_literal_payloads"]
                or not br_router["reject_ambiguous_commands"]
                or not br_router["detect_negation"]
                or not br_router["reject_unsupported_compound_commands"]
                or br_router["allow_fuzzy_execution"]
                or br_router.get("log_raw_input", False)
            ):
                issues.append(
                    ValidationIssue(
                        code="SECURITY_POLICY_VIOLATION",
                        key="brain.router",
                        message="Unsafe [brain.router] override detected (literal preservation, negation, ambiguity, compound protection required; fuzzy execution & raw logging forbidden).",
                        expected="preserve_literal_payloads=true, reject_ambiguous=true, detect_negation=true, reject_compound=true, allow_fuzzy_execution=false, log_raw_input=false",
                        received=str(br_router),
                        remediation="Restore mandatory [brain.router] security invariants.",
                    )
                )
            if not (256 <= br_router["max_input_characters"] <= 8192) or not (32 <= br_router["max_tokens"] <= 2048):
                issues.append(
                    ValidationIssue(
                        code="INVALID_RANGE",
                        key="brain.router.max_input_characters",
                        message="[brain.router] input bounds out of allowed range (max_input_characters 256..8192, max_tokens 32..2048).",
                        expected="max_input_characters 256..8192, max_tokens 32..2048",
                        received=f"{br_router['max_input_characters']}, {br_router['max_tokens']}",
                        remediation="Keep max_input_characters = 4096 and max_tokens = 512.",
                    )
                )

    br_planner = brain_cfg.get("planner")
    def_planner = DEFAULT_CONFIG_DICT["brain"]["planner"]
    if not isinstance(br_planner, dict):
        issues.append(
            ValidationIssue(
                code="MISSING_OR_INVALID_SECTION",
                key="brain.planner",
                message="'[brain.planner]' must be a table.",
                expected="table",
                received=type(br_planner).__name__,
                remediation="Add [brain.planner] configuration section.",
            )
        )
    else:
        for pk in br_planner:
            if pk not in def_planner:
                issues.append(
                    ValidationIssue(
                        code="UNKNOWN_KEY",
                        key=f"brain.planner.{pk}",
                        message=f"Unknown key '{pk}' in '[brain.planner]'.",
                        expected="known key",
                        received=pk,
                        remediation="Remove unknown key.",
                    )
                )
        for pk, pv in def_planner.items():
            if pk not in br_planner:
                issues.append(
                    ValidationIssue(
                        code="MISSING_KEY",
                        key=f"brain.planner.{pk}",
                        message=f"Missing required key 'brain.planner.{pk}'.",
                        expected=type(pv).__name__,
                        received="missing",
                        remediation=f"Add '{pk}' to '[brain.planner]'.",
                    )
                )
            elif not _check_type(br_planner[pk], type(pv)):
                issues.append(
                    ValidationIssue(
                        code="INVALID_TYPE",
                        key=f"brain.planner.{pk}",
                        message=f"Invalid type for 'brain.planner.{pk}'.",
                        expected=type(pv).__name__,
                        received=type(br_planner[pk]).__name__,
                        remediation=f"Provide a {type(pv).__name__} value.",
                    )
                )
        if br_planner.get("enabled") is True or br_planner.get("fallback_enabled") is True or str(br_planner.get("provider", "none")).lower() != "none":
            issues.append(
                ValidationIssue(
                    code="SECURITY_POLICY_VIOLATION",
                    key="brain.planner",
                    message="Local AI planner fallback is not implemented in Part 5.1 and cannot be enabled yet.",
                    expected="enabled = false, provider = 'none', fallback_enabled = false",
                    received=f"enabled={br_planner.get('enabled')}, provider={br_planner.get('provider')}, fallback_enabled={br_planner.get('fallback_enabled')}",
                    remediation="Keep [brain.planner] disabled with provider = 'none' until Part 5.2.",
                )
            )

    tools_cfg = data["tools"]
    if tools_cfg["max_mutation_retries"] != 0 or not tools_cfg["reject_unknown_tools"]:
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="tools.reject_unknown_tools",
                message="Unknown tools must be rejected and mutation retries must remain 0.",
                expected="reject_unknown_tools = true, max_mutation_retries = 0",
                received=f"reject={tools_cfg['reject_unknown_tools']}, retries={tools_cfg['max_mutation_retries']}",
                remediation="Keep reject_unknown_tools = true and max_mutation_retries = 0.",
            )
        )
    if not (1024 <= tools_cfg["max_request_bytes"] <= 65536) or not (1 <= tools_cfg["max_timeout_seconds"] <= 60):
        issues.append(
            ValidationIssue(
                code="INVALID_RANGE",
                key="tools.max_request_bytes",
                message="tools.max_request_bytes (1024..65536) or max_timeout_seconds (1..60) out of bounds.",
                expected="bytes 1024..65536, timeout 1..60",
                received=f"{tools_cfg['max_request_bytes']}, {tools_cfg['max_timeout_seconds']}",
                remediation="Keep max_request_bytes = 16384 and max_timeout_seconds = 30.",
            )
        )

    perm_cfg = data["permissions"]
    if (
        perm_cfg["allow_arbitrary_shell"]
        or perm_cfg["allow_arbitrary_python"]
        or perm_cfg["allow_elevated_execution"]
        or not perm_cfg["deny_unknown_permissions"]
        or not perm_cfg["require_confirmation_for_disruptive_actions"]
    ):
        issues.append(
            ValidationIssue(
                code="SECURITY_POLICY_VIOLATION",
                key="permissions",
                message="Unsafe permissions override detected (shell/python/elevation/confirmation bypass forbidden).",
                expected="allow_* = false, deny_unknown_permissions = true, require_confirmation = true",
                received=str(perm_cfg),
                remediation="Restore strict default permission policy flags.",
            )
        )

    # [screen], [screen.uia], [screen.privacy], [screen.execution] (Part 8.1+)
    scr = data.get("screen")
    def_scr = DEFAULT_CONFIG_DICT["screen"]
    if isinstance(scr, dict):
        if scr.get("continuous_capture") or scr.get("save_screenshots") or scr.get("save_observations") or not scr.get("observation_only", True) or scr.get("allow_background_window_observation"):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen", "Unsafe [screen] continuous capture, persistence, or background observation flag.", "observation_only=true, continuous_capture=false, save_screenshots=false, save_observations=false, allow_background_window_observation=false", str(scr), "Restore Part 8.1 observation-only [screen] locks."))
        su = scr.get("uia")
        def_su = def_scr["uia"]
        if not isinstance(su, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.uia", "'[screen.uia]' must be a table.", "table", type(su).__name__, "Add [screen.uia]."))
        else:
            for uk, uv in def_su.items():
                if uk not in su:
                    issues.append(ValidationIssue("MISSING_KEY", f"screen.uia.{uk}", f"Missing key 'screen.uia.{uk}'.", type(uv).__name__, "missing", f"Add '{uk}'."))
                elif not _check_type(su[uk], type(uv)):
                    issues.append(ValidationIssue("INVALID_TYPE", f"screen.uia.{uk}", f"Invalid type for 'screen.uia.{uk}'.", type(uv).__name__, type(su[uk]).__name__, f"Provide a {type(uv).__name__} value."))
            if all(k in su for k in def_su):
                if not (1 <= su["max_depth"] <= 8) or not (1 <= su["max_elements"] <= 300) or not (1 <= su["max_children_per_node"] <= 60) or not (1 <= su["observation_timeout_seconds"] <= 10) or not (1024 <= su["max_response_bytes"] <= 131072):
                    issues.append(ValidationIssue("INVALID_RANGE", "screen.uia", "[screen.uia] traversal bounds exceed hard limits.", "depth 1..8, elements 1..300, children 1..60, timeout 1..10s, bytes <=131072", str(su), "Restore bounded [screen.uia] traversal limits."))
        sp = scr.get("privacy")
        def_sp = def_scr["privacy"]
        if not isinstance(sp, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.privacy", "'[screen.privacy]' must be a table.", "table", type(sp).__name__, "Add [screen.privacy]."))
        else:
            for pk, pv in def_sp.items():
                if pk not in sp:
                    issues.append(ValidationIssue("MISSING_KEY", f"screen.privacy.{pk}", f"Missing key 'screen.privacy.{pk}'.", type(pv).__name__, "missing", f"Add '{pk}'."))
            if all(k in sp for k in def_sp):
                if not sp["require_explicit_observation_request"] or not sp["foreground_only"] or not sp["reject_protected_windows"] or not sp["exclude_password_fields"] or sp["read_editable_values"] or sp["read_document_text"] or sp["persist_raw_tree"] or sp["log_control_contents"] or sp["allow_model_direct_observation"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.privacy", "Unsafe [screen.privacy] sensitive-field or direct-model observation override.", "foreground_only=true, reject_protected_windows=true, exclude_password_fields=true, read_editable_values=false, read_document_text=false, persist_raw_tree=false, log_control_contents=false, allow_model_direct_observation=false", str(sp), "Restore strict [screen.privacy] locks."))
        se = scr.get("execution")
        if not isinstance(se, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.execution", "'[screen.execution]' must be a table.", "table", type(se).__name__, "Add [screen.execution]."))
        else:
            if se.get("enable_uia_set_value"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.execution.enable_uia_set_value", "UIA set_value remains disabled in Part 8.4.", "false", str(se.get("enable_uia_set_value")), "Set enable_uia_set_value=false."))
            if (se.get("enable_semantic_clicking") or se.get("enable_uia_invoke")) and scr.get("observation_only", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.execution", "Semantic clicking / UIA invoke requires [screen].observation_only = false.", "observation_only=false or execution flags=false", str(se), "Keep execution flags false while observation_only=true."))
            if se.get("allow_forced_browser_click") or se.get("allow_arbitrary_javascript") or se.get("allow_automatic_model_execution") or se.get("allow_automatic_capture_escalation") or se.get("max_mutation_retries", 0) != 0:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.execution", "Unsafe [screen.execution] bypass, JS, auto-model, or retry flag.", "allow_forced_browser_click=false, allow_arbitrary_javascript=false, allow_automatic_model_execution=false, allow_automatic_capture_escalation=false, max_mutation_retries=0", str(se), "Restore strict [screen.execution] safety locks."))

        # [screen.browser], [screen.browser.privacy], [screen.browser.execution] (Part 8.2+)
        sb = scr.get("browser")
        def_sb = def_scr["browser"]
        if not isinstance(sb, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.browser", "'[screen.browser]' must be a table.", "table", type(sb).__name__, "Add [screen.browser]."))
        else:
            if not sb.get("observation_only", True) or not sb.get("managed_session_only", True) or not sb.get("require_explicit_observation", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.browser", "Unsafe [screen.browser] observation-only or managed-session override.", "observation_only=true, managed_session_only=true, require_explicit_observation=true", str(sb), "Restore strict [screen.browser] locks."))
            if not (1 <= sb.get("max_elements", 0) <= 200) or not (1 <= sb.get("observation_timeout_seconds", 0) <= 10) or not (1024 <= sb.get("max_response_bytes", 0) <= 131072):
                issues.append(ValidationIssue("INVALID_RANGE", "screen.browser", "[screen.browser] bounds exceed hard limits.", "elements 1..200, timeout 1..10s, bytes <=131072", str(sb), "Restore bounded [screen.browser] limits."))
            sbp = sb.get("privacy")
            def_sbp = def_sb["privacy"]
            if not isinstance(sbp, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.browser.privacy", "'[screen.browser.privacy]' must be a table.", "table", type(sbp).__name__, "Add [screen.browser.privacy]."))
            elif all(k in sbp for k in def_sbp):
                if sbp["read_form_values"] or sbp["read_editable_content"] or sbp["read_hidden_fields"] or sbp["read_browser_storage"] or sbp["allow_cross_origin_frames"] or not sbp["sanitize_urls"] or sbp["persist_page_content"] or sbp["log_raw_page_text"] or sbp["allow_model_direct_observation"]:
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.browser.privacy", "Unsafe [screen.browser.privacy] form value, storage, or persistence flag.", "read_form_values=false, read_editable_content=false, read_hidden_fields=false, read_browser_storage=false, allow_cross_origin_frames=false, sanitize_urls=true, persist_page_content=false, log_raw_page_text=false, allow_model_direct_observation=false", str(sbp), "Restore strict [screen.browser.privacy] locks."))
            sbe = sb.get("execution")
            if not isinstance(sbe, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.browser.execution", "'[screen.browser.execution]' must be a table.", "table", type(sbe).__name__, "Add [screen.browser.execution]."))
            elif sbe.get("enable_semantic_clicking") or sbe.get("allow_arbitrary_javascript") or sbe.get("allow_model_generated_selectors"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.browser.execution", "Browser observation execution/JS flags must remain false in Part 8.2.", "enable_semantic_clicking=false, allow_arbitrary_javascript=false, allow_model_generated_selectors=false", str(sbe), "Disable [screen.browser.execution] mutation flags."))

        # [screen.capture] & [screen.ocr] (Part 8.3+)
        scap = scr.get("capture")
        if not isinstance(scap, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.capture", "'[screen.capture]' must be a table.", "table", type(scap).__name__, "Add [screen.capture]."))
        else:
            if not scap.get("foreground_only", True) or not scap.get("require_explicit_capture", True) or scap.get("allow_full_desktop") or scap.get("allow_background_capture") or scap.get("continuous_capture") or scap.get("save_screenshots"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.capture", "Unsafe [screen.capture] full-desktop, background, continuous, or screenshot persistence flag.", "foreground_only=true, require_explicit_capture=true, allow_full_desktop=false, allow_background_capture=false, continuous_capture=false, save_screenshots=false", str(scap), "Restore strict [screen.capture] privacy locks."))
            if not (65536 <= scap.get("max_capture_pixels", 0) <= 16000000):
                issues.append(ValidationIssue("INVALID_RANGE", "screen.capture.max_capture_pixels", "max_capture_pixels must be 65536..16000000.", "65536..16000000", str(scap.get("max_capture_pixels")), "Restore bounded capture pixel limit."))

        socr = scr.get("ocr")
        if not isinstance(socr, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.ocr", "'[screen.ocr]' must be a table.", "table", type(socr).__name__, "Add [screen.ocr]."))
        else:
            if socr.get("automatic_downloads") or socr.get("use_gpu"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.ocr", "Unsafe [screen.ocr] automatic_downloads or use_gpu flag.", "automatic_downloads=false, use_gpu=false", str(socr), "Restore offline CPU-only OCR locks."))
            if socr.get("language") not in {"eng", "hin", "eng+hin", "hin+eng"}:
                issues.append(ValidationIssue("INVALID_VALUE", "screen.ocr.language", "Unsupported OCR language mode.", "eng|hin|eng+hin|hin+eng", str(socr.get("language")), "Use eng, hin, eng+hin, or hin+eng."))
            sop = socr.get("privacy")
            if not isinstance(sop, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.ocr.privacy", "'[screen.ocr.privacy]' must be a table.", "table", type(sop).__name__, "Add [screen.ocr.privacy]."))
            elif not sop.get("reject_protected_windows", True) or not sop.get("require_verified_capture_scope", True) or sop.get("save_processed_images") or sop.get("save_raw_ocr_output") or sop.get("allow_temporary_image_files") or sop.get("allow_model_direct_observation") or sop.get("allow_cloud_ocr"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.ocr.privacy", "Unsafe [screen.ocr.privacy] persistence, temp-file, cloud, or model-direct flag.", "reject_protected_windows=true, require_verified_capture_scope=true, save_processed_images=false, save_raw_ocr_output=false, allow_temporary_image_files=false, allow_model_direct_observation=false, allow_cloud_ocr=false", str(sop), "Restore strict [screen.ocr.privacy] locks."))

        # [screen.targeting] & [screen.targeting.privacy] (Part 8.4+)
        stgt = scr.get("targeting")
        if not isinstance(stgt, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.targeting", "'[screen.targeting]' must be a table.", "table", type(stgt).__name__, "Add [screen.targeting]."))
        else:
            if stgt.get("allow_fuzzy_execution") or stgt.get("allow_ocr_only_execution") or stgt.get("allow_coordinate_fallback"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.targeting", "Unsafe [screen.targeting] fuzzy, OCR-only, or coordinate fallback execution flag.", "allow_fuzzy_execution=false, allow_ocr_only_execution=false, allow_coordinate_fallback=false", str(stgt), "Restore strict [screen.targeting] locks."))
            stp = stgt.get("privacy")
            if not isinstance(stp, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.targeting.privacy", "'[screen.targeting.privacy]' must be a table.", "table", type(stp).__name__, "Add [screen.targeting.privacy]."))
            elif not stp.get("reject_protected_targets", True) or not stp.get("reject_unknown_sensitive_scope", True) or not stp.get("reject_unapproved_background_targets", True) or stp.get("persist_target_snapshots") or stp.get("log_raw_screen_contents"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.targeting.privacy", "Unsafe [screen.targeting.privacy] target or persistence flag.", "reject_protected_targets=true, reject_unknown_sensitive_scope=true, reject_unapproved_background_targets=true, persist_target_snapshots=false, log_raw_screen_contents=false", str(stp), "Restore strict [screen.targeting.privacy] locks."))

        # [screen.verification], [screen.limitations], [screen.evaluation] (Part 8.5+)
        sver = scr.get("verification")
        if not isinstance(sver, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.verification", "'[screen.verification]' must be a table.", "table", type(sver).__name__, "Add [screen.verification]."))
        else:
            if sver.get("maximum_mutation_retries", 0) != 0:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.verification.maximum_mutation_retries", "Verification must never retry mutations.", "0", str(sver.get("maximum_mutation_retries")), "Set maximum_mutation_retries=0."))
            if not (1 <= sver.get("verification_timeout_seconds", 0) <= sver.get("maximum_verification_timeout_seconds", 10) <= 10):
                issues.append(ValidationIssue("INVALID_RANGE", "screen.verification", "Verification timeouts must be 1..10s.", "1..10", str(sver.get("verification_timeout_seconds")), "Restore bounded verification timeouts."))
            svp = sver.get("privacy")
            if not isinstance(svp, dict):
                issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.verification.privacy", "'[screen.verification.privacy]' must be a table.", "table", type(svp).__name__, "Add [screen.verification.privacy]."))
            elif svp.get("allow_automatic_screenshot_escalation") or svp.get("inspect_new_private_content") or svp.get("persist_raw_observations") or svp.get("log_raw_screen_text") or svp.get("allow_model_generated_predicates"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.verification.privacy", "Unsafe [screen.verification.privacy] escalation, persistence, or predicate flag.", "all false", str(svp), "Restore strict [screen.verification.privacy] locks."))

        slim = scr.get("limitations")
        if not isinstance(slim, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.limitations", "'[screen.limitations]' must be a table.", "table", type(slim).__name__, "Add [screen.limitations]."))
        elif not slim.get("reject_secure_desktops", True) or not slim.get("reject_protected_interfaces", True) or not slim.get("reject_unverified_custom_controls", True) or slim.get("allow_unsafe_coordinate_fallback"):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.limitations", "Unsafe [screen.limitations] protected/custom control bypass.", "reject_*=true, allow_unsafe_coordinate_fallback=false", str(slim), "Restore strict [screen.limitations] locks."))

        seval = scr.get("evaluation")
        if not isinstance(seval, dict):
            issues.append(ValidationIssue("MISSING_OR_INVALID_SECTION", "screen.evaluation", "'[screen.evaluation]' must be a table.", "table", type(seval).__name__, "Add [screen.evaluation]."))
        elif seval.get("save_screenshots"):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "screen.evaluation.save_screenshots", "Evaluation must not save screenshots by default.", "false", str(seval.get("save_screenshots")), "Set save_screenshots=false."))

    # [agent] (Phase 09 Part 9.1+)
    ag = data.get("agent")
    if isinstance(ag, dict):
        if ag.get("max_active_jobs") != 1 or ag.get("max_pending_jobs") != 0:
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent", "Single active job policy must be enforced in Part 9.1.", "max_active_jobs=1, max_pending_jobs=0", str(ag), "Restore max_active_jobs=1 and max_pending_jobs=0."))
        if ag.get("allow_automatic_model_execution") or ag.get("allow_general_multi_step_plans") or ag.get("persist_job_history"):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent", "Unsafe [agent] auto-model execution, multi-step plans, or history persistence flag.", "allow_automatic_model_execution=false, allow_general_multi_step_plans=false, persist_job_history=false", str(ag), "Restore strict [agent] locks."))
        ag_io = ag.get("input_ownership", {})
        if not isinstance(ag_io, dict) or not ag_io.get("exclusive", True):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.input_ownership", "Exclusive desktop input ownership must remain enabled.", "exclusive=true", str(ag_io), "Set agent.input_ownership.exclusive=true."))
        ag_can = ag.get("cancellation", {})
        if not isinstance(ag_can, dict) or ag_can.get("automatic_mutation_retry") or ag_can.get("automatic_job_resume"):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.cancellation", "Automatic mutation retry or job resume must remain false.", "automatic_mutation_retry=false, automatic_job_resume=false", str(ag_can), "Disable automatic retry/resume."))
        ag_es = ag.get("emergency_stop", {})
        if not isinstance(ag_es, dict) or not ag_es.get("latch_until_explicit_reset", True):
            issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.emergency_stop", "Emergency stop must remain latched until explicit reset.", "latch_until_explicit_reset=true", str(ag_es), "Set latch_until_explicit_reset=true."))

        # Part 9.2 multi-step planning & workflow locks
        ag_pl = ag.get("planning", {})
        if isinstance(ag_pl, dict):
            ms = ag_pl.get("max_steps", 8)
            mr = ag_pl.get("max_model_repairs", 1)
            pt = ag_pl.get("planning_timeout_seconds", 30)
            if not isinstance(ms, int) or ms < 1 or ms > 8:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.planning.max_steps", "Multi-step planning max_steps must be between 1 and 8.", "1 <= max_steps <= 8", str(ms), "Set agent.planning.max_steps <= 8."))
            if not isinstance(mr, int) or mr < 0 or mr > 1:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.planning.max_model_repairs", "Model repair attempts must be 0 or 1.", "0 <= max_model_repairs <= 1", str(mr), "Set agent.planning.max_model_repairs <= 1."))
            if not isinstance(pt, int) or pt < 1 or pt > 30:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.planning.planning_timeout_seconds", "Planning timeout must be <= 30s.", "1 <= planning_timeout_seconds <= 30", str(pt), "Set agent.planning.planning_timeout_seconds <= 30."))
            if not ag_pl.get("require_structured_json", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.planning.require_structured_json", "Structured JSON planning is required.", "true", "false", "Set require_structured_json=true."))

        ag_wf = ag.get("workflow", {})
        if isinstance(ag_wf, dict):
            if ag_wf.get("parallel_execution"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.workflow.parallel_execution", "Parallel workflow execution is forbidden in Part 9.2.", "false", "true", "Set agent.workflow.parallel_execution=false."))
            if not ag_wf.get("verify_each_step", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.workflow.verify_each_step", "Step-by-step verification must remain enabled.", "true", "false", "Set agent.workflow.verify_each_step=true."))
            if ag_wf.get("allow_automatic_model_execution"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.workflow.allow_automatic_model_execution", "Automatic model execution must remain disabled.", "false", "true", "Set allow_automatic_model_execution=false."))
            et = ag_wf.get("execution_timeout_seconds", 60)
            jl = ag_wf.get("job_lifetime_seconds", 180)
            if not isinstance(et, int) or et < 1 or et > 60:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.workflow.execution_timeout_seconds", "Workflow execution timeout must be <= 60s.", "1 <= execution_timeout_seconds <= 60", str(et), "Set execution_timeout_seconds <= 60."))
            if not isinstance(jl, int) or jl < 1 or jl > 180:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.workflow.job_lifetime_seconds", "Workflow job lifetime must be <= 180s.", "1 <= job_lifetime_seconds <= 180", str(jl), "Set job_lifetime_seconds <= 180."))

        ag_rt = ag.get("retry", {})
        if isinstance(ag_rt, dict):
            r_step = ag_rt.get("max_retries_per_step", 1)
            r_tot = ag_rt.get("max_total_retries", 2)
            if not isinstance(r_step, int) or r_step < 0 or r_step > 1 or not isinstance(r_tot, int) or r_tot < 0 or r_tot > 2:
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.retry", "Retry budgets must satisfy max_retries_per_step <= 1 and max_total_retries <= 2.", "step<=1, total<=2", str(ag_rt), "Restore retry limits."))
            if not ag_rt.get("retry_read_only_only", True) or not ag_rt.get("never_retry_uncertain_side_effects", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.retry", "Only read-only steps without uncertain side effects may be retried.", "retry_read_only_only=true, never_retry_uncertain_side_effects=true", str(ag_rt), "Restore retry safety flags."))

        ag_rf = ag.get("references", {})
        if isinstance(ag_rf, dict):
            if not ag_rf.get("ephemeral_only", True) or not ag_rf.get("require_verified_source_step", True) or not ag_rf.get("require_dependency_edge", True) or ag_rf.get("allow_unsafe_attributes"):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.references", "Unsafe workflow result reference configuration.", "ephemeral_only=true, require_verified_source_step=true, require_dependency_edge=true, allow_unsafe_attributes=false", str(ag_rf), "Restore strict [agent.references] locks."))

        # Part 9.3 short-term conversational context locks
        ag_ctx = ag.get("context", {})
        if isinstance(ag_ctx, dict):
            if not ag_ctx.get("ephemeral_only", True):
                issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.context.ephemeral_only", "Short-term conversational context must remain ephemeral in Part 9.3.", "true", "false", "Set agent.context.ephemeral_only=true."))
            ttl = ag_ctx.get("ttl_seconds", 120)
            max_lt = ag_ctx.get("max_lifetime_seconds", 300)
            if not isinstance(ttl, int) or ttl < 5 or ttl > 600:
                issues.append(ValidationIssue("INVALID_CONFIG_VALUE", "agent.context.ttl_seconds", "Context TTL must be between 5 and 600 seconds.", "5 <= ttl_seconds <= 600", str(ttl), "Set ttl_seconds within 5..600."))
            if not isinstance(max_lt, int) or max_lt < ttl or max_lt > 900:
                issues.append(ValidationIssue("INVALID_CONFIG_VALUE", "agent.context.max_lifetime_seconds", "Context max_lifetime_seconds must be >= ttl_seconds and <= 900.", "ttl <= max_lifetime <= 900", str(max_lt), "Set max_lifetime_seconds properly."))
            c_fr = ag_ctx.get("freshness", {})
            if isinstance(c_fr, dict):
                if c_fr.get("allow_stale_coordinates") or not c_fr.get("require_fresh_target_resolution", True) or not c_fr.get("require_verified_results", True):
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.context.freshness", "Stale coordinates or unverified context targets are forbidden.", "allow_stale_coordinates=false, require_fresh_target_resolution=true, require_verified_results=true", str(c_fr), "Restore strict [agent.context.freshness] locks."))
            c_pr = ag_ctx.get("privacy", {})
            if isinstance(c_pr, dict):
                if c_pr.get("store_raw_audio") or c_pr.get("store_screenshots") or c_pr.get("store_full_dom") or c_pr.get("store_sensitive_fields"):
                    issues.append(ValidationIssue("SECURITY_POLICY_VIOLATION", "agent.context.privacy", "Storing raw audio, screenshots, full DOM, or sensitive fields in context is forbidden.", "all false", str(c_pr), "Set all [agent.context.privacy] flags to false."))

    # Advisory warnings for unimplemented future features enabled in config
    for feat in FUTURE_FEATURE_SECTIONS:
        if data[feat].get("enabled") is True:
            issues.append(
                ValidationIssue(
                    code="UNIMPLEMENTED_FEATURE_ENABLED",
                    key=f"{feat}.enabled",
                    message=f"'{feat}' is enabled in config, but this module is not implemented yet in Phase 01.",
                    expected="false (for Phase 01)",
                    received="true",
                    remediation=f"Keep {feat}.enabled = false until its phase is implemented.",
                    severity="warning",
                )
            )

    errors = [i for i in issues if i.severity == "error"]
    if errors and raise_on_error:
        raise ConfigurationValidationError(errors)

    return issues
