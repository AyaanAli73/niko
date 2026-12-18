"""Privacy-aware window & element classification preventing sensitive content collection."""

from __future__ import annotations

from jarvis_lite.vision.models import CanonicalControlType, PrivacyClassification

PROTECTED_WINDOW_CLASSES: frozenset[str] = frozenset(
    {
        "credential dialog xaml host",
        "windows.ui.core.corewindow_lock",
        "lockscreen",
        "authui",
        "secure_desktop",
    }
)

PROTECTED_PROCESS_NAMES: frozenset[str] = frozenset(
    {
        "consent.exe",
        "credentialuibroker.exe",
        "logonui.exe",
        "lockapp.exe",
        "keepass.exe",
        "keepassxc.exe",
        "1password.exe",
        "bitwarden.exe",
        "lastpass.exe",
    }
)

_SENSITIVE_KEYWORDS: tuple[str, ...] = (
    "password",
    "passcode",
    "pin",
    "secret",
    "api key",
    "token",
    "otp",
    "cvv",
    "credit card",
    "recovery code",
)

_TEXT_CONTENT_TYPES: frozenset[CanonicalControlType] = frozenset(
    {
        CanonicalControlType.EDIT,
        CanonicalControlType.DOCUMENT,
    }
)


def classify_window_privacy(
    *,
    window_class: str,
    process_name: str,
    window_title: str,
    is_protected_os_window: bool = False,
) -> tuple[bool, str]:
    """Return (allowed, rejection_reason) for foreground window observation admission."""
    if is_protected_os_window:
        return False, "Protected OS/secure desktop window cannot be observed."
    cls_low = (window_class or "").strip().lower()
    proc_low = (process_name or "").strip().lower()
    title_low = (window_title or "").strip().lower()
    if cls_low in PROTECTED_WINDOW_CLASSES:
        return False, f"Protected window class '{window_class}' rejected."
    if proc_low in PROTECTED_PROCESS_NAMES:
        return False, f"Protected credential/security process '{process_name}' rejected."
    if any(kw in title_low for kw in ("windows security", "user account control", "enter credentials", "unlock")):
        return False, "Credential or UAC security prompt rejected."
    return True, ""


def classify_element_privacy(
    *,
    control_type: CanonicalControlType,
    is_password: bool | None,
    automation_id: str = "",
    class_name: str = "",
    ancestor_restricted: bool = False,
) -> PrivacyClassification:
    """Classify element privacy BEFORE retrieving Name or textual properties."""
    if ancestor_restricted:
        return PrivacyClassification.PROTECTED_BRANCH_OMITTED
    if is_password is True:
        return PrivacyClassification.SENSITIVE_PASSWORD_OMITTED
    aid_low = (automation_id or "").lower()
    cls_low = (class_name or "").lower()
    if any(kw in aid_low or kw in cls_low for kw in _SENSITIVE_KEYWORDS):
        return PrivacyClassification.SENSITIVE_PASSWORD_OMITTED
    if control_type in _TEXT_CONTENT_TYPES:
        return PrivacyClassification.RESTRICTED_TEXT_REDACTED
    return PrivacyClassification.PUBLIC_CHROME


def sanitize_control_name(
    raw_name: str,
    *,
    privacy: PrivacyClassification,
    control_type: CanonicalControlType,
) -> str:
    """Never expose raw text/values from password or editable/document controls."""
    if privacy == PrivacyClassification.SENSITIVE_PASSWORD_OMITTED:
        return "[REDACTED_PASSWORD_FIELD]"
    if privacy == PrivacyClassification.PROTECTED_BRANCH_OMITTED:
        return "[OMITTED_PROTECTED_BRANCH]"
    if privacy == PrivacyClassification.RESTRICTED_TEXT_REDACTED and control_type in _TEXT_CONTENT_TYPES:
        return f"[REDACTED_{control_type.value}_CONTENT]"
    clean = " ".join((raw_name or "").split())
    return clean[:160]
