# Agent Architecture (Phase 09, Part 9.1)

## Overview
`AgentController` (`jarvis_lite/agent/controller.py`) is the single authoritative coordinator of JARVIS Lite's execution lifecycle, bridging `JarvisApplication` (`core/application.py`), `BrainRouter` (`brain/router.py`), `ToolExecutor` (`tools/executor.py`), Phase 06 voice capture/STT, Phase 07 TTS, and Phase 08 screen verification.

## Core Principles
- One authoritative `AgentController`, one active `AgentJob` (`max_active_jobs = 1`, `max_pending_jobs = 0`).
- `ToolExecutor` remains the authoritative desktop-action boundary (`AgentExecutionFacade` in `jarvis_lite/agent/executor.py`).
- Subsystem workers communicate via typed `AgentEvent` records and never mutate controller state directly.
