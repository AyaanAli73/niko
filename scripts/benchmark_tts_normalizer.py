"""Benchmark Part 7.2 TTS normalizer initialization, latency, memory, phonemization, & synthesis."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time

import psutil

from jarvis_lite.config.manager import ConfigurationManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.voice.normalizer import SpeechNormalizer
from jarvis_lite.voice.synthesis.asset_manager import extract_kokoro_vocab
from jarvis_lite.voice.text_normalization.phoneme_processor import phonemize_and_validate_segment


def _pct95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round(0.95 * (len(s) - 1))))
    return s[idx]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark TTS text normalizer & phoneme processing.")
    parser.add_argument("--iterations", type=int, default=200)
    parser.add_argument("--save-report", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    root = resolve_project_root()
    cfg = ConfigurationManager(project_root=root).load().config
    proc = psutil.Process()
    rss_before = proc.memory_info().rss / (1024 * 1024)

    t_init0 = time.monotonic()
    norm = SpeechNormalizer(config=cfg, project_root=root)
    init_ms = (time.monotonic() - t_init0) * 1000.0

    samples = [
        ("Volume 40% hai.", "hi"),
        ("8 GB RAM and 500 ms latency on Python 3.14.4.", "en"),
        ("VS Code ready hai, lekin project create nahi hua.", "hinglish"),
        ("₹25.50 aur 14 December 2026 ko 10:30 PM par.", "hi"),
    ]

    lat_ms: list[float] = []
    iters = max(10, int(args.iterations))
    for i in range(iters):
        txt, lang = samples[i % len(samples)]
        t0 = time.monotonic()
        norm.normalize(txt, language=lang)
        lat_ms.append((time.monotonic() - t0) * 1000.0)

    # Phonemization latency (when Kokoro vocab & phonemizer available)
    phon_ms: list[float] = []
    tok_counts: list[int] = []
    cfg_p = (root / "models" / "tts" / "kokoro" / "config.json").resolve()
    tok_p = (root / "models" / "tts" / "kokoro" / "tokenizer.json").resolve()
    vocab, _s, _e = extract_kokoro_vocab(cfg_p, tok_p) if cfg_p.is_file() else (None, "", None)
    if vocab:
        for txt, lang in samples:
            nr = norm.normalize(txt, language=lang)
            for seg in nr.segments:
                t0 = time.monotonic()
                pr = phonemize_and_validate_segment(text=seg.normalized_text, language_tag=seg.language, vocab=vocab)
                phon_ms.append((time.monotonic() - t0) * 1000.0)
                if pr.valid:
                    tok_counts.append(pr.content_token_count)

    rss_after = proc.memory_info().rss / (1024 * 1024)
    report = {
        "benchmark": "phase_07_part_7_2_normalizer",
        "iterations": iters,
        "init_ms": round(init_ms, 2),
        "warm_norm_median_ms": round(statistics.median(lat_ms), 4),
        "warm_norm_p95_ms": round(_pct95(lat_ms), 4),
        "advisory_p95_target_ms": 20.0,
        "meets_p95_target": _pct95(lat_ms) <= 20.0,
        "phonemize_sample_median_ms": round(statistics.median(phon_ms), 2) if phon_ms else None,
        "max_phoneme_tokens_sample": max(tok_counts) if tok_counts else 0,
        "rss_before_mb": round(rss_before, 2),
        "rss_after_mb": round(rss_after, 2),
        "rss_delta_mb": round(rss_after - rss_before, 2),
    }
    if args.save_report:
        out_p = root / "docs" / "reports" / "tts_normalizer_benchmark_latest.json"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2) if args.json else f"Normalizer median={report['warm_norm_median_ms']}ms p95={report['warm_norm_p95_ms']}ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
