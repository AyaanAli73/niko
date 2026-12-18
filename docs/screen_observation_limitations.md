# Screen Observation & Interaction Limitations (Phase 08, Part 8.5)

## Unsupported Interfaces
`assess_interface_support` (`jarvis_lite/vision/verification/unsupported_interfaces.py`) conservatively refuses and requests manual user takeover (`allow_unsafe_coordinate_fallback = false`) for:
- Games and 3D engines (`game_or_3d`)
- Canvas / WebGL elements without accessible DOM targets (`canvas_or_webgl`)
- Custom-rendered controls lacking semantic UIA/DOM identity (`custom_rendered`)
- Secure desktops, UAC prompts, credential interfaces, and DRM content (`protected_or_uac`)

## Causal & TOCTOU Limitations
- Observing an expected state does not prove JARVIS caused it if another process or user acted concurrently.
- OCR confidence scores are not calibrated probabilities and never override semantic uncertainty.
