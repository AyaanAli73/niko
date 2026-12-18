"""English, Hindi, and Hinglish response formatter backed strictly by observed failure evidence."""

from __future__ import annotations

from jarvis_lite.tools.browser_control.reliability.models import (
    BrowserFailure,
    FailureCategory,
)


def format_failure_message(
    failure: BrowserFailure,
    *,
    language: str = "hinglish",
    provider_name: str | None = None,
) -> str:
    """Generate concise EN/HI/Hinglish failure message matching confidence & evidence."""
    lang = (language or "hinglish").strip().lower()
    prov = provider_name or "destination website"
    code = failure.error_code

    if lang == "english":
        if code == "INTERNET_UNAVAILABLE_LIKELY":
            return "Internet connection appears unavailable. Local JARVIS commands remain functional."
        if code == "DNS_ERROR":
            return f"Could not resolve hostname for {prov}."
        if code == "TLS_ERROR":
            return f"TLS security check failed for {prov}; navigation was stopped safely."
        if code == "LOGIN_REQUIRED":
            return f"{prov} requires manual sign-in. Complete login in the browser and recheck state."
        if code == "CONSENT_REQUIRED":
            return f"{prov} shows a consent prompt requiring manual user decision."
        if code == "CAPTCHA_OR_CHALLENGE":
            return f"{prov} requested manual CAPTCHA/verification in the browser."
        if code in {"RATE_LIMITED", "SEARCH_RATE_LIMITED"}:
            extra = f" Retry-After={failure.retry_after_seconds}s." if failure.retry_after_seconds else " No retry time supplied."
            return f"{prov} rate-limited requests; automatic retry stopped.{extra}"
        if code == "DOM_LAYOUT_UNRECOGNIZED":
            return "Page layout could not be reliably recognized; no arbitrary click was attempted."
        if code == "BROWSER_DISCONNECTED":
            return "Managed browser session is closed or disconnected."
        if code == "VIDEO_PAGE_OPENED_PLAYBACK_PENDING":
            return "Selected video page opened, but playback progress could not be verified."
        if failure.category in {FailureCategory.NETWORK, FailureCategory.TRANSPORT}:
            return f"Could not connect to {prov}; full internet outage is not confirmed."
        if failure.category == FailureCategory.TIMEOUT:
            return f"{prov} did not respond before the timeout expired."
        if failure.category == FailureCategory.RESOURCE:
            return "Insufficient memory or tab budget available for a new browser operation."
        return failure.safe_message

    # Hinglish / Hindi clear natural phrasing
    if code == "INTERNET_UNAVAILABLE_LIKELY":
        return "Sir, internet connection available nahi lag raha. Local JARVIS functions abhi bhi use kar sakte hain."
    if code == "DNS_ERROR":
        return "Sir, website ka domain resolve nahi ho paya."
    if code == "TLS_ERROR":
        return "Sir, website ke secure connection mein problem hai. Safety ke liye maine navigation rok di hai."
    if code == "LOGIN_REQUIRED":
        return "Sir, website ko manual login ki zarurat hai."
    if code == "CONSENT_REQUIRED":
        return "Sir, website par consent prompt aaya hai; manual decision ke baad page dobara check kar sakte hain."
    if code == "CAPTCHA_OR_CHALLENGE":
        return "Sir, website verification maang rahi hai. Browser mein manually complete kar dijiye."
    if code in {"RATE_LIMITED", "SEARCH_RATE_LIMITED"}:
        return "Sir, website ne requests temporarily limit kar di hain. Maine automatic retry nahi ki."
    if code == "DOM_LAYOUT_UNRECOGNIZED":
        return "Sir, website ka current layout reliably identify nahi ho paya. Maine random click execute nahi kiya."
    if code == "BROWSER_DISCONNECTED":
        return "Sir, managed browser session close ya disconnect ho gaya hai."
    if code == "VIDEO_PAGE_OPENED_PLAYBACK_PENDING":
        return "Sir, video page open ho gaya hai, lekin playback abhi verify nahi hua."
    if failure.category == FailureCategory.TIMEOUT:
        return "Sir, website ne allowed time ke andar response nahi diya."
    if failure.category in {FailureCategory.NETWORK, FailureCategory.TRANSPORT}:
        return f"Sir, {prov} se connection establish nahi ho paya. Pura internet unavailable hai ya nahi, abhi confirm nahi hai."
    if failure.category == FailureCategory.RESOURCE:
        return "Sir, available resources abhi new browser operation ke liye insufficient hain."
    return failure.safe_message
