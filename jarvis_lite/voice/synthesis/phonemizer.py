"""English & Hindi Devanagari phonemization frontend and Kokoro v1.0 vocab token mapper."""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from typing import Any

from jarvis_lite.voice.synthesis.errors import TtsError

_ESPEAK_LANG_MAP = {
    "en-gb": "en-gb",
    "en-us": "en-us",
    "hi-in": "hi",
}


def probe_phonemizer_dependencies() -> tuple[bool, bool, str]:
    """Inspect phonemizer + espeakng_loader availability safely without side effects."""
    p_spec = importlib.util.find_spec("phonemizer")
    e_spec = importlib.util.find_spec("espeakng_loader")
    if p_spec is None or e_spec is None:
        missing = [n for n, sp in (("phonemizer", p_spec), ("espeakng-loader", e_spec)) if sp is None]
        return False, False, f"Optional phonemizer dependencies missing in .venv: {', '.join(missing)}."
    try:
        import espeakng_loader  # type: ignore[import-not-found]
        from phonemizer.backend import EspeakBackend  # type: ignore[import-not-found]

        lib_path = espeakng_loader.get_library_path()
        data_path = espeakng_loader.get_data_path()
        _ = EspeakBackend
        return True, True, f"phonemizer + espeakng_loader ready (lib={lib_path}, data={data_path})."
    except Exception as exc:  # noqa: BLE001
        return True, False, f"Phonemizer runtime load failed: {exc}"


@dataclass(frozen=True)
class PhonemeSequence:
    phonemes: str
    token_ids: tuple[int, ...]
    language_tag: str
    frontend_name: str
    content_token_count: int


def tokenize_phonemes_to_kokoro_ids(
    *,
    phonemes: str,
    vocab: dict[str, int],
    max_context_tokens: int = 510,
) -> tuple[int, ...]:
    """Convert IPA string strictly into padded Kokoro token IDs [0, ..., 0]; never drops unknown symbols silently."""
    raw = (phonemes or "").strip()
    if not raw:
        raise TtsError("TTS_SYNTHESIS_FAILED", "Phonemizer produced empty phoneme output.")

    unknown: list[str] = []
    ids: list[int] = []
    for ch in raw:
        if ch in vocab:
            ids.append(int(vocab[ch]))
        elif ch in ("\n", "\r", "\t"):
            if " " in vocab:
                ids.append(int(vocab[" "]))
        else:
            unknown.append(ch)

    if unknown:
        uniq = "".join(dict.fromkeys(unknown))
        raise TtsError(
            "TTS_UNKNOWN_PHONEME",
            f"Phoneme symbol(s) {uniq!r} absent from Kokoro model vocabulary; silent dropping disallowed.",
        )

    if len(ids) > max_context_tokens:
        raise TtsError(
            "TTS_CONTEXT_LIMIT_EXCEEDED",
            f"Phoneme token count {len(ids)} exceeds Kokoro max context ({max_context_tokens}); silent truncation disallowed.",
        )

    return tuple([0] + ids + [0])


class DualFrontendPhonemizer:
    """Separately routes English and Hindi Devanagari via verified eSpeak NG + Kokoro vocabulary."""

    def __init__(
        self,
        *,
        vocab: dict[str, int],
        max_context_tokens: int = 510,
        backend_factory: Any = None,
    ) -> None:
        self._vocab = dict(vocab)
        self._max_context_tokens = int(max_context_tokens)
        self._backend_factory = backend_factory
        self._backends: dict[str, Any] = {}

    def _get_espeak_backend(self, lang_tag: str) -> Any:
        es_lang = _ESPEAK_LANG_MAP.get(lang_tag)
        if not es_lang:
            raise TtsError("TTS_LANGUAGE_UNSUPPORTED", f"No phonemizer mapping for '{lang_tag}'.")
        if es_lang in self._backends:
            return self._backends[es_lang]

        if self._backend_factory is not None:
            b = self._backend_factory(es_lang)
            self._backends[es_lang] = b
            return b

        ok, compat, note = probe_phonemizer_dependencies()
        if not ok or not compat:
            raise TtsError("TTS_PHONEMIZER_UNAVAILABLE", note)

        import espeakng_loader  # type: ignore[import-not-found]
        from phonemizer.backend import EspeakBackend  # type: ignore[import-not-found]
        from phonemizer.backend.espeak.wrapper import EspeakWrapper  # type: ignore[import-not-found]

        EspeakWrapper.set_library(espeakng_loader.get_library_path())
        EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
        b = EspeakBackend(
            language=es_lang,
            preserve_punctuation=True,
            with_stress=True,
        )
        self._backends[es_lang] = b
        return b

    def phonemize_and_encode(self, *, text: str, language_tag: str) -> PhonemeSequence:
        from jarvis_lite.voice.text_normalization.phoneme_processor import (
            apply_reviewed_phoneme_compatibility,
            prepare_text_for_espeak_frontend,
        )

        backend = self._get_espeak_backend(language_tag)
        clean_text = prepare_text_for_espeak_frontend(text, language_tag=language_tag)
        res = backend.phonemize([clean_text], strip=True)
        raw_phonemes = str(res[0] if isinstance(res, list) and res else res).strip()
        phonemes = apply_reviewed_phoneme_compatibility(raw_phonemes, self._vocab)
        token_ids = tokenize_phonemes_to_kokoro_ids(
            phonemes=phonemes,
            vocab=self._vocab,
            max_context_tokens=self._max_context_tokens,
        )
        return PhonemeSequence(
            phonemes=phonemes,
            token_ids=token_ids,
            language_tag=language_tag,
            frontend_name=f"espeakng:{_ESPEAK_LANG_MAP[language_tag]}",
            content_token_count=max(0, len(token_ids) - 2),
        )
