"""Part 7.3 Personality & Evidence-Based Multilingual Response Management."""

from jarvis_lite.responses.models import (
    ErrorCatalogEntry,
    PersonalityPreset,
    ResponseContext,
    ResponseKind,
    ResponseMessage,
    ResponseTemplate,
    TemplateVariant,
)
from jarvis_lite.responses.personality_registry import (
    SPEECH_SPEED_PRESETS,
    PersonalityRegistry,
    map_kokoro_speed_to_sapi_rate,
    resolve_address_tokens,
    resolve_speech_speed,
    validate_custom_address,
)
from jarvis_lite.responses.response_service import ResponseService
from jarvis_lite.responses.result_adapter import (
    ERROR_CATALOG,
    adapt_action_result,
    adapt_command_result,
    is_confirmation_expired,
    sanitize_untrusted_text,
)
from jarvis_lite.responses.template_registry import (
    ResponseVariationSelector,
    TemplateRegistry,
    render_safe_template,
)

__all__ = [
    "ERROR_CATALOG",
    "SPEECH_SPEED_PRESETS",
    "ErrorCatalogEntry",
    "PersonalityPreset",
    "PersonalityRegistry",
    "ResponseContext",
    "ResponseKind",
    "ResponseMessage",
    "ResponseService",
    "ResponseTemplate",
    "ResponseVariationSelector",
    "TemplateRegistry",
    "TemplateVariant",
    "adapt_action_result",
    "adapt_command_result",
    "is_confirmation_expired",
    "map_kokoro_speed_to_sapi_rate",
    "render_safe_template",
    "resolve_address_tokens",
    "resolve_speech_speed",
    "sanitize_untrusted_text",
    "validate_custom_address",
]
