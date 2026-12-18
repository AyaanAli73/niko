"""Deterministic multilingual transcript normalizer bridging Whisper output to BrainRouter."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

from jarvis_lite.brain.aliases import AliasResolver
from jarvis_lite.config.schema import VoiceNormalizationConfig
from jarvis_lite.tools.application_registry.registry import ApplicationRegistry
from jarvis_lite.voice.normalization.application_aliases import VoiceAliasResolver
from jarvis_lite.voice.normalization.intent_tokens import (
    annotate_tokens_with_intents,
    detect_intent_tokens,
)
from jarvis_lite.voice.normalization.language_aliases import (
    REVIEWED_DEVANAGARI_DISPLAY_MAP,
    render_display_transcript,
    strip_grammar_prefixes,
)
from jarvis_lite.voice.normalization.literal_spans import extract_protected_literal_spans
from jarvis_lite.voice.normalization.models import (
    CriticalToken,
    CriticalTokenCategory,
    DisplayMode,
    LiteralSpan,
    NormalizationEdit,
    NormalizationStatus,
    NormalizedTranscript,
)
from jarvis_lite.voice.normalization.negation import evaluate_voice_negation
from jarvis_lite.voice.normalization.number_parser import (
    EXTENDED_HINDI_NUMBER_WORDS,
    VoiceNumericParser,
)
from jarvis_lite.voice.normalization.ordinal_parser import VoiceOrdinalParser
from jarvis_lite.voice.normalization.tokenizer import tokenize_transcript
from jarvis_lite.voice.normalization.unicode_policy import (
    inspect_unicode_transcript,
    normalize_devanagari_digits,
)

_SILENCE_MARKERS = frozenset(
    {
        "[blank_audio]",
        "(blank audio)",
        "[silence]",
        "(silence)",
        "[music]",
        "(music)",
        "[applause]",
        "[laughter]",
        "[noise]",
        "...",
    }
)
_DESTRUCTIVE_VERBS_RE = re.compile(
    r"\b(?:delete|remove|erase|format|shutdown|shut\s+down|restart|reboot|kill|terminate|hatao|mita\s+do|shut\s*down\s*karo)\b"
    r"|हटाओ|मिटाओ|शट\s*डाउन",
    re.IGNORECASE,
)
_CONTEXT_PRONOUNS_RE = re.compile(
    r"\b(?:isko|usko|ise|use|is\s+window|us\s+window|is\s+video|that\s+app|this\s+app|woh\s+wala|ye\s+wala|woh|ye|this|that|it)\b"
    r"|इसको|उसको|इसे|उसे",
    re.IGNORECASE,
)
_DIR_KEYWORDS = (
    ("downloads", ("downloads", "download", "डाउनलोड्स", "डाउनलोड")),
    ("documents", ("documents", "document", "docs", "डॉक्यूमेंट्स")),
    ("desktop", ("desktop", "desk", "डेस्कटॉप")),
    ("projects", ("projects", "project", "प्रोजेक्ट्स")),
)

# Canonical Devanagari/Hinglish non-literal command word mapping -> Phase 05 BrainRouter syntax
_CANONICAL_DEVA_REPLACEMENTS: tuple[tuple[str, str], ...] = tuple(
    sorted(
        [
            ("गूगल क्रोम", "google chrome"),
            ("क्रोम ब्राउज़र", "google chrome"),
            ("क्रोम ब्राउजर", "google chrome"),
            ("क्रोम", "chrome"),
            ("नोटपैड", "notepad"),
            ("नोट पैड", "notepad"),
            ("कैलकुलेटर", "calculator"),
            ("कैलक्यूलेटर", "calculator"),
            ("वीएस कोड", "vs code"),
            ("वी एस कोड", "vs code"),
            ("वीएसकोड", "vscode"),
            ("एज", "edge"),
            ("फाइल एक्सप्लोरर", "file explorer"),
            ("फ़ाइल एक्सप्लोरर", "file explorer"),
            ("ब्राउज़र", "browser"),
            ("ब्राउजर", "browser"),
            ("यूट्यूब", "youtube"),
            ("गूगल", "google"),
            ("वॉल्यूम", "volume"),
            ("आवाज़", "awaaz"),
            ("आवाज", "awaaz"),
            ("खोल दो", "khol do"),
            ("खोलो", "kholo"),
            ("खोल", "khol"),
            ("बंद कर दो", "band kar do"),
            ("बंद करो", "band karo"),
            ("चलाओ", "chalao"),
            ("चालू करो", "chalu karo"),
            ("रोक दो", "rok do"),
            ("रोको", "roko"),
            ("सर्च करो", "search karo"),
            ("सर्च कर दो", "search kar do"),
            ("खोजो", "khojo"),
            ("ढूंढो", "dhundo"),
            ("लिखो", "likho"),
            ("टाइप करो", "type karo"),
            ("बनाओ", "banao"),
            ("बना दो", "bana do"),
            ("बढ़ाओ", "badhao"),
            ("घटाओ", "ghatao"),
            ("कम कर दो", "kam kar do"),
            ("कम करो", "kam karo"),
            ("मिनिमाइज़ करो", "minimize karo"),
            ("मैक्सिमाइज़ करो", "maximize karo"),
            ("दिखाओ", "dikhao"),
            ("बताओ", "batao"),
            ("कितनी है", "kitni hai"),
            ("कितना है", "kitna hai"),
            ("कर दो", "kar do"),
            ("करो", "karo"),
            ("सेट करो", "set karo"),
            ("मत", "mat"),
            ("नहीं", "nahi"),
            ("रहने दो", "rehne do"),
            ("फाइल", "file"),
            ("फ़ाइल", "file"),
            ("पीडीएफ", "pdf"),
            ("फोल्डर", "folder"),
            ("फ़ोल्डर", "folder"),
            ("डेस्कटॉप", "desktop"),
            ("डॉक्यूमेंट्स", "documents"),
            ("डाउनलोड्स", "downloads"),
            ("प्रोजेक्ट्स", "projects"),
            ("पर", "par"),
            ("में", "mein"),
            ("और", "aur"),
            ("प्रतिशत", "percent"),
            ("पहला", "pehla"),
            ("पहली", "pehli"),
            ("दूसरा", "dusra"),
            ("दूसरी", "dusri"),
            ("तीसरा", "teesra"),
            ("तीसरी", "teesri"),
            ("चौथा", "chautha"),
            ("चौथी", "chauthi"),
            ("पांचवा", "panchva"),
            ("पांचवी", "panchvi"),
            ("पाँचवीं", "panchvi"),
            ("वाली", "wali"),
            ("वाला", "wala"),
            ("इसको", "isko"),
            ("उसको", "usko"),
            ("इसे", "ise"),
            ("उसे", "use"),
            ("हाँ", "haan"),
        ]
        + [(k, str(v)) for k, v in EXTENDED_HINDI_NUMBER_WORDS.items() if not k.isascii()],
        key=lambda kv: (-len(kv[0]), kv[0]),
    )
)


class VoiceTranscriptNormalizer:
    """Offline literal-preserving Hindi/Hinglish/English normalizer (zero external APIs/LLMs)."""

    def __init__(
        self,
        *,
        config: VoiceNormalizationConfig | None = None,
        app_registry: ApplicationRegistry | None = None,
        preferred_browser: str = "google_chrome",
    ) -> None:
        self._cfg = config or VoiceNormalizationConfig()
        self._aliases = VoiceAliasResolver(
            app_registry=app_registry,
            preferred_browser=preferred_browser,
        )
        self._numbers = VoiceNumericParser()
        self._ordinals = VoiceOrdinalParser()

    @property
    def alias_resolver(self) -> VoiceAliasResolver:
        return self._aliases

    @property
    def phase5_aliases(self) -> AliasResolver:
        return self._aliases.phase5_resolver

    def inspect_capabilities(self) -> dict[str, Any]:
        return {
            "enabled": self._cfg.enabled,
            "supported_scripts": list(self._cfg.supported_scripts),
            "display_mode": self._cfg.display_mode,
            "preserve_raw_transcript": self._cfg.preserve_raw_transcript,
            "preserve_negation": self._cfg.preserve_negation,
            "preserve_literal_payloads": self._cfg.preserve_literal_payloads,
            "allow_fuzzy_suggestions": self._cfg.allow_fuzzy_suggestions,
            "allow_fuzzy_execution": self._cfg.allow_fuzzy_execution,
            "allow_external_translation": self._cfg.allow_external_translation,
            "hindi_number_words_count": len(EXTENDED_HINDI_NUMBER_WORDS),
            "devanagari_display_terms_count": len(REVIEWED_DEVANAGARI_DISPLAY_MAP),
        }

    def normalize(
        self,
        raw_text: str,
        *,
        transcript_id: str | None = None,
        revision: int = 1,
        user_corrected_text: str | None = None,
        language_hint: str = "auto",
        recognition_quality_flags: tuple[str, ...] = (),
        vad_uncertain: bool = False,
        display_mode: DisplayMode | str | None = None,
        cancelled: bool = False,
    ) -> NormalizedTranscript:
        t0 = time.perf_counter()
        tr_id = transcript_id or f"tr_{uuid.uuid4().hex[:10]}"
        source_text = user_corrected_text if user_corrected_text is not None else raw_text
        raw_immutable = raw_text if isinstance(raw_text, str) else ""
        mode = self._resolve_display_mode(display_mode)
        edits: list[NormalizationEdit] = []
        warnings: list[str] = []
        critical: list[CriticalToken] = []
        slots: dict[str, Any] = {}

        if cancelled:
            return NormalizedTranscript(
                transcript_id=tr_id,
                revision=revision,
                raw_text=raw_immutable,
                display_text=raw_immutable,
                display_mode=mode,
                canonical_command_text="",
                user_corrected_text=user_corrected_text,
                normalized_tokens=(),
                literal_spans=(),
                extracted_slots={},
                detected_intent_candidates=(),
                critical_tokens=(),
                normalization_edits=(),
                language_hint=language_hint,
                script_profile="unknown",
                recognition_quality_flags=recognition_quality_flags,
                warnings=("Transcript came from a cancelled capture/STT request.",),
                review_required=True,
                status=NormalizationStatus.CANCELLED,
                error_code="VOICE_REQUEST_CANCELLED",
                normalization_ms=(time.perf_counter() - t0) * 1000.0,
            )

        uni = inspect_unicode_transcript(source_text)
        if uni.disallowed_control_chars:
            return NormalizedTranscript(
                transcript_id=tr_id,
                revision=revision,
                raw_text=raw_immutable,
                display_text="",
                display_mode=mode,
                canonical_command_text="",
                user_corrected_text=user_corrected_text,
                normalized_tokens=(),
                literal_spans=(),
                extracted_slots={},
                detected_intent_candidates=(),
                critical_tokens=(),
                normalization_edits=(),
                language_hint=language_hint,
                script_profile=uni.script_profile,
                recognition_quality_flags=recognition_quality_flags,
                warnings=(f"Rejected control characters: {', '.join(uni.disallowed_control_chars)}",),
                review_required=True,
                status=NormalizationStatus.INVALID_TRANSCRIPT,
                error_code="TRANSCRIPT_INVALID",
                normalization_ms=(time.perf_counter() - t0) * 1000.0,
            )

        cleaned_ws = " ".join(uni.clean_text.split())
        if not cleaned_ws or cleaned_ws.lower() in _SILENCE_MARKERS or (cleaned_ws.startswith("[") and cleaned_ws.endswith("]")):
            return NormalizedTranscript(
                transcript_id=tr_id,
                revision=revision,
                raw_text=raw_immutable,
                display_text=cleaned_ws,
                display_mode=mode,
                canonical_command_text="",
                user_corrected_text=user_corrected_text,
                normalized_tokens=(),
                literal_spans=(),
                extracted_slots={},
                detected_intent_candidates=(),
                critical_tokens=(),
                normalization_edits=(),
                language_hint=language_hint,
                script_profile=uni.script_profile,
                recognition_quality_flags=recognition_quality_flags,
                warnings=("Transcript contains no actionable speech.",),
                review_required=True,
                status=NormalizationStatus.NO_SPEECH,
                error_code="TRANSCRIPT_EMPTY",
                normalization_ms=(time.perf_counter() - t0) * 1000.0,
            )

        if uni.has_unsupported_script and not (uni.has_latin or uni.has_devanagari):
            return NormalizedTranscript(
                transcript_id=tr_id,
                revision=revision,
                raw_text=raw_immutable,
                display_text=cleaned_ws,
                display_mode=mode,
                canonical_command_text="",
                user_corrected_text=user_corrected_text,
                normalized_tokens=(),
                literal_spans=(),
                extracted_slots={},
                detected_intent_candidates=(),
                critical_tokens=(),
                normalization_edits=(),
                language_hint=language_hint,
                script_profile=uni.script_profile,
                recognition_quality_flags=recognition_quality_flags,
                warnings=(f"Unsupported script tokens detected: {', '.join(uni.unsupported_chars)}",),
                review_required=True,
                status=NormalizationStatus.INVALID_TRANSCRIPT,
                error_code="TRANSCRIPT_UNSUPPORTED_SCRIPT",
                normalization_ms=(time.perf_counter() - t0) * 1000.0,
            )
        elif uni.has_unsupported_script:
            warnings.append("Mixed unsupported script characters present; verify literal text carefully.")

        # 1. Strip assistant-name & polite particles ONLY cleanly at grammar boundaries
        working, asst_prefix, polite_tokens = strip_grammar_prefixes(uni.clean_text)
        base_offset = max(0, uni.clean_text.find(working)) if working else 0
        if asst_prefix:
            edits.append(
                NormalizationEdit(
                    rule_id="strip_assistant_prefix",
                    raw_span=asst_prefix,
                    replacement="",
                    start_offset=0,
                    end_offset=len(asst_prefix),
                    reason="Removed grammar-boundary assistant prefix.",
                )
            )
        for ptok in polite_tokens:
            edits.append(
                NormalizationEdit(
                    rule_id="strip_polite_particle",
                    raw_span=ptok,
                    replacement="",
                    start_offset=0,
                    end_offset=len(ptok),
                    reason="Removed boundary polite particle without removing negations or query tokens.",
                )
            )

        # 2. Protect literal payloads BEFORE lexical alias/number/intent substitutions
        literal_spans, lit_warnings = (
            extract_protected_literal_spans(working, raw_offset_base=base_offset)
            if self._cfg.preserve_literal_payloads
            else ((), ())
        )
        warnings.extend(lit_warnings)
        protected_ranges = tuple(
            (sp.start_offset - base_offset, sp.end_offset - base_offset)
            for sp in literal_spans
            if sp.start_offset >= base_offset
        )
        for sp in literal_spans:
            cat = (
                CriticalTokenCategory.SEARCH_QUERY
                if sp.kind == "search_query"
                else (
                    CriticalTokenCategory.URL
                    if sp.kind == "url"
                    else (
                        CriticalTokenCategory.FILE_NAME
                        if sp.kind == "filename"
                        else CriticalTokenCategory.SEARCH_QUERY
                        if sp.kind == "email"
                        else CriticalTokenCategory.FILE_NAME
                        if sp.kind == "typed_text"
                        else CriticalTokenCategory.SEARCH_QUERY
                    )
                )
            )
            critical.append(
                CriticalToken(
                    category=cat,
                    raw_token=sp.raw_text,
                    normalized_interpretation=sp.protected_value,
                    start_offset=sp.start_offset,
                    end_offset=sp.end_offset,
                    mapping_rule=f"literal_span:{sp.kind}",
                    ambiguous=bool(sp.spelling_candidates),
                    review_required=sp.review_required,
                    evidence=(f"spelling_candidates={sp.spelling_candidates}",) if sp.spelling_candidates else (),
                )
            )
            if sp.kind in {"search_query", "quoted_literal"} and "query" not in slots:
                slots["query"] = sp.protected_value
            elif sp.kind == "typed_text":
                slots["text"] = sp.protected_value
            elif sp.kind == "filename":
                slots["filename"] = sp.protected_value
            elif sp.kind == "url":
                slots["url"] = sp.protected_value

        # 3. Negation, confirmation-word, & compound checks OUTSIDE protected literals
        neg_res = evaluate_voice_negation(working, literal_spans=literal_spans, base_offset=base_offset)
        for raw_n, ns, ne in neg_res.matched_tokens:
            cat = CriticalTokenCategory.CONFIRMATION_WORD if neg_res.is_confirmation_phrase else CriticalTokenCategory.NEGATION
            critical.append(
                CriticalToken(
                    category=cat,
                    raw_token=raw_n,
                    normalized_interpretation="CONFIRMATION_PHRASE" if neg_res.is_confirmation_phrase else "NEGATION",
                    start_offset=base_offset + ns,
                    end_offset=base_offset + ne,
                    mapping_rule="voice_negation_or_confirmation_guard",
                    ambiguous=neg_res.is_conflicting,
                    review_required=True,
                )
            )

        # 4. Tokenize & map intent tokens outside protected spans
        raw_tokens = tokenize_transcript(working)
        detected_intents = detect_intent_tokens(working, protected_ranges=protected_ranges)
        tokens = annotate_tokens_with_intents(raw_tokens, detected_intents)
        intent_candidates = tuple(dict.fromkeys(itok for itok, _r, _s, _e in detected_intents))
        for itok, raw_v, s, e in detected_intents:
            critical.append(
                CriticalToken(
                    category=CriticalTokenCategory.INTENT_VERB,
                    raw_token=raw_v,
                    normalized_interpretation=itok,
                    start_offset=base_offset + s,
                    end_offset=base_offset + e,
                    mapping_rule="reviewed_intent_lexicon",
                    ambiguous=itok.endswith("_CANDIDATE"),
                    review_required=True,
                )
            )

        # 5. Extract application / web-service aliases outside literal spans
        app_match = None
        if self._cfg.normalize_known_aliases:
            app_match = self._aliases.resolve_in_command(
                working,
                protected_ranges=protected_ranges,
                allow_fuzzy_suggestions=self._cfg.allow_fuzzy_suggestions,
            )
            if app_match is not None:
                if app_match.is_service:
                    slots["service"] = app_match.canonical_id
                elif app_match.canonical_id:
                    slots["application_alias"] = app_match.canonical_id
                    slots["application_registered"] = app_match.registered
                if app_match.fuzzy_candidates:
                    slots["fuzzy_application_candidates"] = list(app_match.fuzzy_candidates)
                    warnings.append(
                        f"Unknown application '{app_match.raw_token}'; close suggestions: {', '.join(app_match.fuzzy_candidates)} (fuzzy auto-launch disabled)."
                    )
                critical.append(
                    CriticalToken(
                        category=CriticalTokenCategory.APPLICATION_NAME,
                        raw_token=app_match.raw_token,
                        normalized_interpretation=app_match.canonical_id or "UNRESOLVED",
                        start_offset=base_offset + max(0, app_match.start_offset),
                        end_offset=base_offset + max(0, app_match.end_offset),
                        mapping_rule="application_registry_alias" if app_match.registered else "unregistered_or_service_alias",
                        ambiguous=app_match.ambiguous or not app_match.registered,
                        review_required=True,
                    )
                )

        # 6. Directory roots outside literal spans
        masked_non_lit = self._mask_ranges(working, protected_ranges)
        low_nl = masked_non_lit.lower()
        for root_id, kws in _DIR_KEYWORDS:
            for kw in kws:
                m_dir = re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", low_nl, re.IGNORECASE)
                if m_dir:
                    slots["root"] = root_id
                    critical.append(
                        CriticalToken(
                            category=CriticalTokenCategory.DIRECTORY,
                            raw_token=masked_non_lit[m_dir.start() : m_dir.end()],
                            normalized_interpretation=root_id,
                            start_offset=base_offset + m_dir.start(),
                            end_offset=base_offset + m_dir.end(),
                            mapping_rule="reviewed_root_alias",
                            review_required=True,
                        )
                    )
                    break
            if "root" in slots:
                break

        # 7. Numeric & ordinal parsing outside literal spans
        num_match = None
        if self._cfg.normalize_numeric_slots:
            num_match = self._numbers.extract_command_number(masked_non_lit, full_sentence=working)
            if num_match is not None:
                if num_match.ambiguous:
                    slots["numeric_ambiguous"] = True
                    warnings.append(num_match.reason or "Uncertain numeric value requires clarification.")
                elif num_match.is_relative:
                    slots["relative_value"] = num_match.value
                    # Clarify phrasing like "Volume 40 aur badhao" vs explicit step increase
                    if re.search(
                        r"(?:aur|और)\s+(?:badhao|ghatao|kam\s+karo|ब(?:ढ़|\u0922\u093c)ाओ|घटाओ|कम\s*करो)",
                        working,
                        re.IGNORECASE,
                    ):
                        slots["relative_ambiguous"] = True
                        warnings.append(
                            f"Relative phrase with number {num_match.value} is ambiguous (set to {num_match.value} vs adjust by {num_match.value})."
                        )
                else:
                    slots["numeric_value"] = num_match.value
                    slots["is_percentage"] = num_match.is_percentage

                cat = CriticalTokenCategory.RELATIVE_ADJUSTMENT if num_match.is_relative else CriticalTokenCategory.NUMERIC_VALUE
                critical.append(
                    CriticalToken(
                        category=cat,
                        raw_token=num_match.raw_token,
                        normalized_interpretation=str(num_match.value) if num_match.value is not None else "AMBIGUOUS",
                        start_offset=base_offset + num_match.start_offset,
                        end_offset=base_offset + num_match.end_offset,
                        mapping_rule="hindi_english_number_parser",
                        ambiguous=num_match.ambiguous or bool(slots.get("relative_ambiguous")),
                        review_required=True,
                    )
                )

        ord_match = None
        if self._cfg.normalize_ordinals:
            ord_match = self._ordinals.extract_ordinal(masked_non_lit)
            if ord_match is not None:
                slots["ordinal"] = ord_match.index_one_based
                slots["ordinal_domain"] = ord_match.domain
                slots["ordinal_domain_ambiguous"] = ord_match.domain_ambiguous
                critical.append(
                    CriticalToken(
                        category=CriticalTokenCategory.ORDINAL,
                        raw_token=ord_match.raw_token,
                        normalized_interpretation=f"index={ord_match.index_one_based},domain={ord_match.domain or 'contextual'}",
                        start_offset=base_offset + ord_match.start_offset,
                        end_offset=base_offset + ord_match.end_offset,
                        mapping_rule="reviewed_ordinal_parser",
                        ambiguous=ord_match.domain_ambiguous,
                        review_required=True,
                    )
                )

        # 8. Contextual pronouns and destructive action detection
        for m_ctx in _CONTEXT_PRONOUNS_RE.finditer(masked_non_lit):
            critical.append(
                CriticalToken(
                    category=CriticalTokenCategory.CONTEXT_REFERENCE,
                    raw_token=m_ctx.group(0),
                    normalized_interpretation="CONTEXT_TARGET",
                    start_offset=base_offset + m_ctx.start(),
                    end_offset=base_offset + m_ctx.end(),
                    mapping_rule="contextual_reference_token",
                    ambiguous=True,
                    review_required=True,
                )
            )
            slots["has_context_reference"] = True

        for m_dest in _DESTRUCTIVE_VERBS_RE.finditer(masked_non_lit):
            critical.append(
                CriticalToken(
                    category=CriticalTokenCategory.DESTRUCTIVE_ACTION,
                    raw_token=m_dest.group(0),
                    normalized_interpretation="BLOCKED_DESTRUCTIVE_VOICE_ACTION",
                    start_offset=base_offset + m_dest.start(),
                    end_offset=base_offset + m_dest.end(),
                    mapping_rule="destructive_voice_action_guard",
                    ambiguous=False,
                    review_required=True,
                )
            )
            slots["destructive_detected"] = True

        # 9. Build safe canonical_command_text preserving literal payloads intact
        canonical_cmd = self._build_canonical_command_text(
            working=working,
            literal_spans=literal_spans,
            base_offset=base_offset,
            app_match=app_match,
            num_match=num_match,
            edits=edits,
        )

        # 10. Determine NormalizationStatus & error_code
        status = NormalizationStatus.REVIEW_REQUIRED
        error_code: str | None = None
        clarification_reason: str | None = None

        if neg_res.is_negated:
            status = NormalizationStatus.NORMALIZED if not (vad_uncertain or recognition_quality_flags) else NormalizationStatus.REVIEW_REQUIRED
            error_code = neg_res.error_code or "TRANSCRIPT_NEGATION_DETECTED"
            clarification_reason = neg_res.reason
        elif neg_res.is_compound:
            status = NormalizationStatus.UNSUPPORTED
            error_code = "COMPOUND_COMMAND_UNSUPPORTED"
            clarification_reason = neg_res.reason
        elif neg_res.is_conflicting:
            status = NormalizationStatus.CLARIFICATION_REQUIRED
            error_code = "CONFLICTING_INSTRUCTION"
            clarification_reason = neg_res.reason
        elif num_match and (num_match.ambiguous or slots.get("relative_ambiguous")):
            status = NormalizationStatus.CLARIFICATION_REQUIRED
            error_code = "TRANSCRIPT_NUMBER_AMBIGUOUS"
            clarification_reason = (
                f"Sir, kya aap system value {num_match.value}% set karna chahte hain ya adjust karna chahte hain?"
                if num_match.value is not None
                else (num_match.reason or "Sir, exact number clear kar dijiye.")
            )
        elif app_match and app_match.fuzzy_candidates:
            status = NormalizationStatus.CLARIFICATION_REQUIRED
            error_code = "TRANSCRIPT_ALIAS_AMBIGUOUS"
            clarification_reason = (
                f"Sir, kya aap '{app_match.fuzzy_candidates[0]}' kholna chahte hain? Exact naam confirm karein."
            )
        elif any(sp.spelling_candidates for sp in literal_spans):
            status = NormalizationStatus.CLARIFICATION_REQUIRED
            error_code = "TRANSCRIPT_LITERAL_AMBIGUOUS"
            cand = next(sp.spelling_candidates[0] for sp in literal_spans if sp.spelling_candidates)
            clarification_reason = f"Sir, query spelling confirm karein: kya '{cand}' use karna hai?"

        display_text = render_display_transcript(
            raw_immutable if user_corrected_text is None else source_text,
            display_mode=mode,
            literal_spans=literal_spans,
        )

        return NormalizedTranscript(
            transcript_id=tr_id,
            revision=revision,
            raw_text=raw_immutable,
            display_text=display_text,
            display_mode=mode,
            canonical_command_text=canonical_cmd,
            user_corrected_text=user_corrected_text,
            normalized_tokens=tokens,
            literal_spans=literal_spans,
            extracted_slots=slots,
            detected_intent_candidates=intent_candidates,
            critical_tokens=tuple(critical),
            normalization_edits=tuple(edits),
            language_hint=language_hint,
            script_profile=uni.script_profile,
            recognition_quality_flags=recognition_quality_flags,
            warnings=tuple(dict.fromkeys(warnings)),
            review_required=True,
            is_negated=neg_res.is_negated,
            is_compound=neg_res.is_compound,
            is_confirmation_phrase=neg_res.is_confirmation_phrase,
            is_assistant_addressed=asst_prefix is not None,
            assistant_prefix=asst_prefix,
            status=status,
            error_code=error_code,
            clarification_reason=clarification_reason,
            normalization_ms=(time.perf_counter() - t0) * 1000.0,
        )

    def _resolve_display_mode(self, override: DisplayMode | str | None) -> DisplayMode:
        raw_mode = override.value if isinstance(override, DisplayMode) else str(override or self._cfg.display_mode).strip().lower()
        for m in DisplayMode:
            if m.value == raw_mode:
                return m
        return DisplayMode.ORIGINAL

    def _mask_ranges(self, text: str, ranges: tuple[tuple[int, int], ...]) -> str:
        if not ranges:
            return text
        chars = list(text)
        for s, e in ranges:
            if 0 <= s < e <= len(chars):
                for i in range(s, e):
                    chars[i] = " "
        return "".join(chars)

    def _build_canonical_command_text(
        self,
        *,
        working: str,
        literal_spans: tuple[LiteralSpan, ...],
        base_offset: int,
        app_match: Any,
        num_match: Any,
        edits: list[NormalizationEdit],
    ) -> str:
        # Mask protected literals cleanly with placeholders before non-literal normalization
        spans_rel = sorted(
            (sp for sp in literal_spans if sp.start_offset >= base_offset),
            key=lambda s: s.start_offset,
        )
        parts: list[str] = []
        cursor = 0
        placeholders: dict[str, LiteralSpan] = {}
        for idx, sp in enumerate(spans_rel):
            rs = sp.start_offset - base_offset
            re_ = sp.end_offset - base_offset
            if rs < cursor or re_ > len(working):
                continue
            parts.append(working[cursor:rs])
            ph = f"__VPH_{idx}__"
            parts.append(ph)
            placeholders[ph] = sp
            cursor = re_
        parts.append(working[cursor:])
        non_lit_view = "".join(parts)

        # Normalize Devanagari command & numeric words ONLY in non-literal segments
        canon = normalize_devanagari_digits(non_lit_view)
        for hi_word, lat_word in _CANONICAL_DEVA_REPLACEMENTS:
            canon = re.sub(rf"(?<!\w){re.escape(hi_word)}(?!\w)", lat_word, canon)

        # Replace Roman Hindi number words inside non-literal numeric matches
        if num_match is not None and not num_match.ambiguous and num_match.value is not None and not num_match.is_relative:
            raw_tok_digits = normalize_devanagari_digits(num_match.raw_token)
            if not raw_tok_digits.rstrip("% ").strip().isdigit():
                canon_num = f"{num_match.value}%" if num_match.is_percentage else str(num_match.value)
                canon = re.sub(
                    rf"(?<!\w){re.escape(num_match.raw_token)}(?!\w)",
                    canon_num,
                    canon,
                    count=1,
                    flags=re.IGNORECASE,
                )
                edits.append(
                    NormalizationEdit(
                        rule_id="normalize_numeric_slot",
                        raw_span=num_match.raw_token,
                        replacement=canon_num,
                        start_offset=base_offset + num_match.start_offset,
                        end_offset=base_offset + num_match.end_offset,
                        reason="Mapped reviewed numeric word/digit to canonical integer slot.",
                    )
                )

        # Normalize generic "browser" or reviewed Devanagari app alias cleanly for BrainRouter
        if app_match is not None and app_match.matched and not app_match.is_service and app_match.registered and app_match.canonical_id:
            if app_match.is_generic_browser:
                # Phase 05 BrainRouter already resolves "browser" -> preferred_browser cleanly
                canon = re.sub(r"(?<!\w)(?:ब्राउज़र|ब्राउजर)(?!\w)", "browser", canon)

        # Unmask protected literal spans cleanly (wrap unquoted search_query / typed_text in quotes so BrainRouter preserves exact payload)
        for ph, sp in placeholders.items():
            if sp.quoted:
                rep = sp.raw_text
            elif sp.kind in {"typed_text", "search_query"}:
                safe_inner = sp.protected_value.replace('"', "")
                rep = f'"{safe_inner}"'
            else:
                rep = sp.protected_value
            canon = canon.replace(ph, rep)

        return " ".join(canon.split())
