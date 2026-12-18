"""Language-aware phrase segmentation & bounded code-switching selector."""

from __future__ import annotations

import re

from jarvis_lite.voice.synthesis.voice_registry import VoicePresetRegistry
from jarvis_lite.voice.text_normalization.language_detection import is_hindi_clause
from jarvis_lite.voice.text_normalization.models import CodeSwitchingStrategy, SpeechSegment
from jarvis_lite.voice.text_normalization.unicode_policy import contains_devanagari

_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?।,])\s+")


def _resolve_preset_meta(
    *,
    lang_tag: str,
    english_preset_id: str,
    hindi_preset_id: str,
    preset_registry: VoicePresetRegistry | None,
    provider_id: str,
) -> tuple[str, str]:
    if provider_id == "windows_sapi":
        return "Microsoft David Desktop" if lang_tag.startswith("en") else "none", "sapi_en_desktop"
    if provider_id == "text_only":
        return "none", ""
    pid = hindi_preset_id if lang_tag.startswith("hi") else english_preset_id
    if preset_registry is not None:
        try:
            preset = preset_registry.get(pid)
            return preset.voice_id, preset.preset_id
        except Exception:  # noqa: BLE001
            pass
    return ("hm_omega" if lang_tag.startswith("hi") else "bm_george"), pid


def build_language_segments(
    *,
    speech_ready_text: str,
    original_text: str,
    strategy: CodeSwitchingStrategy,
    english_lang_tag: str = "en-gb",
    english_preset_id: str = "jarvis_classic",
    hindi_preset_id: str = "jarvis_hindi",
    preset_registry: VoicePresetRegistry | None = None,
    provider_id: str = "kokoro_onnx",
    segment_pause_ms: int = 120,
    max_segments: int = 8,
    explicit_voice_id: str = "",
) -> tuple[tuple[SpeechSegment, ...], list[str]]:
    """Group text into bounded coherent SpeechSegments without word-by-word speaker jitter."""
    warnings: list[str] = []

    def _make_single(lang_tag: str, text_val: str) -> SpeechSegment:
        v_id, p_id = _resolve_preset_meta(
            lang_tag=lang_tag,
            english_preset_id=english_preset_id,
            hindi_preset_id=hindi_preset_id,
            preset_registry=preset_registry,
            provider_id=provider_id,
        )
        if explicit_voice_id:
            v_id = explicit_voice_id
        return SpeechSegment(
            segment_id="seg_001",
            source_start=0,
            source_end=len(original_text),
            original_text=original_text,
            normalized_text=text_val,
            language=lang_tag,
            provider_id=provider_id,
            voice_id=v_id,
            preset_id=p_id,
            pause_after_ms=0,
        )

    if strategy == CodeSwitchingStrategy.ENGLISH_DOMINANT:
        return (_make_single(english_lang_tag, speech_ready_text),), warnings

    if strategy in {CodeSwitchingStrategy.HINDI_DOMINANT, CodeSwitchingStrategy.MIXED_PHONEMES}:
        lang_tag = "hi-in" if (contains_devanagari(speech_ready_text) or is_hindi_clause(speech_ready_text)) else english_lang_tag
        if strategy == CodeSwitchingStrategy.MIXED_PHONEMES:
            warnings.append("Mixed-phonemes strategy is experimental and uses single-voice style mapping.")
        return (_make_single(lang_tag, speech_ready_text),), warnings

    # Strategy D: SEGMENTED — split only at clause/sentence boundaries and merge adjacent same-language spans
    raw_clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(speech_ready_text) if c.strip()]
    if not raw_clauses:
        raw_clauses = [speech_ready_text]

    labeled: list[tuple[str, str]] = []
    for cl in raw_clauses:
        cl_lang = "hi-in" if (contains_devanagari(cl) or is_hindi_clause(cl)) else english_lang_tag
        if labeled and labeled[-1][0] == cl_lang:
            labeled[-1] = (cl_lang, f"{labeled[-1][1]} {cl}")
        else:
            labeled.append((cl_lang, cl))

    if len(labeled) > max_segments:
        warnings.append(
            f"Segmented count {len(labeled)} exceeded max_segments={max_segments}; collapsed to dominant speech strategy."
        )
        dom = "hi-in" if any(lang == "hi-in" for lang, _ in labeled) else english_lang_tag
        return (_make_single(dom, speech_ready_text),), warnings

    segments: list[SpeechSegment] = []
    approx_cursor = 0
    for idx, (cl_lang, cl_text) in enumerate(labeled):
        v_id, p_id = _resolve_preset_meta(
            lang_tag=cl_lang,
            english_preset_id=english_preset_id,
            hindi_preset_id=hindi_preset_id,
            preset_registry=preset_registry,
            provider_id=provider_id,
        )
        end_approx = len(original_text) if idx == len(labeled) - 1 else min(len(original_text), approx_cursor + len(cl_text))
        segments.append(
            SpeechSegment(
                segment_id=f"seg_{idx + 1:03d}",
                source_start=approx_cursor,
                source_end=end_approx,
                original_text=cl_text,
                normalized_text=cl_text,
                language=cl_lang,
                provider_id=provider_id,
                voice_id=v_id,
                preset_id=p_id,
                pause_after_ms=(int(segment_pause_ms) if idx < len(labeled) - 1 else 0),
            )
        )
        approx_cursor = end_approx

    return tuple(segments), warnings
