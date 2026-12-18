"""Native Windows UI Automation helpers for Part 8.1."""

from niko.vision.windows.bounds_validator import validate_physical_bounds
from niko.vision.windows.com_worker import UiaComWorker
from niko.vision.windows.control_mapper import UIA_CONTROL_TYPE_MAP, map_uia_control_type
from niko.vision.windows.foreground_resolver import (
    ForegroundTargetResolver,
    ResolvedForegroundTarget,
)
from niko.vision.windows.tree_walker import (
    TraversalBudgets,
    TraversalResult,
    UIAElementAdapter,
    traverse_uia_tree,
)
from niko.vision.windows.uia_backend import (
    ComtypesElementAdapter,
    WindowsUiaBackend,
    probe_uia_availability,
)

__all__ = [
    "ComtypesElementAdapter",
    "ForegroundTargetResolver",
    "ResolvedForegroundTarget",
    "TraversalBudgets",
    "TraversalResult",
    "UIAElementAdapter",
    "UIA_CONTROL_TYPE_MAP",
    "UiaComWorker",
    "WindowsUiaBackend",
    "map_uia_control_type",
    "probe_uia_availability",
    "traverse_uia_tree",
    "validate_physical_bounds",
]
