"""Orchestrated TTS speech normalization & validated SpeechPlan construction (Part 7.2)."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from jarvis_lite.config.schema import JarvisConfig
from jarvis_lite.voice.capture_session import is_cancel_triggered
from jarvis_lite.voice.synthesis.asset_manager import extract_kokoro_vocab
from jarvis_lite.voice.synthesis.errors import TtsError
from jarvis_lite.voice.synthesis.voice_registry import VoicePresetRegistry
from jarvis_lite.voice.text_normalization.language_detection import (
    detect_response_language,
    is_hindi_clause,
    resolve_code_switching_strategy,
)
from jarvis_lite.voice.text_normalization.language_segments import build_language_segments
from jarvis_lite.voice.text_normalization.models import (
    CodeSwitchingStrategy,
    ResponseStatusMetadata,
    SpeechNormalizationResult,
    SpeechPlan,
    SpeechPrivacyStatus,
    SpeechSegment,
    TransformationEdit,
)
from jarvis_lite.voice.text_normalization.number_expansion import (
    expand_filename_for_speech,
    expand_ipv4_address,
    expand_numbers,
    expand_semantic_version,
)
from jarvis_lite.voice.text_normalization.phoneme_processor import phonemize_and_validate_segment
from jarvis_lite.voice.text_normalization.pronunciation_lexicon import (
    PronunciationLexiconEngine,
    load_pronunciation_lexicons,
)
from jarvis_lite.voice.text_normalization.roman_hindi import RomanHindiConverter
from jarvis_lite.voice.text_normalization.semantic_validation import validate_semantic_integrity
from jarvis_lite.voice.text_normalization.unicode_policy import (
    classify_and_scan_protected_spans,
    contains_devanagari,
    validate_and_nfc_text,
)
from jarvis_lite.voice.text_normalization.unit_currency_datetime import (
    expand_currencies,
    expand_dates_and_times,
    expand_units,
)


def _unique_sentinel_prefix(text: str) -> str:
    prefix = "JVLPRTSPAN"
    while prefix in text:
        prefix += "X"
    return prefix


class SpeechNormalizer:
    """Deterministic offline EN/HI/Hinglish speech normalizer producing immutable SpeechPlans."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path,
        preset_registry: VoicePresetRegistry | None = None,
    ) -> None:
        self._config = config
        self._project_root = Path(project_root).resolve()
        self._preset_registry = preset_registry
        p_cfg = config.voice.tts.pronunciation
        self._lex_load = load_pronunciation_lexicons(
            config=p_cfg,
            project_root=self._project_root,
            fail_on_invalid_overrides=False,
        )
        self._lexicon = PronunciationLexiconEngine(self._lex_load)
        self._roman_hi = RomanHindiConverter.from_json_file(
            (self._project_root / p_cfg.roman_hindi_path).resolve()
        )
        self._cached_vocab: dict[str, int] | None = None

    def config_fingerprint(self) -> str:
        t = self._config.voice.tts
        payload = json.dumps(
            {
                "provider": t.provider,
                "en_preset": t.english_preset,
                "hi_preset": t.hindi_preset,
                "speed": t.speed,
                "lang": t.normalization.language,
                "num_style": t.normalization.numeric_style,
                "en_num_style": t.normalization.english_number_style,
                "strategy": t.code_switching.strategy,
                "lex_rev": self._lexicon.revision,
                "rh_rev": self._roman_hi.revision,
            },
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _try_load_kokoro_vocab(self) -> dict[str, int] | None:
        if self._cached_vocab is not None:
            return self._cached_vocab
        cfg_p = (self._project_root / "models" / "tts" / "kokoro" / "config.json").resolve()
        tok_p = (self._project_root / "models" / "tts" / "kokoro" / "tokenizer.json").resolve()
        if not cfg_p.is_file():
            return None
        vocab, _src, _err = extract_kokoro_vocab(cfg_p, tok_p)
        if vocab:
            self._cached_vocab = vocab
        return self._cached_vocab

    def _check_cancel(self, cancel_token: Any) -> None:
        if is_cancel_triggered(cancel_token):
            raise TtsError("TTS_CANCELLED", "Speech normalization cancelled cleanly.")

    def _normalize_clause(
        self,
        *,
        clause_text: str,
        target_lang: str,
        metadata: ResponseStatusMetadata | None,
    ) -> tuple[str, list[TransformationEdit], list[str]]:
        t_cfg = self._config.voice.tts
        n_cfg = t_cfg.normalization
        p_cfg = t_cfg.pronunciation
        lang_mode = "hi" if target_lang.startswith("hi") else "en"
        edits: list[TransformationEdit] = []
        warnings: list[str] = []

        # 1. Mask URLs, emails, paths, code, quotes, versions, IPs, filenames, sensitive secrets, & special symbols
        _p_stat, spans = classify_and_scan_protected_spans(
            clause_text,
            preserve_sensitive_values=p_cfg.preserve_sensitive_values,
            allow_read_verbatim=bool(metadata and metadata.allow_read_verbatim_protected),
            hindi_preference=(lang_mode == "hi"),
        )
        prefix = _unique_sentinel_prefix(clause_text)
        masked_parts: list[str] = []
        cursor = 0
        span_tokens: list[tuple[str, Any]] = []
        for idx, sp in enumerate(spans):
            tok = f"{prefix}{idx}END"
            masked_parts.append(clause_text[cursor : sp.start])
            masked_parts.append(tok)
            span_tokens.append((tok, sp))
            cursor = sp.end
        masked_parts.append(clause_text[cursor:])
        work = "".join(masked_parts)

        # 2. Expand currencies, dates/times, units, & numbers cleanly outside protected spans
        if n_cfg.expand_currency:
            work, c_ed = expand_currencies(
                work,
                lang_mode=lang_mode,
                english_style=n_cfg.english_number_style,
                numeric_style=n_cfg.numeric_style,
            )
            edits.extend(c_ed)

        if n_cfg.expand_dates:
            work, d_ed = expand_dates_and_times(
                work,
                lang_mode=lang_mode,
                metadata=metadata,
                english_style=n_cfg.english_number_style,
            )
            edits.extend(d_ed)

        if n_cfg.expand_units:
            work, u_ed = expand_units(
                work,
                lang_mode=lang_mode,
                english_style=n_cfg.english_number_style,
                numeric_style=n_cfg.numeric_style,
            )
            edits.extend(u_ed)

        if n_cfg.expand_numbers:
            work, n_ed = expand_numbers(
                work,
                lang_mode=lang_mode,
                english_style=n_cfg.english_number_style,
                numeric_style=n_cfg.numeric_style,
            )
            edits.extend(n_ed)

        # Restore punctuation-sensitive tech symbols (`C++`, `C#`, `.NET`) right before lexicon lookup
        for tok, sp in span_tokens:
            if sp.kind == "tech_symbol":
                work = work.replace(tok, sp.raw_text, 1)

        # 3. Pronunciation lexicon (brands & abbreviations)
        if n_cfg.pronunciation_lexicon_enabled and n_cfg.expand_abbreviations:
            work, l_ed = self._lexicon.apply(work, language=lang_mode)
            edits.extend(l_ed)

        # 4. Controlled Roman Hindi -> Devanagari conversion when Hindi-targeted
        if lang_mode == "hi" and n_cfg.normalize_known_roman_hindi:
            work, r_ed = self._roman_hi.convert(work, allow_hindi_context=True)
            edits.extend(r_ed)

        # 5. Restore remaining protected spans with their safe spoken forms
        for tok, sp in span_tokens:
            if sp.kind == "tech_symbol":
                continue
            if sp.kind == "version":
                rep = expand_semantic_version(sp.raw_text, lang_mode=lang_mode)
                edits.append(TransformationEdit("semantic.version", "protected_restore", (sp.start, sp.end), sp.raw_text, rep))
            elif sp.kind == "ipv4":
                rep = expand_ipv4_address(sp.raw_text, lang_mode=lang_mode)
                edits.append(TransformationEdit("semantic.ipv4", "protected_restore", (sp.start, sp.end), sp.raw_text, rep))
            elif sp.kind == "filename":
                rep = expand_filename_for_speech(sp.raw_text, lang_mode=lang_mode)
                edits.append(TransformationEdit("semantic.filename", "protected_restore", (sp.start, sp.end), sp.raw_text, rep))
            elif sp.kind == "quoted_literal":
                rep = sp.raw_text
            else:
                rep = sp.spoken_placeholder or sp.raw_text
                if sp.kind.startswith("sensitive_"):
                    edits.append(TransformationEdit("privacy.redaction", "privacy", (sp.start, sp.end), "[REDACTED]", rep))
            work = work.replace(tok, rep, 1)

        work = re.sub(r"[ \t]{2,}", " ", work).strip()
        return work, edits, warnings

    def normalize(
        self,
        text: str,
        *,
        language: str = "",
        strategy_override: str = "",
        provider_id: str = "kokoro_onnx",
        voice_id: str = "",
        metadata: ResponseStatusMetadata | None = None,
        cancel_token: Any = None,
    ) -> SpeechNormalizationResult:
        t_cfg = self._config.voice.tts
        n_cfg = t_cfg.normalization
        cs_cfg = t_cfg.code_switching
        p_cfg = t_cfg.pronunciation

        original_text = text
        self._check_cancel(cancel_token)
        clean_nfc = validate_and_nfc_text(
            original_text,
            max_input_characters=min(int(t_cfg.max_input_characters), int(n_cfg.max_input_characters)),
            allow_ssml_or_xml=bool(t_cfg.allow_ssml_or_xml),
        )
        pref_lang = (language or n_cfg.language or t_cfg.default_language).strip().lower()
        detected_lang, lang_cues = detect_response_language(
            clean_nfc,
            configured_language=pref_lang,
            metadata=metadata,
        )
        strategy = resolve_code_switching_strategy(
            configured_strategy=(strategy_override or cs_cfg.strategy),
            detected_language=detected_lang,
            allow_experimental_mixed=bool(cs_cfg.allow_experimental_mixed_phonemes),
            allow_segmentation=bool(cs_cfg.allow_language_segmentation),
        )
        self._check_cancel(cancel_token)

        privacy_status, top_spans = classify_and_scan_protected_spans(
            clean_nfc,
            preserve_sensitive_values=bool(p_cfg.preserve_sensitive_values),
            allow_read_verbatim=bool(metadata and metadata.allow_read_verbatim_protected),
            hindi_preference=(strategy == CodeSwitchingStrategy.HINDI_DOMINANT),
        )

        en_tag = "en-us" if (pref_lang == "en-us" or detected_lang == "en-us") else "en-gb"
        all_edits: list[TransformationEdit] = []
        all_warnings: list[str] = list(self._lex_load.validation_errors)

        if not n_cfg.enabled:
            speech_ready = clean_nfc
        elif strategy == CodeSwitchingStrategy.SEGMENTED:
            raw_clauses = [c.strip() for c in re.split(r"(?<=[.!?।,])\s+", clean_nfc) if c.strip()]
            norm_clauses: list[str] = []
            for cl in raw_clauses:
                cl_lang = "hi-in" if (contains_devanagari(cl) or is_hindi_clause(cl)) else en_tag
                cl_norm, cl_ed, cl_w = self._normalize_clause(clause_text=cl, target_lang=cl_lang, metadata=metadata)
                norm_clauses.append(cl_norm)
                all_edits.extend(cl_ed)
                all_warnings.extend(cl_w)
            speech_ready = " ".join(norm_clauses)
        else:
            clause_target = en_tag if strategy == CodeSwitchingStrategy.ENGLISH_DOMINANT else "hi-in"
            speech_ready, cl_ed, cl_w = self._normalize_clause(
                clause_text=clean_nfc,
                target_lang=clause_target,
                metadata=metadata,
            )
            all_edits.extend(cl_ed)
            all_warnings.extend(cl_w)

        if len(speech_ready) > n_cfg.max_expanded_characters:
            raise TtsError(
                "TTS_INPUT_TOO_LONG",
                f"Expanded speech length {len(speech_ready)} exceeds max_expanded_characters={n_cfg.max_expanded_characters}.",
            )
        self._check_cancel(cancel_token)

        sem_ok, sem_warnings = validate_semantic_integrity(
            original_text=clean_nfc,
            speech_ready_text=speech_ready,
            has_redacted_privacy_spans=(privacy_status == SpeechPrivacyStatus.REDACTED),
            metadata=metadata,
        )
        all_warnings.extend(sem_warnings)

        segments, seg_warnings = build_language_segments(
            speech_ready_text=speech_ready,
            original_text=clean_nfc,
            strategy=strategy,
            english_lang_tag=en_tag,
            english_preset_id=t_cfg.english_preset,
            hindi_preset_id=t_cfg.hindi_preset,
            preset_registry=self._preset_registry,
            provider_id=provider_id,
            segment_pause_ms=cs_cfg.segment_pause_ms,
            max_segments=n_cfg.max_segments,
            explicit_voice_id=voice_id,
        )
        all_warnings.extend(seg_warnings)
        if lang_cues and self._lex_load.validation_errors:
            all_warnings.append("Lexicon loaded with non-fatal warnings.")

        return SpeechNormalizationResult(
            original_text=original_text,
            display_text=original_text,
            speech_ready_text=speech_ready,
            language_preference=pref_lang,
            detected_language=detected_lang,
            selected_strategy=strategy,
            privacy_status=privacy_status,
            protected_spans=top_spans,
            edits=tuple(all_edits),
            segments=segments,
            semantic_preserved=sem_ok,
            warnings=tuple(all_warnings),
            error_code=(None if sem_ok else "TTS_SEMANTIC_INTEGRITY_FAILED"),
            status=("READY" if sem_ok else "FAILED"),
        )

    def build_speech_plan(
        self,
        text: str,
        *,
        request_id: str = "",
        response_id: str = "",
        language: str = "",
        strategy_override: str = "",
        provider_id: str = "kokoro_onnx",
        voice_id: str = "",
        metadata: ResponseStatusMetadata | None = None,
        validate_phonemes: bool = False,
        vocab: dict[str, int] | None = None,
        cancel_token: Any = None,
    ) -> SpeechPlan:
        norm = self.normalize(
            text,
            language=language,
            strategy_override=strategy_override,
            provider_id=provider_id,
            voice_id=voice_id,
            metadata=metadata,
            cancel_token=cancel_token,
        )
        if not norm.semantic_preserved:
            raise TtsError("TTS_SYNTHESIS_FAILED", "Semantic integrity check rejected unsafe normalization output.")

        updated_segments: list[SpeechSegment] = []
        frontends: list[str] = []
        warnings = list(norm.warnings)
        total_tokens = 0
        eff_vocab = vocab if vocab is not None else self._try_load_kokoro_vocab()

        for seg in norm.segments:
            self._check_cancel(cancel_token)
            if validate_phonemes and provider_id == "kokoro_onnx" and eff_vocab:
                rep = phonemize_and_validate_segment(
                    text=seg.normalized_text,
                    language_tag=seg.language,
                    vocab=eff_vocab,
                )
                if not rep.valid:
                    raise TtsError(rep.error_code or "TTS_PHONEMIZER_UNAVAILABLE", rep.message)
                frontends.append(rep.frontend_name)
                total_tokens += rep.content_token_count
                updated_segments.append(
                    SpeechSegment(
                        **{
                            **{k: getattr(seg, k) for k in seg.__dataclass_fields__},
                            "phoneme_sequence": rep.phonemes,
                            "token_ids": rep.token_ids,
                            "token_count": rep.content_token_count,
                        }
                    )
                )
            else:
                frontends.append("windows_sapi_plain" if provider_id == "windows_sapi" else f"deferred:{seg.language}")
                updated_segments.append(seg)

        return SpeechPlan(
            speech_plan_id=f"plan_{uuid.uuid4().hex[:10]}",
            request_id=request_id or f"req_{uuid.uuid4().hex[:8]}",
            response_id=response_id,
            original_text=norm.original_text,
            display_text=norm.display_text,
            speech_ready_text=norm.speech_ready_text,
            language_preference=norm.language_preference,
            selected_strategy=norm.selected_strategy,
            segments=tuple(updated_segments),
            total_token_count=total_tokens,
            lexicon_revision=f"{self._lexicon.revision}|rh:{self._roman_hi.revision}",
            frontend_fingerprints=tuple(dict.fromkeys(frontends)),
            provider_fingerprint=f"{provider_id}",
            config_fingerprint=self.config_fingerprint(),
            semantic_validation_status=("VERIFIED" if norm.semantic_preserved else "FAILED"),
            privacy_status=norm.privacy_status,
            normalization_result=norm,
            warnings=tuple(warnings),
            created_monotonic=time.monotonic(),
        )
