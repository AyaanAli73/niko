"""Reviewed English, Hindi Devanagari, and Hinglish ordinal and domain-reference parser."""

from __future__ import annotations

import re
from dataclasses import dataclass

from jarvis_lite.brain.number_parser import SUPPORTED_ORDINALS, NumericArgumentParser

_EXTRA_ORDINALS: dict[str, int] = {
    **SUPPORTED_ORDINALS,
    "pahla": 1, "pahli": 1, "pehli": 1, "पहला": 1, "पहली": 1,
    "doosri": 2, "doosra": 2, "dusri": 2, "dusra": 2, "दूसरा": 2, "दूसरी": 2,
    "tisra": 3, "tisri": 3, "teesra": 3, "teesri": 3, "तीसरा": 3, "तीसरी": 3,
    "chautha": 4, "chauthi": 4, "चौथा": 4, "चौथी": 4,
    "paanchva": 5, "paanchvi": 5, "panchva": 5, "panchvi": 5, "पाँचवाँ": 5, "पाँचवीं": 5, "पाँचवा": 5, "पांचवीं": 5,
}

_DOMAIN_WORDS: dict[str, tuple[str, ...]] = {
    "video_result": ("video", "result", "link", "वीडियो", "रिजल्ट", "परिणाम"),
    "file_document": ("file", "document", "pdf", "फाइल", "फ़ाइल", "डॉक्यूमेंट", "पीडीएफ"),
    "browser_tab": ("tab", "टैब"),
    "page": ("page", "पेज", "पृष्ठ"),
}

_AMBIGUOUS_UNIT_NOUNS = frozenset({"wali", "wala", "one", "wali.", "वाला", "वाली"})


@dataclass(frozen=True)
class OrdinalMatch:
    matched: bool
    index_one_based: int | None
    raw_token: str
    domain: str | None
    start_offset: int
    end_offset: int
    domain_ambiguous: bool = False


class VoiceOrdinalParser:
    """Resolves reviewed ordinals and distinguishes domain-bound vs ambiguous references."""

    def __init__(self, base_parser: NumericArgumentParser | None = None) -> None:
        self._base = base_parser or NumericArgumentParser()

    def extract_ordinal(self, text: str) -> OrdinalMatch | None:
        sorted_keys = sorted(_EXTRA_ORDINALS.keys(), key=lambda s: (-len(s), s))
        low = text.lower()
        for key in sorted_keys:
            m = re.search(rf"(?<!\w){re.escape(key)}(?!\w)", low, re.IGNORECASE)
            if not m:
                continue
            val = _EXTRA_ORDINALS[key]
            # Look closely at the immediate following words (or sentence) for explicit domain
            after = low[m.end() : m.end() + 36].strip()
            before = low[max(0, m.start() - 20) : m.start()].strip()
            window = f"{before} {after}"

            matched_domain: str | None = None
            for dom, kws in _DOMAIN_WORDS.items():
                if any(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", window, re.IGNORECASE) for kw in kws):
                    matched_domain = dom
                    break

            raw_tok = text[m.start() : m.end()]
            if matched_domain is None:
                # Phrases like "पहली वाली चलाओ" / "first one" omit explicit domain -> ambiguous until context
                amb = any(w in after.split()[:2] for w in _AMBIGUOUS_UNIT_NOUNS) or True
                return OrdinalMatch(
                    matched=True,
                    index_one_based=val,
                    raw_token=raw_tok,
                    domain=None,
                    start_offset=m.start(),
                    end_offset=m.end(),
                    domain_ambiguous=amb,
                )

            return OrdinalMatch(
                matched=True,
                index_one_based=val,
                raw_token=raw_tok,
                domain=matched_domain,
                start_offset=m.start(),
                end_offset=m.end(),
                domain_ambiguous=False,
            )
        return None
