# Multilingual Voice Evaluation & Idle Resource Benchmarks (Phase 06, Part 6.5)

## 1. Canonical 10-Command Quiet & Noise Corpus
Defined in `jarvis_lite/voice/evaluation/corpus_loader.py` (`CANONICAL_PHASE_06_TEN_COMMANDS`):
1. `Open Chrome.`
2. `Jarvis, browser khol do.`
3. `Volume chalis kar do.`
4. `Volume pachas kar do.`
5. `Chrome mat kholo.`
6. `YouTube par Blender animation tutorial search karo.`
7. `Search YouTube for C++ tutorials.`
8. `Downloads mein PDF files dhundo.`
9. `Notepad mein Hello World likho.`
10. `जार्विस, क्रोम खोलो।`

## 2. Evaluation Principles
- Expected transcripts and raw recognizer transcripts are stored separately (`evaluation_metrics.py` comparison normalization never mutates literal tool queries or outputs).
- Vosk single-language providers are evaluated strictly on compatible subsets (`NOT_APPLICABLE_SINGLE_LANGUAGE` recorded transparently when utterances are outside that model's language).
- Corpus evaluations run in `PREVIEW_ONLY` mode with **zero real desktop tool execution**.
- Idle benchmarks (`scripts/benchmark_voice_idle.py`) distinguish single-core CPU % from normalized total-machine CPU % (`single_core / logical_cpus`) and measure `wake_frame_latency_p95_ms` against the `80 ms` frame interval plus microphone cleanup upon disablement.
