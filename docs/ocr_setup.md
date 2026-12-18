# Offline Tesseract OCR Setup (Phase 08, Part 8.3)

## Overview
JARVIS Lite uses a standalone CPU-only **Tesseract 5.x** executable (`runtimes/tesseract/tesseract.exe` or system `PATH`) with **tessdata_fast** (`eng.traineddata`, `hin.traineddata`) under `models/ocr/tessdata/`, plus **Pillow (`pillow==13.0.0`)** in `requirements/vision-ocr.txt`.

## Policies
- `automatic_downloads = false`
- `use_gpu = false`
- `allow_cloud_ocr = false`
- `allow_temporary_image_files = false` (stdin/stdout pipes only, `shell=False`)

## Allowed Language Modes
- `eng`
- `hin`
- `eng+hin` (default)
- `hin+eng`

## Asset Preparation & Verification
```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_ocr_assets --plan --json
.\.venv\Scripts\python.exe -m scripts.prepare_ocr_assets --verify --json
```
