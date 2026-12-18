"""Trusted execution context constructed exclusively by application services."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from jarvis_lite.config.schema import EffectiveConfigSnapshot
from jarvis_lite.core.resource_budget import ResourceBudgetManager
from jarvis_lite.tools.confirmation import ToolConfirmationCoordinator
from jarvis_lite.tools.contracts import TrustedInputSource
from jarvis_lite.tools.permissions import ToolPermissionService


@dataclass
class ExecutionContext:
    """Trusted server-side execution metadata; never parsed from caller JSON."""

    session_id: str
    input_source: TrustedInputSource
    authenticated_local_session: bool = True
    user_authorization: bool = False
    config_snapshot: EffectiveConfigSnapshot | None = None
    permission_service: ToolPermissionService = field(default_factory=ToolPermissionService)
    confirmation_service: ToolConfirmationCoordinator = field(default_factory=ToolConfirmationCoordinator)
    cancellation_token: threading.Event = field(default_factory=threading.Event)
    deadline_monotonic: float | None = None
    resource_manager: ResourceBudgetManager | None = None
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("jarvis_lite.tools"))
    services: dict[str, Any] = field(default_factory=dict)

    def remaining_seconds(self) -> float | None:
        if self.deadline_monotonic is None:
            return None
        return max(0.0, self.deadline_monotonic - time.monotonic())


def create_trusted_context(
    *,
    session_id: str,
    input_source: TrustedInputSource = TrustedInputSource.CLI_INTERACTIVE,
    config_snapshot: EffectiveConfigSnapshot | None = None,
    permission_service: ToolPermissionService | None = None,
    confirmation_service: ToolConfirmationCoordinator | None = None,
    cancellation_token: threading.Event | None = None,
    logger: logging.Logger | None = None,
    services: dict[str, Any] | None = None,
    authenticated_local_session: bool = True,
) -> ExecutionContext:
    rm: ResourceBudgetManager | None = None
    if config_snapshot is not None:
        rm = ResourceBudgetManager(config_snapshot.config.performance)
    return ExecutionContext(
        session_id=session_id,
        input_source=input_source,
        authenticated_local_session=authenticated_local_session,
        user_authorization=(
            input_source
            in {
                TrustedInputSource.CLI_INTERACTIVE,
                TrustedInputSource.CLI_ONESHOT,
                TrustedInputSource.VOICE,
                TrustedInputSource.DESKTOP_GUI,
                TrustedInputSource.TRUSTED_APPLICATION_SERVICE,
            }
        ),
        config_snapshot=config_snapshot,
        permission_service=permission_service or ToolPermissionService(),
        confirmation_service=confirmation_service or ToolConfirmationCoordinator(),
        cancellation_token=cancellation_token or threading.Event(),
        resource_manager=rm,
        logger=logger or logging.getLogger("jarvis_lite.tools"),
        services=services if services is not None else {},
    )
