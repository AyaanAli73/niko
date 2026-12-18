"""Trusted local AI model lifecycle and status command handlers (Phase 05 Part 5.2)."""

from __future__ import annotations

from typing import Any

from jarvis_lite.brain.local_model.errors import LocalModelError
from jarvis_lite.brain.local_model.models import GenerationMode, InferenceRequest
from jarvis_lite.commands.models import (
    CommandContext,
    CommandResult,
    CommandResultStatus,
    ParsedCommand,
)


def _get_provider(context: CommandContext) -> Any:
    router = context.services.get("brain_router")
    if router is not None:
        return router.planner_provider
    return None


def _get_service(context: CommandContext) -> Any:
    provider = _get_provider(context)
    return getattr(provider, "service", None)


def handle_model_status(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Inspect local model configuration, integrity, runtime compatibility, and lifecycle status without loading."""
    svc = _get_service(context)
    if svc is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.status",
            status=CommandResultStatus.WARNING,
            message="Local AI model service is not active on this command router.",
            error_code="MODEL_SERVICE_UNAVAILABLE",
        )
    verify = "--verify" in parsed.flags or "--full" in parsed.flags
    status_data = svc.inspect_status(verify_assets=verify)
    flags = status_data.get("flags", {})
    model_id = (status_data.get("manifest") or {}).get("model_id") or context.config_manager.get_config().ai.model_id
    msg = (
        f"Local AI ({model_id}): "
        f"state={status_data.get('state')}, "
        f"configured={flags.get('CONFIGURED')}, "
        f"available={flags.get('AVAILABLE')}, "
        f"ready={flags.get('READY')}, "
        f"operationally_verified={flags.get('OPERATIONALLY_VERIFIED')}."
    )
    return CommandResult(
        request_id=context.request.request_id,
        command_id="model.status",
        status=CommandResultStatus.SUCCESS,
        message=msg,
        data=status_data,
    )


def handle_model_load(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Load local Qwen2.5-0.5B-Instruct GGUF model inside managed llama-server on demand."""
    svc = _get_service(context)
    if svc is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.load",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="Local AI model service is unavailable.",
            error_code="MODEL_SERVICE_UNAVAILABLE",
        )
    try:
        res = svc.load(allow_when_disabled=False, cancellation_token=context.cancellation_token)
        proc_info = res.get("process") or {}
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.load",
            status=CommandResultStatus.SUCCESS,
            message=(
                f"Local model ready on {proc_info.get('host', res.get('host', '127.0.0.1'))}:"
                f"{proc_info.get('port', res.get('port', 'auto'))} "
                f"(startup={res.get('startup_duration_ms', 0)} ms)."
            ),
            data=res,
        )
    except LocalModelError as exc:
        err = exc.error_code or "MODEL_LOAD_FAILED"
        status = CommandResultStatus.NOT_AVAILABLE if err == "MODEL_DISABLED" else CommandResultStatus.FAILED
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.load",
            status=status,
            message=exc.message,
            error_code=err,
        )


def handle_model_unload(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Unload any running local model server process owned by JARVIS."""
    svc = _get_service(context)
    if svc is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.unload",
            status=CommandResultStatus.SUCCESS,
            message="No local AI model service active; nothing to unload.",
        )
    ok, err = svc.unload()
    return CommandResult(
        request_id=context.request.request_id,
        command_id="model.unload",
        status=CommandResultStatus.SUCCESS if ok else CommandResultStatus.WARNING,
        message=(
            "Local AI model runtime unloaded cleanly."
            if ok
            else f"Local AI unload reported warning: {err}"
        ),
        error_code=err,
        data={"unloaded": ok, "error_code": err},
    )


def handle_model_test(context: CommandContext, parsed: ParsedCommand) -> CommandResult:
    """Run a bounded preview-only local model generation test without executing any tool."""
    svc = _get_service(context)
    if svc is None:
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.test",
            status=CommandResultStatus.NOT_AVAILABLE,
            message="Local AI model service is unavailable.",
            error_code="MODEL_SERVICE_UNAVAILABLE",
        )
    prompt = " ".join(parsed.positional_args).strip() or "Say hello in one short sentence as JARVIS Lite."
    req = InferenceRequest(
        request_id=context.request.request_id,
        input_text=prompt,
        generation_mode=GenerationMode.CHAT_PREVIEW,
        maximum_output_tokens=64,
        cancellation_token=context.cancellation_token,
    )
    inf = svc.generate(req, allow_when_disabled=False)
    if inf.status == "OK":
        return CommandResult(
            request_id=context.request.request_id,
            command_id="model.test",
            status=CommandResultStatus.SUCCESS,
            message=inf.generated_text or "(empty response)",
            data=inf.to_dict(),
        )
    st_map = {
        "DISABLED": CommandResultStatus.NOT_AVAILABLE,
        "CANCELLED": CommandResultStatus.CANCELLED,
    }
    return CommandResult(
        request_id=context.request.request_id,
        command_id="model.test",
        status=st_map.get(inf.status, CommandResultStatus.FAILED),
        message=inf.message or f"Local model test failed ({inf.error_code}).",
        error_code=inf.error_code,
        data=inf.to_dict(),
    )
