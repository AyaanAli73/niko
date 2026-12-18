# Screen Verification Architecture (Phase 08, Part 8.5)

## Overview
`jarvis_lite/vision/verification/` provides deterministic pre-action baseline checks and bounded post-action state verification without repeating mutations (`maximum_mutation_retries = 0`).

## Typed Contracts
- `ExpectedState` (`ExpectationKind`, `ComparisonOperator`, `UrlComparisonMode`)
- `VerificationEvidenceRecord` (`ComparisonStatus`: `MATCH`, `MISMATCH`, `UNKNOWN`, `STALE`, `OUT_OF_SCOPE`, `UNSUPPORTED`)
- `VerificationResult` (`VERIFIED`, `ALREADY_IN_REQUESTED_STATE`, `UNVERIFIED`, `PARTIALLY_EXECUTED`, `TIMEOUT`, `CANCELLED`, `TARGET_CHANGED`)

## Guarantees
- Pre-action baseline distinguishes `ALREADY_IN_REQUESTED_STATE` (skipping redundant clicks).
- Bounded polling (`verification_timeout_seconds=3`, `maximum_observation_attempts=8`) handles delayed transitions without retrying clicks.
- Strict origin/path URL matching (`strict_url_matches`) prevents malicious subdomain/substring bypasses.
