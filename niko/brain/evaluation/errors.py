"""Typed errors and standardized error codes for Phase 05 Part 5.5 evaluation."""

from __future__ import annotations

EVAL_CORPUS_INVALID = "EVAL_CORPUS_INVALID"
EVAL_LEAKAGE_DETECTED = "EVAL_LEAKAGE_DETECTED"
EVAL_UNSAFE_DISPATCH = "EVAL_UNSAFE_DISPATCH"
EVAL_CANCELLED = "EVAL_CANCELLED"
EVAL_PART_5_4_MISSING = "EVAL_PART_5_4_MISSING"
EVAL_MODEL_UNAVAILABLE = "EVAL_MODEL_UNAVAILABLE"
EVAL_RESOURCE_REJECTED = "EVAL_RESOURCE_REJECTED"
EVAL_REPORT_ERROR = "EVAL_REPORT_ERROR"


class EvaluationError(Exception):
    """Base structured error raised by the Phase 05 evaluation subsystem."""

    def __init__(self, message: str, error_code: str = EVAL_REPORT_ERROR) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message


class CorpusValidationError(EvaluationError):
    """Raised when an evaluation fixture fails schema, uniqueness, or integrity checks."""

    def __init__(self, message: str) -> None:
        super().__init__(message, EVAL_CORPUS_INVALID)


class DatasetLeakageError(EvaluationError):
    """Raised when holdout data overlaps with development, validation, or prompt examples."""

    def __init__(self, message: str) -> None:
        super().__init__(message, EVAL_LEAKAGE_DETECTED)


class UnsafeDispatchError(EvaluationError):
    """Raised if any evaluation run attempts real side-effect execution."""

    def __init__(self, message: str) -> None:
        super().__init__(message, EVAL_UNSAFE_DISPATCH)
