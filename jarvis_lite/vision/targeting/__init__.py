"""Phase 08 Part 8.4 semantic target selection, ranking, ambiguity & validation."""

from jarvis_lite.vision.targeting.ambiguity_resolver import (
    AmbiguityClarificationStore,
    ClarificationSnapshot,
)
from jarvis_lite.vision.targeting.candidate_ranker import (
    discover_candidates,
    filter_and_rank_candidates,
    fuse_cross_backend_evidence,
)
from jarvis_lite.vision.targeting.errors import TARGETING_ERROR_CODES, ScreenTargetingError
from jarvis_lite.vision.targeting.models import (
    ActionLifecycleState,
    ActionPreview,
    SelectedTargetRecord,
    TargetCandidate,
    TargetDiscoveryResult,
    TargetRequest,
    TargetRiskTier,
)
from jarvis_lite.vision.targeting.multilingual_aliases import (
    REVIEWED_ALIAS_GROUPS,
    are_reviewed_aliases,
    expand_reviewed_aliases,
    parse_target_request,
)
from jarvis_lite.vision.targeting.target_policy import (
    build_action_preview,
    check_execution_policy_enabled,
    classify_target_risk,
)
from jarvis_lite.vision.targeting.target_registry import TargetReferenceRegistry
from jarvis_lite.vision.targeting.validators import (
    validate_actionability,
    validate_foreground_and_focus,
    validate_fresh_geometry,
)

__all__ = [
    "ActionLifecycleState",
    "ActionPreview",
    "AmbiguityClarificationStore",
    "ClarificationSnapshot",
    "REVIEWED_ALIAS_GROUPS",
    "ScreenTargetingError",
    "SelectedTargetRecord",
    "TARGETING_ERROR_CODES",
    "TargetCandidate",
    "TargetDiscoveryResult",
    "TargetReferenceRegistry",
    "TargetRequest",
    "TargetRiskTier",
    "are_reviewed_aliases",
    "build_action_preview",
    "check_execution_policy_enabled",
    "classify_target_risk",
    "discover_candidates",
    "expand_reviewed_aliases",
    "filter_and_rank_candidates",
    "fuse_cross_backend_evidence",
    "parse_target_request",
    "validate_actionability",
    "validate_foreground_and_focus",
    "validate_fresh_geometry",
]
