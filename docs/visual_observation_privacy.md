# Visual Observation Privacy & Safety (Phase 08, Part 8.3)

## Locked Defaults
- `[screen.capture].enabled = false`
- `[screen.ocr].enabled = false`
- `[screen.capture].save_screenshots = false`
- `[screen.ocr.privacy].save_processed_images = false`
- `[screen.ocr.privacy].save_raw_ocr_output = false`
- `[screen.ocr.privacy].allow_temporary_image_files = false`
- `[screen.ocr.privacy].allow_cloud_ocr = false`
- `[screen.ocr.privacy].allow_model_direct_observation = false`

## Read-Only Guarantees
- All 7 `vision.ocr_*` tools in `ToolRegistry` are `ToolRiskLevel.READ_ONLY`.
- `doctor` / `run_health_check` and `vision.ocr_status` never capture screenshots.
- Session-bound OCR references (`O001`, `OL001`) expire after `observation_ttl_seconds` (`10s`) and invalidate on cross-session access or target window movement (`TARGET_CHANGED`).
