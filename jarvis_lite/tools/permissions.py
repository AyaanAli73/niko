"""Centralized permission policy and authorization evaluation service."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.tools.contracts import (
    ToolDefinition,
    ToolRiskLevel,
    TrustedInputSource,
)

KNOWN_PERMISSIONS = frozenset(
    {
        "applications.launch",
        "windows.inspect",
        "windows.manage",
        "windows.close",
        "input.mouse",
        "input.keyboard",
        "audio.read",
        "audio.modify",
        "display.modify",
        "media.control",
        "power.read",
        "power.modify",
        "browser.launch",
        "browser.navigate",
        "browser.inspect",
        "browser.close",
        "browser.open_external",
        "browser.local_development",
        "browser.search",
        "browser.search.google",
        "browser.search.youtube",
        "browser.search.inspect",
        "browser.search.repeat",
        "browser.media.inspect",
        "browser.media.playback",
        "browser.media.fullscreen",
        "browser.media.volume",
        "browser.media.seek",
        "browser.media.speed",
        "browser.tabs.inspect",
        "browser.tabs.create",
        "browser.tabs.select",
        "browser.tabs.close",
        "browser.history.navigate",
        "browser.dom.select",
        "network.read",
        "network.diagnose",
        "files.roots_inspect",
        "files.search",
        "files.directory_list",
        "files.metadata_inspect",
        "files.context_manage",
        "files.create_folder",
        "files.create_file",
        "files.rename_file",
        "files.rename_folder",
        "files.mutations_inspect",
        "files.content_read",
        "files.content_initialize",
        "files.content_append",
        "files.content_edit",
        "files.content_replace",
        "text.gui_insert",
        "text.clipboard_paste",
        "documents.open",
        "documents.metadata.inspect",
        "documents.pdf.inspect",
        "documents.pdf.extract_text",
        "documents.pdf.search_text",
        "workflows.inspect",
        "workflows.preview",
        "workflows.run",
        "workflows.resume",
        "workflows.undo",
        "diagnostics.read",
        "system.read",
        "automation.stop",
        "vision.status",
        "vision.observe",
        "vision.context_manage",
        "vision.browser_status",
        "vision.browser_observe",
        "vision.browser_context_manage",
        "vision.ocr_status",
        "vision.ocr_observe",
        "vision.ocr_context_manage",
        "vision.target_find",
        "vision.target_inspect",
        "vision.action_preview",
        "vision.click_target",
        "vision.activate_target",
        "vision.target_context_manage",
        "agent.status",
        "agent.cancel",
        "agent.emergency_stop",
        "agent.reset_emergency_stop",
    }
)

INTERACTIVE_DIRECT_SOURCES = frozenset(
    {
        TrustedInputSource.CLI_INTERACTIVE,
        TrustedInputSource.CLI_ONESHOT,
        TrustedInputSource.VOICE,
        TrustedInputSource.DESKTOP_GUI,
        TrustedInputSource.TRUSTED_APPLICATION_SERVICE,
        TrustedInputSource.INTERNAL_TEST,
    }
)


@dataclass(frozen=True)
class PermissionDecision:
    """Structured result of evaluating tool permissions before execution."""

    allowed: bool
    decision: str  # ALLOW, DENY, REQUIRE_CONFIRMATION, DEFER
    requires_confirmation: bool
    reason_code: str | None
    safe_message: str
    applicable_policy: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ToolPermissionService:
    """Centralized, fail-closed permission evaluator for registered JARVIS tools."""

    def evaluate(
        self,
        definition: ToolDefinition,
        *,
        config: JarvisConfig | None,
        input_source: TrustedInputSource,
        dry_run: bool = False,
        deny_unknown_permissions: bool = True,
    ) -> PermissionDecision:
        # 1. Fail closed on unknown permissions declared in metadata
        for perm in definition.required_permissions:
            if perm not in KNOWN_PERMISSIONS and deny_unknown_permissions:
                return PermissionDecision(
                    allowed=False,
                    decision="DENY",
                    requires_confirmation=False,
                    reason_code="PERMISSION_DENIED",
                    safe_message=f"Tool '{definition.tool_id}' declares unrecognized permission '{perm}'.",
                    applicable_policy="deny_unknown_permissions",
                )

        # 2. Restricted classification is forbidden unless explicit non-destructive handling applies
        if definition.risk_level == ToolRiskLevel.RESTRICTED:
            return PermissionDecision(
                allowed=False,
                decision="DENY",
                requires_confirmation=True,
                reason_code="PERMISSION_DENIED",
                safe_message=f"Tool '{definition.tool_id}' is classified RESTRICTED and blocked by policy.",
                applicable_policy="restricted_operation_policy",
            )

        # 3. Security configuration sanity guard
        if config is not None:
            if (
                config.automation.allow_arbitrary_shell
                or config.automation.allow_elevated_execution
                or config.security.allow_arbitrary_command_execution
                or config.security.allow_elevated_execution
            ):
                return PermissionDecision(
                    allowed=False,
                    decision="DENY",
                    requires_confirmation=False,
                    reason_code="UNSAFE_OPERATION",
                    safe_message="Unsafe shell or elevated execution configuration detected.",
                    applicable_policy="security_invariant",
                )

        # 4. Future AI / automated workflows cannot silently trigger disruptive actions without direct user confirmation
        if input_source in {TrustedInputSource.LOCAL_AI, TrustedInputSource.WORKFLOW}:
            if definition.risk_level == ToolRiskLevel.DISRUPTIVE and not dry_run:
                return PermissionDecision(
                    allowed=False,
                    decision="REQUIRE_CONFIRMATION",
                    requires_confirmation=True,
                    reason_code="CONFIRMATION_REQUIRED",
                    safe_message=f"AI/workflow callers cannot execute disruptive tool '{definition.tool_id}' without user confirmation.",
                    applicable_policy="ai_provenance_boundary",
                )

        # 5. Disruptive actions require explicit confirmation (handled cleanly via domain/tool confirmation coordinator)
        needs_conf = definition.confirmation_policy.always_required
        return PermissionDecision(
            allowed=True,
            decision="ALLOW",
            requires_confirmation=needs_conf,
            reason_code=None,
            safe_message="Permission policy satisfied.",
            applicable_policy="tool_permission_policy",
        )
