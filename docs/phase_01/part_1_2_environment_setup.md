# Phase 01, Part 1.2 — Repository and Environment Setup

## Overview
Part 1.2 establishes the Git repository, centralized project metadata (`jarvis_lite/project_info.py`), separated dependency declarations (`requirements/base.txt`, `requirements/development.txt`), `pyproject.toml`, editor/Git conventions (`.editorconfig`, `.gitattributes`, `.gitignore`), `AGENTS.md`, bootstrap/wheelhouse/test PowerShell scripts, and `scripts/verify_environment.py`.

## Manual Setup (No PowerShell Script Execution Required)
```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\base.txt
.\.venv\Scripts\python.exe -m pip install -r requirements\development.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m scripts.verify_environment --development
.\.venv\Scripts\python.exe -m pytest
```
