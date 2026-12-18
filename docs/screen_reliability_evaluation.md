# Screen Reliability Evaluation (Phase 08, Part 8.5)

## Evaluation Corpus
`tests/fixtures/screen_verification/verification_cases.jsonl` contains `120` structured English, Hindi, and Hinglish cases across:
- `30` UIA observation cases
- `25` Browser DOM & document cases
- `20` OCR & coordinate-mapping cases
- `25` Target-selection & interaction cases
- `20` Verification, privacy & unsupported-interface cases

## Running Evaluation & Benchmarks
```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_screen_understanding --full --save-report --json
.\.venv\Scripts\python.exe -m scripts.benchmark_screen_understanding --synthetic --save-report --json
```
