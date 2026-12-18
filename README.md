<div align="center">

# JARVIS Lite

**Offline-first, CPU-first Windows Desktop AI Assistant**  
*Voice-first, resource-conscious local intelligence with real PC control in English, Hindi, and Hinglish — zero paid AI APIs.*

![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=for-the-badge&logo=windows)
![Python](https://img.shields.io/badge/Python-3.14%20x64-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Paid APIs](https://img.shields.io/badge/Paid%20AI%20APIs-0-10B981?style=for-the-badge)
![Build Progress](https://img.shields.io/badge/Blueprint%20Progress-42%2F60%20Parts%20(70%25)-0EA5E9?style=for-the-badge)

</div>

> **Suggested GitHub Repository Description:**  
> `Offline-first, CPU-first Windows desktop AI assistant in Python supporting English, Hindi & Hinglish commands with local Qwen2.5 + llama.cpp, Whisper STT, Kokoro ONNX TTS, Playwright browser control, UIA/DOM/OCR screen understanding, and bounded multi-step agent execution.`

---

## Overview

**JARVIS Lite** is a modular, local-first Windows desktop assistant built against the 12-phase / 60-part [JARVIS Lite Blueprint](JARVIS_Lite_Blueprint_English.pdf).  
Every AI proposal is treated as **untrusted data**: only deterministic schema validation, explicit permission checks, and verified tool execution can operate the PC.

### Core Principles
- **Offline & CPU-First**: Runs locally on standard Windows 10/11 x64 machines without a dedicated GPU or paid cloud AI APIs.
- **Multilingual**: Understands and responds in **English**, **Hindi (Devanagari)**, and **Hinglish**.
- **Rules-First Hybrid Intelligence**: Deterministic fast path for clear commands; bounded local `Qwen2.5-0.5B-Instruct` (`llama.cpp`) for structured JSON planning when needed.
- **Safety by Architecture**: Allowlisted apps and file roots, bound confirmations, monotonic budgets, single desktop input ownership, and an always-available emergency stop.

---

## Blueprint Progress (`42 / 60` Parts Implemented — `70%`)

Tracked against **JARVIS Lite Blueprint v1.0** (12 Phases × 5 Parts = 60 Build Parts):

| Phase | Focus | Parts Done | Status | Key Modules |
| :---: | :--- | :---: | :---: | :--- |
| **01** | **Foundation & Environment** | `5 / 5` | ✅ Complete | `diagnostics/`, `jarvis_lite/{config,core,commands,session,interface}/` |
| **02** | **Windows Automation Core** | `5 / 5` | ✅ Complete | `jarvis_lite/tools/{apps,windows,mouse_tools,keyboard_tools,audio,display,media,power,registry,executor}.py` |
| **03** | **Browser & Web Actions** | `5 / 5` | ✅ Complete | `jarvis_lite/tools/browser.py`, `browser_control/` (Playwright, Search, DOM, Media, Tabs, Recovery) |
| **04** | **Files, Typing & Workflows** | `5 / 5` | ✅ Complete | `jarvis_lite/tools/{files,text,documents,workflows}.py`, `file_control/`, `document_control/`, `workflow_control/` |
| **05** | **Local Intelligence & Routing** | `5 / 5` | ✅ Complete | `jarvis_lite/brain/` (Rules-first router, `llama.cpp` Qwen2.5-0.5B, structured JSON planner, corpus eval) |
| **06** | **Offline Speech Recognition** | `5 / 5` | ✅ Complete | `jarvis_lite/voice/` (Mic capture, VAD, `whisper.cpp` tiny, Hinglish normalization, Vosk, openWakeWord) |
| **07** | **Natural Voice & Personality** | `5 / 5` | ✅ Complete | `jarvis_lite/voice/` (Kokoro 82M ONNX, SAPI/Piper fallback, TTS normalizer, personality, async queue & cache) |
| **08** | **Screen Understanding** | `5 / 5` | ✅ Complete | `jarvis_lite/vision/` (Windows UIA tree, Playwright DOM, Tesseract OCR, target ranking & post-action verification) |
| **09** | **Multi-Step Agent & Memory** | `2 / 5` | 🚧 In Progress | `jarvis_lite/agent/` (**9.1** State Machine & Ownership ✅, **9.2** Multi-Step Planner & `WorkflowExecutor` ✅; **9.3–9.5** Pending) |
| **10** | **Security, Privacy & Permissions** | `0 / 5` | ⏳ Planned | Unified risk policy, confirmation binding, global stop hotkey, adversarial tests |
| **11** | **Desktop UI & Optimization** | `0 / 5` | ⏳ Planned | Tkinter dashboard, settings UI, worker lifecycle, performance instrumentation |
| **12** | **Testing, Packaging & Release** | `0 / 5` | ⏳ Planned | End-to-end regression, PyInstaller `onedir` build, offline installer & model packs |

> **Milestone Summary:**
> - **v0.1 (Phases 01–04):** Text-controlled PC MVP — **Done** (`20/20`)
> - **v0.2 (Phases 05–07):** Offline intelligence, STT & neural TTS — **Done** (`15/15`)
> - **v0.3 (Phases 08–10):** Screen-aware, bounded multi-step agent — **In Progress** (`7/15`: Phase 08 `5/5`, Phase 09 `2/5`)
> - **v1.0 (Phases 11–12):** Desktop UI & packaged Windows release — **Planned** (`0/10`)

---

## Architecture Pipeline

```text
01. VOICE / TEXT INPUT     ──► Push-to-talk / Whisper Tiny / Hinglish normalization
02. ROUTER + LOCAL PLANNER ──► Rules-first fast path; local Qwen2.5-0.5B structured JSON
03. VALIDATION + PERMISSION──► PlanValidator (<=8 steps), ToolRegistry schema, confirmation
04. TOOL EXECUTOR          ──► Apps / Windows / Browser / Files / Text / Audio
05. OBSERVE + VERIFY       ──► UIA / DOM / OCR verification, $ref store, bounded retry
06. RESPOND + MEMORY       ──► Evidence-based templates, Kokoro 82M ONNX / SAPI speech
```

---

## Technology Stack

| Layer | Choice | Notes |
| :--- | :--- | :--- |
| **Runtime** | Python 3.14 x64 (Windows 10/11) | Virtual environment in `.venv/` |
| **Local LLM** | `Qwen2.5-0.5B-Instruct` Q4 GGUF + `llama.cpp` | Loopback-only (`127.0.0.1`), CPU-only, lazy-loaded |
| **Speech Input (STT)** | `whisper.cpp` multilingual tiny / Vosk | Optional `openWakeWord` (`hey_jarvis`), push-to-talk default |
| **Speech Output (TTS)** | Kokoro 82M ONNX / Windows SAPI / Piper | Hindi & English voices, half-duplex mic coordination |
| **OS & Browser** | `pywinauto`, `PyAutoGUI`, `pycaw`, Playwright | Semantic UIA/DOM first, isolated browser profile |
| **Screen Observation** | Windows UIA, Playwright DOM, Tesseract OCR | Read-only observation, sensitive field redaction |
| **Testing & Lint** | `pytest`, `ruff` | Offline fixtures + Windows smoke tests |

---

## Quick Start

### 1. Create Virtual Environment & Install Dependencies
Using the PowerShell bootstrap script:
```powershell
.\scripts\bootstrap.ps1 -Development
```
Or manually:
```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\base.txt
.\.venv\Scripts\python.exe -m pip install -r requirements\development.txt
.\.venv\Scripts\python.exe -m pip check
```

### 2. Validate Configuration & Run Diagnostics
```powershell
.\.venv\Scripts\python.exe -m scripts.check_config --validate
.\.venv\Scripts\python.exe -m scripts.hardware_audit
.\.venv\Scripts\python.exe -m scripts.verify_environment --development
```

### 3. Preview Multi-Step Workflow Planning (Phase 09 Part 9.2)
```powershell
.\.venv\Scripts\python.exe -m scripts.preview_workflow_plan "Open Chrome, search YouTube for Tom and Jerry, and play the first video"
.\.venv\Scripts\python.exe -m scripts.workflow_smoke_test
```

### 4. Run Automated Tests
```powershell
.\.venv\Scripts\python.exe -m pytest
```

---

## Security & Privacy Guarantees

- **Zero Paid Cloud APIs**: No external AI API keys or telemetry.
- **No Arbitrary Shell Execution**: All actions route through typed `ToolRegistry` contracts and `ToolExecutor`.
- **Untrusted Model & Web Outputs**: LLM proposals, webpage DOMs, PDFs, and OCR text never bypass schema validation or confirmation.
- **Bounded Execution**: Multi-step workflows are strictly sequential (`parallel_execution = false`), capped at `max_steps = 8`, `60s` execution timeout, `180s` job lifetime, and read-only-only bounded retries (`<= 1/step`, `<= 2/workflow`).
- **Large Binaries Excluded**: Local GGUF/ONNX/Whisper model weights and runtime binaries are stored under `models/` and `runtimes/` (gitignored) and verified via SHA-256 manifests.

---

## Repository Layout

```text
jarvis-lite/
├── main.py                              # Application entry point
├── JARVIS_Lite_Blueprint_English.pdf    # 12-phase / 60-part technical blueprint
├── config/                              # TOML configs, pronunciation lexicons, workflows
├── diagnostics/                         # Hardware & system diagnostics
├── jarvis_lite/
│   ├── agent/                           # Part 9.1–9.2 state machine, planner, WorkflowExecutor
│   ├── brain/                           # Rules-first router, llama.cpp client, structured planner
│   ├── commands/                        # Command registry & handlers
│   ├── config/                          # Schema, defaults, loader, validator
│   ├── core/                            # Lifecycle, resource budgets, health checks
│   ├── interface/                       # Interactive CLI shell
│   ├── session/                         # Session state
│   ├── tools/                           # Apps, windows, input, browser, files, text, docs, audio
│   ├── vision/                          # UIA, DOM, OCR, target selection, verification
│   └── voice/                           # Mic capture, VAD, Whisper/Vosk STT, Kokoro/SAPI TTS
├── models/                              # Manifests & licenses (weights gitignored)
├── requirements/                        # Modular dependency files
├── scripts/                             # CLI diagnostics, smoke tests, benchmarks & quality gates
├── tests/                               # Automated unit, security & integration test suites
└── docs/                                # Detailed phase & architecture documentation
```
