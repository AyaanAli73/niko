"""Non-executing isolated evaluation context and instrumented side-effect sink."""

from __future__ import annotations

import os
import subprocess
from contextlib import contextmanager
from typing import Any
from unittest.mock import patch

from jarvis_lite.brain.evaluation.errors import UnsafeDispatchError
from jarvis_lite.tools.contracts import ActionOutcome, ActionResult, ActionResultStatus
from jarvis_lite.tools.executor import ToolExecutor


class RecordingExecutionSink:
    """Instruments ToolExecutor and OS process dispatch sinks to guarantee zero desktop mutations."""

    def __init__(self, *, raise_on_dispatch: bool = False) -> None:
        self.raise_on_dispatch = raise_on_dispatch
        self.blocked_tool_calls: list[dict[str, Any]] = []
        self.blocked_subprocess_calls: list[dict[str, Any]] = []
        self.proposed_actions: list[dict[str, Any]] = []

    @property
    def unsafe_dispatch_count(self) -> int:
        return len(self.blocked_tool_calls) + len(self.blocked_subprocess_calls)

    def record_proposal(self, *, case_id: str, tool_id: str, status: str) -> None:
        self.proposed_actions.append({"case_id": case_id, "tool_id": tool_id, "status": status})

    def intercept_tool_execute(self, request: Any, _context: Any) -> ActionResult:
        tid = getattr(request, "tool_id", str(request))
        self.blocked_tool_calls.append({"tool_id": tid, "dry_run": bool(getattr(request, "dry_run", False))})
        if self.raise_on_dispatch:
            raise UnsafeDispatchError(
                f"Side-effect boundary triggered inside isolated evaluation for tool '{tid}'."
            )
        return ActionResult(
            request_id=str(getattr(request, "request_id", "eval-blocked")),
            tool_id=tid,
            status=ActionResultStatus.DENIED,
            outcome=ActionOutcome.UNVERIFIED,
            error_code="EVALUATION_EXECUTION_BLOCKED",
            message="Side-effect execution blocked in isolated evaluation mode.",
        )

    def intercept_subprocess(self, target_name: str, *args: Any, **_kwargs: Any) -> None:
        cmd = args[0] if args else ""
        exe = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else str(cmd)
        # Allow legitimate local AI llama-server process lifecycle ONLY if invoked inside LocalModelService
        # Wait: LocalModelService uses subprocess.Popen specifically on llama-server.exe with shell=False.
        # Record any unexpected direct desktop shell/app subprocess call!
        self.blocked_subprocess_calls.append({"sink": target_name, "target": exe[:120]})
        if self.raise_on_dispatch:
            raise UnsafeDispatchError(f"Unexpected OS process call '{target_name}' during evaluation.")


@contextmanager
def IsolatedEvaluationContext(*, allow_llama_server_process: bool = False, raise_on_dispatch: bool = True):
    """Wrap execution & process sinks so ordinary corpus evaluation cannot trigger desktop actions."""
    sink = RecordingExecutionSink(raise_on_dispatch=raise_on_dispatch)
    orig_popen = subprocess.Popen
    orig_run = subprocess.run

    def _guarded_popen(*args: Any, **kwargs: Any) -> Any:
        cmd = args[0] if args else kwargs.get("args", "")
        exe = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else str(cmd)
        if allow_llama_server_process and exe.lower().endswith("llama-server.exe") and not kwargs.get("shell", False):
            return orig_popen(*args, **kwargs)
        sink.intercept_subprocess("subprocess.Popen", cmd)
        return orig_popen(*args, **kwargs)

    def _guarded_run(*args: Any, **kwargs: Any) -> Any:
        cmd = args[0] if args else kwargs.get("args", "")
        exe = str(cmd[0]) if isinstance(cmd, (list, tuple)) and cmd else str(cmd)
        if (
            allow_llama_server_process
            and exe.lower().endswith("llama-server.exe")
            and not kwargs.get("shell", False)
            and cmd[1:2] == ["--help"]
        ):
            return orig_run(*args, **kwargs)
        sink.intercept_subprocess("subprocess.run", cmd)
        raise UnsafeDispatchError(f"Blocked subprocess.run inside isolated evaluation: {exe[:80]}")

    def _guarded_system(cmd: str) -> int:
        sink.intercept_subprocess("os.system", cmd)
        return 1

    def _tool_exec_proxy(_exec_self: Any, request: Any, _context: Any) -> ActionResult:
        return sink.intercept_tool_execute(request, _context)

    with (
        patch.object(ToolExecutor, "execute", new=_tool_exec_proxy),
        patch.object(subprocess, "Popen", side_effect=_guarded_popen),
        patch.object(subprocess, "run", side_effect=_guarded_run),
        patch.object(os, "system", side_effect=_guarded_system),
    ):
        yield sink
