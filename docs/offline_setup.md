# Offline Dependency Installation Guide

## 1. Prepare Wheelhouse (On an Internet-Connected Windows x64 PC)
```powershell
.\scripts\prepare_wheelhouse.ps1 -Development
```
Or manually:
```powershell
py -3.14 -m pip download --only-binary=:all: --dest wheelhouse -r requirements\development.txt
```

## 2. Install Offline (On the Target PC)
```powershell
.\scripts\bootstrap.ps1 -Offline -Development -Wheelhouse .\wheelhouse
```
Or manually without PowerShell scripts:
```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements\base.txt
.\.venv\Scripts\python.exe -m pip install --no-index --find-links wheelhouse -r requirements\development.txt
.\.venv\Scripts\python.exe -m pip check
```

## Notes
- Wheels must match the target Python version (`3.14`), OS (`Windows`), and architecture (`win_amd64`).
- Offline installation fails explicitly if any required wheel is missing and never falls back to PyPI.
- Optional document/PDF extraction dependency `pypdf==7.3.1` is declared separately in `requirements/documents.txt` (`py3-none-any.whl`, zero transitive dependencies) and can be included in an authorized offline wheelhouse via `pip download --only-binary=:all: --dest wheelhouse -r requirements\documents.txt`.
- Declarative desktop workflows (`config/workflows/`) and starter templates (`assets/templates/`) operate completely offline using the Python standard library with zero additional runtime dependencies.
- Local LLM assets (`qwen2.5-0.5b-instruct-q4_k_m.gguf` and `llama-b13171-bin-win-cpu-x64.zip`) can be pre-staged and imported completely offline via `.\.venv\Scripts\python.exe -m scripts.prepare_local_model --offline-import --model-file <path> --runtime-zip <path>` (see [`docs/local_model_setup.md`](file:///d:/ai%20bot/docs/local_model_setup.md)).
