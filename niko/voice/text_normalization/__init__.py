"""Part 7.2 Multilingual TTS Text Normalization package."""

from niko.voice.text_normalization.english_numbers import (
    int_to_english_words,
    numeric_string_to_english,
    ordinal_to_english_words,
)
from niko.voice.text_normalization.hindi_numbers import (
    HINDI_0_TO_100,
    int_to_hindi_words,
    numeric_string_to_hindi,
    ordinal_to_hindi_words,
)
from niko.voice.text_normalization.models import (
    CodeSwitchingStrategy,
    PhonemeValidationReport,
    ResponseStatusMetadata,
    SpeechNormalizationResult,
    SpeechPlan,
    SpeechPrivacyStatus,
    SpeechSegment,
    TextSpan,
    TransformationEdit,
)
from niko.voice.text_normalization.normalization_service import SpeechNormalizer
from niko.voice.text_normalization.phoneme_processor import (
    apply_reviewed_phoneme_compatibility,
    phonemize_and_validate_segment,
)
from niko.voice.text_normalization.pronunciation_lexicon import (
    LexiconEntry,
    PronunciationLexiconEngine,
    load_pronunciation_lexicons,
)
from niko.voice.text_normalization.roman_hindi import RomanHindiConverter
from niko.voice.text_normalization.semantic_validation import validate_semantic_integrity
from niko.voice.text_normalization.unicode_policy import (
    classify_and_scan_protected_spans,
    contains_devanagari,
    normalize_devanagari_digits,
    validate_and_nfc_text,
)

__all__ = [
    "HINDI_0_TO_100",
    "CodeSwitchingStrategy",
    "LexiconEntry",
    "PhonemeValidationReport",
    "PronunciationLexiconEngine",
    "ResponseStatusMetadata",
    "RomanHindiConverter",
    "SpeechNormalizationResult",
    "SpeechNormalizer",
    "SpeechPlan",
    "SpeechPrivacyStatus",
    "SpeechSegment",
    "TextSpan",
    "TransformationEdit",
    "apply_reviewed_phoneme_compatibility",
    "classify_and_scan_protected_spans",
    "contains_devanagari",
    "int_to_english_words",
    "int_to_hindi_words",
    "load_pronunciation_lexicons",
    "normalize_devanagari_digits",
    "numeric_string_to_english",
    "numeric_string_to_hindi",
    "ordinal_to_english_words",
    "ordinal_to_hindi_words",
    "phonemize_and_validate_segment",
    "validate_and_nfc_text",
    "validate_semantic_integrity",
]
