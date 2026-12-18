"""Explicit application lifecycle states."""

from __future__ import annotations

from enum import Enum


class LifecycleState(str, Enum):
    """States for JarvisApplication initialization, execution, and shutdown."""

    CREATED = "CREATED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"
