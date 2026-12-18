# Dependency Management

- `base.txt`: Minimal runtime dependencies required by currently implemented functionality (`psutil`, `pycaw`, `comtypes`, `playwright`, `sounddevice`). Note: `sounddevice` uses `RawInputStream` with CFFI buffers without requiring NumPy.
- `development.txt`: Development, testing, and linting tools (`pytest`, `ruff`) plus `base.txt`.
- `../requirements-audit.txt`: Preserved for Part 1.1 compatibility; references `base.txt` and `pytest`.

Future optional groups (`speech-recognition`, `speech-synthesis`, `local-ai`, `ocr`, `packaging`) will be added when their respective phases begin.
