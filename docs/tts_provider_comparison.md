# TTS Provider Comparison (Phase 07, Part 7.5)

| Provider | Status | Languages | Sample Rate | RTF / Speed | RAM / Storage | License |
|---|---|---|---|---|---|---|
| **Kokoro-82M ONNX (`kokoro_onnx`)** | Operational (`VERIFICATION_PENDING` human listening) | `en-gb`, `en-us`, `hi-in` (`bm_george`, `hm_omega`) | `24000 Hz` | `~0.38` RTF warm EN | `~93.4 MB` assets / `~108 MB` RSS | Apache-2.0 model; GPL-3.0+ espeak-ng |
| **Windows SAPI (`windows_sapi`)** | `QUALIFIED_WITH_LIMITATIONS` | `en-us` (`Microsoft David/Zira Desktop`); **no Hindi voice installed** | `22050 Hz` | `~0.013` RTF EN | Built-in OS COM | Windows OS built-in |
| **Piper (`piper`)** | `DISABLED` (optional) | Per-voice (`hi_IN-rohan-medium`, `en_GB-alan-low`) | `16000–22050 Hz` | CPU-only | `~34.8 MB` wheel + voice ONNX | `GPL-3.0-or-later` (`piper-tts`) |
| **Text-Only (`text_only`)** | `QUALIFIED` | `en`, `hi`, `hinglish` | N/A | Instant | `0 MB` | Workspace license |

## Language-Aware Fallback Policy
`Static-phrase cache (if eligible) -> Preferred qualified local provider -> Language-compatible alternative -> Installed qualified SAPI (English only) -> Text-only`
- Hindi requests **never** fall back to an English-only Windows SAPI voice (`TTS_HINDI_SAPI_UNAVAILABLE`).
- Partial playback already started **never** replays from the beginning on a fallback provider.
