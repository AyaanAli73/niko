"""Typed presentation contracts for JARVIS Lite Part 7.3 personality & response management."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


class ResponseKind(str, Enum):
    GREETING = "GREETING"
    ACKNOWLEDGEMENT = "ACKNOWLEDGEMENT"
    PROCESSING = "PROCESSING"
    VERIFIED_SUCCESS = "VERIFIED_SUCCESS"
    ALREADY_COMPLETED = "ALREADY_COMPLETED"
    REQUEST_SUBMITTED = "REQUEST_SUBMITTED"
    PARTIAL_SUCCESS = "PARTIAL_SUCCESS"
    UNVERIFIED_RESULT = "UNVERIFIED_RESULT"
    INFORMATION = "INFORMATION"
    CLARIFICATION = "CLARIFICATION"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    FEATURE_UNAVAILABLE = "FEATURE_UNAVAILABLE"
    RESOURCE_BLOCKED = "RESOURCE_BLOCKED"
    ERROR = "ERROR"
    CANCELLED = "CANCELLED"
    SHUTDOWN = "SHUTDOWN"


@dataclass(frozen=True)
class PersonalityPreset:
    preset_id: str
    display_name: str
    description: str
    default_addressing_style: str = "sir"
    uses_acknowledgements: bool = True
    supports_variation: bool = True
    formality: str = "polite_formal"
    verbosity_default: str = "balanced"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TemplateVariant:
    display_template: str
    speech_template: str


@dataclass(frozen=True)
class ResponseTemplate:
    template_id: str
    response_kind: ResponseKind
    personality: str
    locale: str
    operation_family: str = "default"
    required_facts: tuple[str, ...] = ()
    variants: tuple[TemplateVariant, ...] = ()


@dataclass(frozen=True)
class ErrorCatalogEntry:
    error_code: str
    user_en: str
    user_hi: str
    user_hinglish: str
    next_step_en: str
    next_step_hi: str
    next_step_hinglish: str


@dataclass(frozen=True)
class ResponseContext:
    request_id: str = field(default_factory=lambda: f"req_{uuid.uuid4().hex[:10]}")
    session_id: str = ""
    source_result_id: str = ""
    input_source: str = "CLI_INTERACTIVE"
    preferred_language: str = "hinglish"
    personality_id: str = "classic_jarvis"
    addressing_style: str = "sir"
    custom_address: str = ""
    verbosity: str = "balanced"
    speech_enabled: bool = False
    configuration_generation: int = 1


@dataclass(frozen=True)
class ResponseMessage:
    response_id: str
    request_id: str
    response_kind: ResponseKind
    template_id: str
    source_status: str
    source_outcome: str
    display_text: str
    speech_text: str
    language: str
    personality_id: str
    voice_preset_id: str = ""
    verified_facts: dict[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    requires_confirmation: bool = False
    speech_eligible: bool = True
    configuration_generation: int = 1
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def to_safe_dict(self, *, include_text: bool = True) -> dict[str, Any]:
        d: dict[str, Any] = {
            "response_id": self.response_id,
            "request_id": self.request_id,
            "response_kind": self.response_kind.value,
            "template_id": self.template_id,
            "source_status": self.source_status,
            "source_outcome": self.source_outcome,
            "language": self.language,
            "personality_id": self.personality_id,
            "voice_preset_id": self.voice_preset_id,
            "warnings": list(self.warnings),
            "requires_confirmation": self.requires_confirmation,
            "speech_eligible": self.speech_eligible,
            "configuration_generation": self.configuration_generation,
            "created_at": self.created_at,
        }
        if include_text:
            d["display_text"] = self.display_text
            d["speech_text"] = self.speech_text
            d["verified_facts"] = dict(self.verified_facts)
        return d
