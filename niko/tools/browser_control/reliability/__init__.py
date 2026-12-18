"""Network diagnostics, failure classification, recovery, and manual handover package."""

from niko.tools.browser_control.reliability.connectivity_probe import (
    NetworkDiagnosticsService,
)
from niko.tools.browser_control.reliability.errors import (
    RELIABILITY_ERROR_CODES,
    BrowserFailureError,
    DnsError,
    NetworkError,
    TlsSecurityError,
    TransportError,
    WebsiteAccessRestrictionError,
)
from niko.tools.browser_control.reliability.exception_mapper import (
    map_native_browser_exception,
)
from niko.tools.browser_control.reliability.failure_classifier import classify_failure
from niko.tools.browser_control.reliability.failure_formatter import (
    format_failure_message,
)
from niko.tools.browser_control.reliability.handover import ManualHandoverManager
from niko.tools.browser_control.reliability.http_classifier import classify_http_status
from niko.tools.browser_control.reliability.models import (
    BrowserFailure,
    ConnectivityClassification,
    FailureCategory,
    FailureEvidence,
    HandoverState,
    ManualHandover,
    NetworkObservation,
    OperationStage,
    PageStateClassification,
    RecoveryDecision,
    RecoveryDecisionType,
)
from niko.tools.browser_control.reliability.network_state import inspect_local_interfaces
from niko.tools.browser_control.reliability.page_state_classifier import (
    classify_page_state,
)
from niko.tools.browser_control.reliability.recovery_policy import (
    evaluate_recovery_policy,
)
from niko.tools.browser_control.reliability.retry_policy import execute_bounded_read_only
from niko.tools.browser_control.reliability.session_recovery import (
    BrowserReliabilityCoordinator,
)

__all__ = [
    "BrowserFailure",
    "BrowserFailureError",
    "BrowserReliabilityCoordinator",
    "ConnectivityClassification",
    "DnsError",
    "FailureCategory",
    "FailureEvidence",
    "HandoverState",
    "ManualHandover",
    "ManualHandoverManager",
    "NetworkDiagnosticsService",
    "NetworkError",
    "NetworkObservation",
    "OperationStage",
    "PageStateClassification",
    "RELIABILITY_ERROR_CODES",
    "RecoveryDecision",
    "RecoveryDecisionType",
    "TlsSecurityError",
    "TransportError",
    "WebsiteAccessRestrictionError",
    "classify_failure",
    "classify_http_status",
    "classify_page_state",
    "evaluate_recovery_policy",
    "execute_bounded_read_only",
    "format_failure_message",
    "inspect_local_interfaces",
    "map_native_browser_exception",
]
