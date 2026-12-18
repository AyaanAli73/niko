"""Deterministic expected-versus-observed state comparison (Part 8.5)."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlsplit

from jarvis_lite.vision.verification.models import (
    ComparisonOperator,
    ComparisonStatus,
    ExpectedState,
    UrlComparisonMode,
    VerificationEvidenceRecord,
)


def strict_url_matches(expected_url: str, observed_url: str, mode: UrlComparisonMode) -> bool:
    """Strict origin/path/scheme URL comparison; never uses unsafe substring matching."""
    if not expected_url or not observed_url:
        return False
    e = urlsplit(expected_url.strip())
    o = urlsplit(observed_url.strip())
    if not e.scheme or not o.scheme or e.scheme.lower() != o.scheme.lower():
        return False
    if (e.hostname or "").lower() != (o.hostname or "").lower():
        return False
    if (e.port or None) != (o.port or None):
        return False

    if mode == UrlComparisonMode.EXACT:
        return expected_url.strip() == observed_url.strip()
    if mode in {UrlComparisonMode.APPROVED_ORIGIN_AND_PATH, UrlComparisonMode.APPROVED_REDIRECT_CHAIN}:
        e_path = (e.path or "/").rstrip("/") or "/"
        o_path = (o.path or "/").rstrip("/") or "/"
        return e_path == o_path
    if mode == UrlComparisonMode.TRUSTED_PROVIDER_CANONICAL_ID:
        return e.path == o.path and e.query == o.query
    return False


def compare_expected_state(
    *,
    expectation: ExpectedState,
    observed_value: Any,
    observation_id: str = "",
    observed_property: str = "",
    freshness_status: str = "FRESH",
    identity_status: str = "VERIFIED",
    privacy_status: str = "ALLOWED",
    warnings: tuple[str, ...] = (),
) -> VerificationEvidenceRecord:
    """Compare one ExpectedState against fresh observed evidence deterministically."""
    ev_id = f"ev-{uuid.uuid4().hex[:10]}"
    prop_name = observed_property or expectation.expectation_kind.value

    if privacy_status in {"OUT_OF_SCOPE", "RESTRICTED"}:
        return VerificationEvidenceRecord(
            evidence_id=ev_id,
            expectation_id=expectation.expectation_id,
            observation_id=observation_id,
            source_backend=expectation.required_backend,
            target_identity=expectation.target_identity,
            observed_property=prop_name,
            observed_value=None,
            freshness_status=freshness_status,
            identity_status=identity_status,
            comparison_status=ComparisonStatus.OUT_OF_SCOPE,
            privacy_status=privacy_status,
            warnings=warnings,
        )

    if freshness_status != "FRESH":
        return VerificationEvidenceRecord(
            evidence_id=ev_id,
            expectation_id=expectation.expectation_id,
            observation_id=observation_id,
            source_backend=expectation.required_backend,
            target_identity=expectation.target_identity,
            observed_property=prop_name,
            observed_value=observed_value,
            freshness_status=freshness_status,
            identity_status=identity_status,
            comparison_status=ComparisonStatus.STALE,
            privacy_status=privacy_status,
            warnings=warnings,
        )

    if identity_status == "MISMATCH":
        return VerificationEvidenceRecord(
            evidence_id=ev_id,
            expectation_id=expectation.expectation_id,
            observation_id=observation_id,
            source_backend=expectation.required_backend,
            target_identity=expectation.target_identity,
            observed_property=prop_name,
            observed_value=observed_value,
            freshness_status=freshness_status,
            identity_status=identity_status,
            comparison_status=ComparisonStatus.MISMATCH,
            privacy_status=privacy_status,
            warnings=warnings,
        )

    op = expectation.comparison_operator
    exp = expectation.expected_value

    if op == ComparisonOperator.PRESENT:
        status = ComparisonStatus.MATCH if bool(observed_value) else (
            ComparisonStatus.UNKNOWN if observed_value is None else ComparisonStatus.MISMATCH
        )
    elif op == ComparisonOperator.ABSENT:
        status = ComparisonStatus.UNKNOWN if observed_value is None else (
            ComparisonStatus.MATCH if not bool(observed_value) else ComparisonStatus.MISMATCH
        )
    elif observed_value is None:
        status = ComparisonStatus.UNKNOWN
    elif op == ComparisonOperator.EQUALS:
        status = ComparisonStatus.MATCH if observed_value == exp else ComparisonStatus.MISMATCH
    elif op == ComparisonOperator.NOT_EQUALS:
        status = ComparisonStatus.MATCH if observed_value != exp else ComparisonStatus.MISMATCH
    elif op == ComparisonOperator.BOOLEAN_EQUALS:
        if not isinstance(exp, bool) or not isinstance(observed_value, bool):
            status = ComparisonStatus.UNSUPPORTED
        else:
            status = ComparisonStatus.MATCH if observed_value is exp else ComparisonStatus.MISMATCH
    elif op == ComparisonOperator.INTEGER_EQUALS:
        if isinstance(exp, bool) or isinstance(observed_value, bool):
            status = ComparisonStatus.UNSUPPORTED
        else:
            try:
                status = ComparisonStatus.MATCH if int(observed_value) == int(exp) else ComparisonStatus.MISMATCH
            except (TypeError, ValueError):
                status = ComparisonStatus.UNSUPPORTED
    elif op == ComparisonOperator.ENUM_EQUALS:
        status = ComparisonStatus.MATCH if str(observed_value).upper() == str(exp).upper() else ComparisonStatus.MISMATCH
    elif op == ComparisonOperator.APPROVED_URL_MATCH:
        status = (
            ComparisonStatus.MATCH
            if strict_url_matches(str(exp), str(observed_value), expectation.url_mode)
            else ComparisonStatus.MISMATCH
        )
    elif op == ComparisonOperator.TRUSTED_IDENTITY_MATCH:
        status = ComparisonStatus.MATCH if str(observed_value) == str(exp) else ComparisonStatus.MISMATCH
    else:
        status = ComparisonStatus.UNSUPPORTED

    return VerificationEvidenceRecord(
        evidence_id=ev_id,
        expectation_id=expectation.expectation_id,
        observation_id=observation_id,
        source_backend=expectation.required_backend,
        target_identity=expectation.target_identity,
        observed_property=prop_name,
        observed_value=observed_value,
        freshness_status=freshness_status,
        identity_status=identity_status,
        comparison_status=status,
        privacy_status=privacy_status,
        warnings=warnings,
    )
