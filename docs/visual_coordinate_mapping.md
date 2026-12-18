# Visual Coordinate Mapping (Phase 08, Part 8.3)

## Coordinate Spaces
1. `physical_screen_pixels`: Win32 physical screen coordinates (`origin_x`, `origin_y` from `ResolvedForegroundTarget.bounds`).
2. `original_image_pixels`: Captured frame coordinates before preprocessing.
3. `processed_image_pixels`: Coordinates emitted by Tesseract TSV after optional crop, upscale (`scale_x`, `scale_y`), and padding (`padding_left`, `padding_top`).

## Inverse Mapping
`jarvis_lite/vision/visual/coordinate_mapper.py` maps every `OCRWord` box back cleanly:
- `transform_processed_box_to_original(left, top, width, height, transform)`
- `transform_processed_box_to_screen(left, top, width, height, transform)` (returns `None` when `mapping_verified=False`).
