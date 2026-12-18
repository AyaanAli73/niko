"""Safe microphone selection, ambiguity rejection, and pre-capture identity revalidation."""

from __future__ import annotations

from jarvis_lite.voice.backend import AudioBackend
from jarvis_lite.voice.devices import enumerate_input_devices
from jarvis_lite.voice.errors import VoiceCaptureError
from jarvis_lite.voice.models import AudioDeviceInfo, DeviceSelectionResult


def select_input_device(
    devices: list[AudioDeviceInfo],
    *,
    requested: str | None = None,
) -> DeviceSelectionResult:
    """Resolve a requested microphone target cleanly without guessing across ambiguous matches."""
    selectable = [d for d in devices if d.is_selectable]
    if not selectable:
        return DeviceSelectionResult(
            selected=None,
            candidates=(),
            matched_by="none",
            error_code="NO_MICROPHONE_FOUND",
            message="No selectable microphone input devices were detected.",
        )

    query = (requested or "").strip()
    if not query or query.lower() == "default":
        default_dev = next((d for d in selectable if d.is_default_input), None)
        if default_dev is not None:
            return DeviceSelectionResult(
                selected=default_dev,
                candidates=(default_dev,),
                matched_by="system_default",
                message=f"Selected default microphone: {default_dev.disambiguated_label}",
            )
        # If only one selectable device exists and PortAudio had no explicit default index, select it safely.
        if len(selectable) == 1:
            return DeviceSelectionResult(
                selected=selectable[0],
                candidates=(selectable[0],),
                matched_by="single_available",
                message=f"Selected available microphone: {selectable[0].disambiguated_label}",
            )
        return DeviceSelectionResult(
            selected=None,
            candidates=tuple(selectable),
            matched_by="default_missing",
            error_code="MICROPHONE_AMBIGUOUS",
            message="System default microphone is unclear and multiple microphones exist; select a specific microphone index or ID.",
        )

    # 1. Exact device_id fingerprint match
    id_matches = [d for d in selectable if d.device_id == query]
    if len(id_matches) == 1:
        return DeviceSelectionResult(
            selected=id_matches[0],
            candidates=(id_matches[0],),
            matched_by="device_id",
            message=f"Selected microphone by ID: {id_matches[0].disambiguated_label}",
        )

    # 2. Exact numeric device_index match
    if query.isdigit():
        target_idx = int(query)
        idx_matches = [d for d in selectable if d.device_index == target_idx]
        if len(idx_matches) == 1:
            return DeviceSelectionResult(
                selected=idx_matches[0],
                candidates=(idx_matches[0],),
                matched_by="device_index",
                message=f"Selected microphone #{target_idx}: {idx_matches[0].disambiguated_label}",
            )
        return DeviceSelectionResult(
            selected=None,
            candidates=tuple(selectable),
            matched_by="device_index_not_found",
            error_code="MICROPHONE_NOT_FOUND",
            message=f"Microphone index {target_idx} was not found among selectable input devices.",
        )

    # 3. Exact disambiguated label or exact device name (case-insensitive)
    lowered = query.lower()
    exact_label = [d for d in selectable if d.disambiguated_label.lower() == lowered]
    if len(exact_label) == 1:
        return DeviceSelectionResult(
            selected=exact_label[0],
            candidates=(exact_label[0],),
            matched_by="exact_label",
            message=f"Selected microphone: {exact_label[0].disambiguated_label}",
        )

    exact_name = [d for d in selectable if d.name.strip().lower() == lowered]
    if len(exact_name) == 1:
        return DeviceSelectionResult(
            selected=exact_name[0],
            candidates=(exact_name[0],),
            matched_by="exact_name",
            message=f"Selected microphone: {exact_name[0].disambiguated_label}",
        )
    if len(exact_name) > 1:
        return DeviceSelectionResult(
            selected=None,
            candidates=tuple(exact_name),
            matched_by="ambiguous_exact_name",
            error_code="MICROPHONE_AMBIGUOUS",
            message=f"Multiple host APIs expose '{query}'. Select by device index or device ID.",
        )

    # 4. Partial substring match across label or name
    partial = [
        d
        for d in selectable
        if lowered in d.disambiguated_label.lower() or lowered in d.name.lower()
    ]
    if len(partial) == 1:
        return DeviceSelectionResult(
            selected=partial[0],
            candidates=(partial[0],),
            matched_by="substring",
            message=f"Selected microphone: {partial[0].disambiguated_label}",
        )
    if len(partial) > 1:
        return DeviceSelectionResult(
            selected=None,
            candidates=tuple(partial),
            matched_by="ambiguous_substring",
            error_code="MICROPHONE_AMBIGUOUS",
            message=f"Query '{query}' matches {len(partial)} microphones; specify an index or exact label.",
        )

    return DeviceSelectionResult(
        selected=None,
        candidates=tuple(selectable),
        matched_by="not_found",
        error_code="MICROPHONE_NOT_FOUND",
        message=f"Microphone '{query}' was not found.",
    )


def revalidate_selected_device(
    backend: AudioBackend,
    expected: AudioDeviceInfo,
) -> AudioDeviceInfo:
    """Re-query backend and verify hardware identity before opening an audio stream."""
    current = enumerate_input_devices(backend, include_excluded=False)
    # Require matching fingerprint AND exact device name (never silently fall back to another mic).
    by_id = next(
        (
            d
            for d in current
            if d.device_id == expected.device_id
            and d.name == expected.name
            and d.host_api == expected.host_api
        ),
        None,
    )
    if by_id is None:
        raise VoiceCaptureError(
            "MICROPHONE_DISCONNECTED",
            f"Selected microphone '{expected.disambiguated_label}' is no longer connected or changed identity.",
            remediation="Reconnect the microphone or run microphone discovery to select an active input device.",
        )
    return by_id
