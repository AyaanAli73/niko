"""Evidence-based result adapter & error catalog mapping ToolExecutor/Command results safely."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from jarvis_lite.commands.models import CommandResult, CommandResultStatus
from jarvis_lite.responses.models import ErrorCatalogEntry, ResponseKind
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, CleanupState

_PRIVATE_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"'<>|*?]+")
_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):.*", re.DOTALL)
_TAG_STRIP_RE = re.compile(r"<\s*/?\s*(?:speak|voice|prosody|break|say-as|phoneme|sub|audio|emphasis|\?xml|script)\b[^>]*>", re.IGNORECASE)

ERROR_CATALOG: dict[str, ErrorCatalogEntry] = {
    "MICROPHONE_UNAVAILABLE": ErrorCatalogEntry(
        error_code="MICROPHONE_UNAVAILABLE",
        user_en="Microphone is currently unavailable.",
        user_hi="माइक्रोफ़ोन अभी उपलब्ध नहीं है।",
        user_hinglish="Microphone abhi available nahi hai.",
        next_step_en="Check your input device selection.",
        next_step_hi="अपना इनपुट डिवाइस चयन जाँचें।",
        next_step_hinglish="Input device selection check kijiye.",
    ),
    "LOCAL_AI_UNAVAILABLE": ErrorCatalogEntry(
        error_code="LOCAL_AI_UNAVAILABLE",
        user_en="Local AI model could not be loaded. Basic commands remain available.",
        user_hi="लोकल एआई मॉडल लोड नहीं हो पाया। सामान्य कमांड अभी भी उपलब्ध हैं।",
        user_hinglish="Local AI model load nahi ho paya. Basic commands abhi bhi available hain.",
        next_step_en="Check local model assets or continue using built-in commands.",
        next_step_hi="लोकल मॉडल फ़ाइलें जाँचें या सामान्य कमांड का उपयोग करें।",
        next_step_hinglish="Model files check karein ya built-in commands use karein.",
    ),
    "TTS_HINDI_SAPI_UNAVAILABLE": ErrorCatalogEntry(
        error_code="TTS_HINDI_SAPI_UNAVAILABLE",
        user_en="No Hindi desktop speech voice is available; keeping text output.",
        user_hi="विंडोज़ पर हिंदी आवाज़ उपलब्ध नहीं है, इसलिए उत्तर टेक्स्ट में दिखाया जा रहा है।",
        user_hinglish="Hindi SAPI voice available nahi hai, isliye text output rakha gaya hai.",
        next_step_en="Use Kokoro ONNX for Hindi speech output.",
        next_step_hi="हिंदी आवाज़ के लिए कोकोरो ऑनिक्स सक्षम करें।",
        next_step_hinglish="Hindi speech ke liye Kokoro ONNX use karein.",
    ),
    "TIMEOUT": ErrorCatalogEntry(
        error_code="TIMEOUT",
        user_en="The operation timed out; final state needs verification.",
        user_hi="कार्य का समय समाप्त हो गया; अंतिम स्थिति की पुष्टि आवश्यक है।",
        user_hinglish="Operation timeout ho gaya hai. Final state verify karni hogi.",
        next_step_en="Check the target application before retrying.",
        next_step_hi="दोबारा प्रयास करने से पहले संबंधित ऐप की जाँच करें।",
        next_step_hinglish="Retry karne se pehle application state check kijiye.",
    ),
    "PERMISSION_DENIED": ErrorCatalogEntry(
        error_code="PERMISSION_DENIED",
        user_en="This operation is not permitted under current settings.",
        user_hi="वर्तमान सुरक्षा नीति के अंतर्गत इस कार्य की अनुमति नहीं है।",
        user_hinglish="Is operation ki permission current policy mein approved nahi hai.",
        next_step_en="Enable the required permission explicitly if intended.",
        next_step_hi="यदि आवश्यक हो तो अनुमति स्पष्ट रूप से सक्षम करें।",
        next_step_hinglish="Zaroori ho to permission explicitly approve karein.",
    ),
    "RESOURCE_BLOCKED": ErrorCatalogEntry(
        error_code="RESOURCE_BLOCKED",
        user_en="The operation was paused due to system resource limits.",
        user_hi="सिस्टम संसाधन सीमा के कारण कार्य रोका गया है।",
        user_hinglish="Resource budget limit ke kaaran operation roka gaya hai.",
        next_step_en="Close unused heavy tasks and try again.",
        next_step_hi="अतिरिक्त भारी कार्य बंद करें और पुनः प्रयास करें।",
        next_step_hinglish="Extra heavy tasks band karke dobara try karein.",
    ),
    "TARGET_AMBIGUOUS": ErrorCatalogEntry(
        error_code="TARGET_AMBIGUOUS",
        user_en="Multiple matching targets were found; please clarify which one you want.",
        user_hi="एक से अधिक विकल्प मिले हैं; कृपया स्पष्ट करें कि किसे चुनना है।",
        user_hinglish="Ek se zyada matching options mile hain; please clarify karein.",
        next_step_en="Specify the exact item name.",
        next_step_hi="सटीक नाम बताइए।",
        next_step_hinglish="Exact naam bata dijiye.",
    ),
    "TARGET_CHANGED": ErrorCatalogEntry(
        error_code="TARGET_CHANGED",
        user_en="The target changed before execution, so no changes were applied.",
        user_hi="निष्पादन से पहले लक्ष्य बदल गया, इसलिए कोई बदलाव नहीं किया गया।",
        user_hinglish="Execution se pehle target change ho gaya, isliye change apply nahi hua.",
        next_step_en="Re-inspect the target before continuing.",
        next_step_hi="आगे बढ़ने से पहले लक्ष्य को दोबारा जाँचें।",
        next_step_hinglish="Dobara inspect karke retry karein.",
    ),
}


@dataclass(frozen=True)
class AdaptedResult:
    response_kind: ResponseKind
    operation_family: str
    facts: dict[str, Any]
    source_status: str
    source_outcome: str
    warnings: tuple[str, ...] = ()
    requires_confirmation: bool = False


def sanitize_untrusted_text(raw: str) -> str:
    """Strip tracebacks, SSML tags, and private Windows paths before rendering user-facing speech."""
    txt = _TRACEBACK_RE.sub("", raw or "")
    txt = _TAG_STRIP_RE.sub("", txt)
    txt = _PRIVATE_PATH_RE.sub("[local path]", txt)
    return " ".join(txt.split()).strip()


def _format_error_message(code: str | None, safe_message: str, locale: str) -> str:
    entry = ERROR_CATALOG.get((code or "").upper())
    if entry is not None:
        if locale == "hi":
            return f"{entry.user_hi} {entry.next_step_hi}"
        if locale == "en":
            return f"{entry.user_en} {entry.next_step_en}"
        return f"{entry.user_hinglish} {entry.next_step_hinglish}"
    clean = sanitize_untrusted_text(safe_message)
    if clean:
        return clean
    if locale == "hi":
        return "अनुरोधित कार्य पूरा नहीं हो पाया।"
    if locale == "en":
        return "The requested operation could not be completed."
    return "Requested operation complete nahi ho paya."


def _format_partial_summary(obs: dict[str, Any], safe_message: str, locale: str) -> str:
    comp = obs.get("completed_count")
    tot = obs.get("total_count")
    if isinstance(comp, int) and isinstance(tot, int) and tot >= comp >= 0:
        rem = tot - comp
        if locale == "hi":
            return f"{tot} में से {comp} कार्य पूरे हुए, {rem} बाकी हैं।"
        if locale == "en":
            return f"{comp} out of {tot} items were processed; {rem} remain."
        return f"{tot} mein se {comp} items complete hue hain, {rem} baaki hain."
    return sanitize_untrusted_text(safe_message) or "Partial completion."


def adapt_action_result(
    result: ActionResult,
    *,
    locale: str = "hinglish",
    verbosity: str = "balanced",
) -> AdaptedResult:
    """Strictly derive presentation kind & verified facts from ActionResult evidence."""
    obs = dict(result.observed_state or {})
    tid = result.tool_id
    out = result.outcome
    safe_msg = sanitize_untrusted_text(result.safe_message)
    warnings = list(result.warnings or ())

    facts: dict[str, Any] = {
        "tool_id": tid,
        "summary": safe_msg,
        "reason": safe_msg or (result.error_code or out.value),
        "user_message": _format_error_message(result.error_code or out.value, safe_msg, locale),
    }
    op_family = "default"

    # Extract verified application display name without inventing state
    app_name = str(obs.get("display_name") or obs.get("alias") or "").strip()
    if app_name:
        facts["application_name"] = sanitize_untrusted_text(app_name)

    if out == ActionOutcome.VERIFIED or out == ActionOutcome.ADJUSTED_VALUE_VERIFIED:
        if tid == "apps.open" and app_name:
            op_family = "apps.open"
            facts["summary"] = f"{app_name} opened."
        elif tid in {"audio.set_volume", "audio.get_volume"} and "volume" in obs:
            op_family = "audio.set_volume"
            facts["volume"] = obs["volume"]
            req_vol = obs.get("requested_volume")
            if out == ActionOutcome.ADJUSTED_VALUE_VERIFIED or (req_vol is not None and req_vol != obs["volume"]):
                warnings.append(f"Observed volume {obs['volume']}% differs from requested {req_vol}%.")
                if locale == "hi":
                    facts["summary"] = f"वॉल्यूम {obs['volume']}% पर सत्यापित हुआ।"
                elif locale == "en":
                    facts["summary"] = f"Observed volume is {obs['volume']}%."
                else:
                    facts["summary"] = f"Observed volume {obs['volume']} percent hai."
                op_family = "default"
        elif tid.startswith("files.") and obs.get("created_name"):
            facts["summary"] = f"{sanitize_untrusted_text(str(obs['created_name']))} created."
        elif tid.startswith("search."):
            facts["summary"] = safe_msg or "Search page loaded."
        if verbosity == "detailed" and warnings and op_family == "default":
            facts["summary"] = f"{facts['summary']} ({warnings[0]})"
        return AdaptedResult(
            response_kind=ResponseKind.VERIFIED_SUCCESS,
            operation_family=op_family,
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.ALREADY_IN_REQUESTED_STATE:
        return AdaptedResult(
            response_kind=ResponseKind.ALREADY_COMPLETED,
            operation_family="default",
            facts={"summary": safe_msg or (f"{app_name} is already open." if app_name else "Already in requested state.")},
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.DRY_RUN_COMPLETED:
        facts["summary"] = f"Preview only: {safe_msg or tid}"
        return AdaptedResult(
            response_kind=ResponseKind.INFORMATION,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.INPUT_SUBMITTED:
        return AdaptedResult(
            response_kind=ResponseKind.REQUEST_SUBMITTED,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.UNVERIFIED:
        if result.error_code == "VIDEO_PAGE_OPENED_PLAYBACK_PENDING":
            facts["summary"] = (
                "वीडियो पेज खुल गया है, लेकिन प्लेबैक सत्यापित नहीं हुआ।"
                if locale == "hi"
                else ("Video page opened, but active playback could not be verified." if locale == "en" else "Video page khul gaya hai, lekin active playback verify nahi hui.")
            )
        return AdaptedResult(
            response_kind=ResponseKind.UNVERIFIED_RESULT,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.PARTIALLY_EXECUTED:
        facts["summary"] = _format_partial_summary(obs, safe_msg, locale)
        return AdaptedResult(
            response_kind=ResponseKind.PARTIAL_SUCCESS,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.TARGET_AMBIGUOUS:
        q = safe_msg or _format_error_message("TARGET_AMBIGUOUS", safe_msg, locale)
        return AdaptedResult(
            response_kind=ResponseKind.CLARIFICATION,
            operation_family="default",
            facts={"question": q},
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.PERMISSION_DENIED:
        return AdaptedResult(
            response_kind=ResponseKind.PERMISSION_DENIED,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.FEATURE_DISABLED:
        return AdaptedResult(
            response_kind=ResponseKind.FEATURE_UNAVAILABLE,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.CANCELLED:
        c_note = safe_msg
        if getattr(result, "cleanup_status", None) == CleanupState.CLEANUP_FAILED or result.error_code == "CLEANUP_FAILED":
            c_note = f"{c_note} (cleanup uncertain)" if c_note else "Cleanup uncertain after cancellation."
        facts["summary"] = c_note or (
            "कोई बदलाव लागू नहीं हुआ।" if locale == "hi" else ("No side effects occurred." if locale == "en" else "Koi change apply nahi hua.")
        )
        return AdaptedResult(
            response_kind=ResponseKind.CANCELLED,
            operation_family="default",
            facts=facts,
            source_status=result.status.value,
            source_outcome=out.value,
            warnings=tuple(warnings),
        )

    if out == ActionOutcome.TIMEOUT:
        facts["user_message"] = _format_error_message("TIMEOUT", safe_msg, locale)

    return AdaptedResult(
        response_kind=ResponseKind.ERROR,
        operation_family="default",
        facts=facts,
        source_status=result.status.value,
        source_outcome=out.value,
        warnings=tuple(warnings),
    )


def adapt_command_result(result: CommandResult, *, locale: str = "hinglish") -> AdaptedResult:
    msg = sanitize_untrusted_text(result.message)
    st = result.status
    data = dict(result.data or {})
    if st in {CommandResultStatus.SUCCESS, CommandResultStatus.WARNING}:
        return AdaptedResult(
            response_kind=ResponseKind.VERIFIED_SUCCESS,
            operation_family="default",
            facts={"summary": msg or "Completed."},
            source_status=st.value,
            source_outcome=st.value,
            warnings=tuple(result.warnings),
        )
    if st == CommandResultStatus.REQUIRES_CONFIRMATION:
        prompt = sanitize_untrusted_text(str(data.get("confirmation_prompt") or msg))
        return AdaptedResult(
            response_kind=ResponseKind.CONFIRMATION_REQUIRED,
            operation_family="default",
            facts={"confirmation_prompt": prompt},
            source_status=st.value,
            source_outcome=st.value,
            warnings=tuple(result.warnings),
            requires_confirmation=True,
        )
    if st == CommandResultStatus.CANCELLED:
        return AdaptedResult(
            response_kind=ResponseKind.CANCELLED,
            operation_family="default",
            facts={"summary": msg or "Cancelled."},
            source_status=st.value,
            source_outcome=st.value,
            warnings=tuple(result.warnings),
        )
    if st in {CommandResultStatus.NOT_AVAILABLE, CommandResultStatus.NOT_IMPLEMENTED}:
        return AdaptedResult(
            response_kind=ResponseKind.FEATURE_UNAVAILABLE,
            operation_family="default",
            facts={"reason": _format_error_message(result.error_code, msg, locale)},
            source_status=st.value,
            source_outcome=st.value,
            warnings=tuple(result.warnings),
        )
    return AdaptedResult(
        response_kind=ResponseKind.ERROR,
        operation_family="default",
        facts={"user_message": _format_error_message(result.error_code, msg, locale)},
        source_status=st.value,
        source_outcome=st.value,
        warnings=tuple(result.warnings),
    )


def is_confirmation_expired(pending_obj: Any, *, now_utc: datetime | None = None) -> bool:
    if pending_obj is None:
        return True
    if getattr(pending_obj, "consumed", False) or getattr(pending_obj, "expired", False):
        return True
    exp_raw = getattr(pending_obj, "expires_at", None)
    if isinstance(exp_raw, str) and exp_raw.strip():
        try:
            exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            ref = now_utc or datetime.now(timezone.utc)
            return ref >= exp_dt
        except ValueError:
            return False
    return False
