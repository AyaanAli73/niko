"""High-level LocalModelService orchestrating verified loading, inference, cancellation, and cleanup."""

from __future__ import annotations

import logging
import math
import threading
import time
from pathlib import Path
from typing import Any

from jarvis_lite.brain.local_model.cancellation import InferenceCancellationRegistry
from jarvis_lite.brain.local_model.compatibility import check_cpu_compatibility
from jarvis_lite.brain.local_model.diagnostics import format_status_flags, log_model_event
from jarvis_lite.brain.local_model.errors import (
    MODEL_ACTION_EXECUTION_DISABLED,
    MODEL_ALREADY_GENERATING,
    MODEL_ASSET_MISSING,
    MODEL_CANCELLED,
    MODEL_DISABLED,
    MODEL_GENERATION_TIMEOUT,
    MODEL_INFERENCE_FAILED,
    MODEL_LOAD_FAILED,
    MODEL_RESOURCE_INSUFFICIENT,
    MODEL_RUNTIME_INCOMPATIBLE,
    LocalModelError,
)
from jarvis_lite.brain.local_model.integrity import (
    ensure_verified_assets_or_raise,
    verify_all_assets,
)
from jarvis_lite.brain.local_model.launch_config import build_launch_configuration
from jarvis_lite.brain.local_model.lifecycle import LifecycleCoordinator
from jarvis_lite.brain.local_model.manifest import load_local_receipt, load_manifest
from jarvis_lite.brain.local_model.models import (
    CpuProfileSettings,
    GenerationMode,
    InferenceRequest,
    InferenceResult,
    ModelLifecycleState,
    ModelManifest,
)
from jarvis_lite.brain.local_model.prompt_builder import PromptBuilder
from jarvis_lite.brain.local_model.resource_policy import (
    HeavyWorkerCoordinator,
    evaluate_model_resource_admission,
    resolve_cpu_profile,
)
from jarvis_lite.brain.local_model.response_parser import parse_chat_completion_response
from jarvis_lite.brain.local_model.runtime_discovery import discover_runtime
from jarvis_lite.brain.local_model.server_manager import LocalServerManager
from jarvis_lite.brain.local_model.token_budget import TokenBudgetManager
from jarvis_lite.config.paths import resolve_project_root
from jarvis_lite.config.schema import JarvisConfig

_SHARED_HEAVY_COORDINATOR = HeavyWorkerCoordinator()


class LocalModelService:
    """Manages lazy Qwen2.5-0.5B-Instruct CPU inference via owned loopback llama-server."""

    def __init__(
        self,
        *,
        config: JarvisConfig,
        project_root: Path | None = None,
        server_manager: LocalServerManager | None = None,
        heavy_coordinator: HeavyWorkerCoordinator | None = None,
        effective_profile: str = "balanced",
        logger: logging.Logger | None = None,
    ) -> None:
        self._config = config
        self._root = (project_root or resolve_project_root()).resolve()
        self._server = server_manager or LocalServerManager()
        self._heavy = heavy_coordinator or _SHARED_HEAVY_COORDINATOR
        self._effective_profile = effective_profile
        self._logger = logger
        self._worker_owner_id = f"local_llm:{id(self)}"

        init_state = ModelLifecycleState.UNLOADED if config.ai.enabled else ModelLifecycleState.DISABLED
        self._lifecycle = LifecycleCoordinator(initial_state=init_state)
        self._cancellations = InferenceCancellationRegistry()
        self._prompts = PromptBuilder()
        self._budget = TokenBudgetManager()
        self._op_lock = threading.Lock()
        self._cold_start_ms: float | None = None
        self._operationally_verified: bool = False
        self._last_error_code: str | None = None
        self._last_error_message: str = ""
        self._manifest_cache: ModelManifest | None = None

    @property
    def state(self) -> ModelLifecycleState:
        return self._lifecycle.state

    @property
    def operationally_verified(self) -> bool:
        return self._operationally_verified

    def _get_manifest(self) -> ModelManifest:
        if self._manifest_cache is None:
            mpath = Path(self._config.ai.manifest_path)
            if not mpath.is_absolute():
                mpath = (self._root / mpath).resolve()
            self._manifest_cache = load_manifest(mpath)
        return self._manifest_cache

    def _effective_cpu_profile(self, manifest: ModelManifest | None = None) -> CpuProfileSettings:
        compat = check_cpu_compatibility(project_root=self._root)
        return resolve_cpu_profile(
            self._config,
            effective_profile=self._effective_profile,
            physical_cores=compat.physical_cores,
            estimated_base_ram_mb=manifest.estimated_ram_mb if manifest else 720,
        )

    def inspect_status(self, *, verify_assets: bool = False) -> dict[str, Any]:
        """Non-loading status & compatibility inspection suitable for doctor and CLI inspect."""
        manifest: ModelManifest | None = None
        manifest_err: str | None = None
        try:
            manifest = self._get_manifest()
        except LocalModelError as exc:
            manifest_err = exc.message

        compat = check_cpu_compatibility(project_root=self._root)
        cpu_prof = self._effective_cpu_profile(manifest)

        ver_dict: dict[str, Any] = {}
        assets_verified = False
        rt_info_dict: dict[str, Any] = {}
        if manifest is not None:
            receipt = load_local_receipt(self._root / self._config.ai.local_receipt_path)
            if verify_assets:
                ver = verify_all_assets(
                    project_root=self._root,
                    manifest=manifest,
                    receipt=receipt,
                )
                ver_dict = ver.to_dict()
                assets_verified = ver.all_verified
            else:
                m_path = self._root / manifest.relative_path
                rt_path = self._root / manifest.runtime_directory / manifest.executable_name
                ver_dict = {
                    "model_present": m_path.is_file(),
                    "runtime_present": rt_path.is_file(),
                    "all_verified": bool(receipt is not None and m_path.is_file() and rt_path.is_file()),
                }
                assets_verified = bool(ver_dict["all_verified"])

            rt_insp = discover_runtime(
                project_root=self._root,
                runtime_directory=self._config.ai.runtime.runtime_directory,
                executable_name=manifest.executable_name,
                probe_help=verify_assets and bool((self._root / manifest.runtime_directory / manifest.executable_name).is_file()),
            )
            rt_info_dict = rt_insp.to_dict()

        srv_ready = self._lifecycle.state in {ModelLifecycleState.READY, ModelLifecycleState.GENERATING}
        flags = format_status_flags(
            enabled=self._config.ai.enabled,
            assets_verified=assets_verified,
            runtime_compatible=compat.compatible,
            server_ready=srv_ready,
            operationally_verified=self._operationally_verified,
        )
        return {
            "state": self._lifecycle.state.value,
            "flags": flags,
            "ai_enabled": self._config.ai.enabled,
            "preview_only": self._config.ai.model_preview_only,
            "automatic_action_execution": False,
            "offline_only": self._config.ai.offline_only,
            "lazy_load": self._config.ai.lazy_load,
            "manifest_error": manifest_err,
            "manifest": manifest.to_dict() if manifest else None,
            "assets": ver_dict,
            "runtime": rt_info_dict,
            "compatibility": compat.to_dict(),
            "cpu_profile": cpu_prof.to_dict(),
            "owned_process": self._server.process_manager.owned_process.__dict__
            if self._server.process_manager.owned_process
            else None,
            "last_error_code": self._last_error_code,
            "last_error_message": self._last_error_message,
        }

    def load(
        self,
        *,
        allow_when_disabled: bool = False,
        cancellation_token: threading.Event | None = None,
    ) -> dict[str, Any]:
        """Verify manifest/assets/CPU/resources and start owned loopback llama-server lazily."""
        if not self._config.ai.enabled and not allow_when_disabled:
            raise LocalModelError(
                "Local AI inference is disabled in config ([ai].enabled = false).",
                MODEL_DISABLED,
            )

        if self._lifecycle.state == ModelLifecycleState.READY and self._server.client is not None:
            try:
                obs = self._server.verify_still_ready()
                self._lifecycle.touch_activity()
                return {"already_ready": True, "process": obs}
            except LocalModelError:
                self.unload()

        with self._op_lock:
            self._lifecycle.cancel_idle_timer()
            if cancellation_token is not None and cancellation_token.is_set():
                raise LocalModelError("Model load cancelled before startup.", MODEL_CANCELLED)

            manifest = self._get_manifest()
            compat = check_cpu_compatibility(project_root=self._root)
            if not compat.compatible:
                self._lifecycle.force_state(ModelLifecycleState.FAILED)
                raise LocalModelError("; ".join(compat.issues), MODEL_RUNTIME_INCOMPATIBLE)

            receipt = load_local_receipt(self._root / self._config.ai.local_receipt_path)
            model_override = None
            cfg_mpath = Path(self._config.ai.model_path)
            if cfg_mpath.is_absolute():
                model_override = cfg_mpath
            else:
                model_override = self._root / cfg_mpath

            rt_dir_override = Path(self._config.ai.runtime.runtime_directory)
            if not rt_dir_override.is_absolute():
                rt_dir_override = self._root / rt_dir_override

            try:
                ver = ensure_verified_assets_or_raise(
                    project_root=self._root,
                    manifest=manifest,
                    receipt=receipt,
                    model_path_override=model_override,
                    runtime_dir_override=rt_dir_override,
                )
            except LocalModelError as exc:
                self._lifecycle.force_state(
                    ModelLifecycleState.ASSETS_MISSING
                    if exc.error_code in {MODEL_ASSET_MISSING, "MODEL_RUNTIME_MISSING"}
                    else ModelLifecycleState.ASSETS_INVALID
                )
                self._last_error_code = exc.error_code
                self._last_error_message = exc.message
                raise

            cpu_prof = self._effective_cpu_profile(manifest)
            try:
                evaluate_model_resource_admission(self._config, cpu_prof)
            except LocalModelError as exc:
                self._lifecycle.force_state(ModelLifecycleState.RESOURCE_BLOCKED)
                self._last_error_code = exc.error_code
                self._last_error_message = exc.message
                raise

            if not self._heavy.try_acquire(self._worker_owner_id):
                self._lifecycle.force_state(ModelLifecycleState.RESOURCE_BLOCKED)
                raise LocalModelError(
                    f"Another heavy worker ({self._heavy.active_owner}) is currently active.",
                    MODEL_RESOURCE_INSUFFICIENT,
                )

            try:
                self._lifecycle.force_state(ModelLifecycleState.LOADING)
                rt_insp = discover_runtime(
                    project_root=self._root,
                    runtime_directory=rt_dir_override,
                    executable_name=Path(ver.executable_path or manifest.executable_name).name,
                    probe_help=True,
                )
                if not rt_insp.found or rt_insp.error_code:
                    raise LocalModelError(
                        "; ".join(rt_insp.issues) or "Local runtime compatibility check failed.",
                        rt_insp.error_code or MODEL_RUNTIME_INCOMPATIBLE,
                    )

                launch_cfg = build_launch_configuration(
                    runtime_info=rt_insp,
                    model_path=model_override,
                    model_id=self._config.ai.model_id,
                    cpu_profile=cpu_prof,
                    host=self._config.ai.runtime.host,
                    requested_port=self._config.ai.runtime.port,
                    allow_runtime_native_tools=self._config.ai.runtime.allow_runtime_native_tools,
                )
                startup_info = self._server.start_and_wait_ready(
                    launch_cfg,
                    startup_timeout_seconds=float(self._config.ai.runtime.startup_timeout_seconds),
                    connection_timeout_seconds=float(self._config.ai.runtime.connection_timeout_seconds),
                    cancellation_token=cancellation_token,
                )
                self._cold_start_ms = float(startup_info.get("startup_duration_ms", 0.0))
                self._lifecycle.transition(ModelLifecycleState.READY)
                self._last_error_code = None
                self._last_error_message = ""
                log_model_event(
                    self._logger,
                    event="model_loaded",
                    model_id=manifest.model_id,
                    runtime_version=manifest.runtime_version,
                    state=self._lifecycle.state.value,
                    duration_ms=self._cold_start_ms,
                )
                self._lifecycle.schedule_idle_unload(
                    float(cpu_prof.idle_unload_seconds),
                    self.unload,
                )
                return startup_info
            except Exception as exc:
                self._heavy.release(self._worker_owner_id)
                self._server.stop(timeout_seconds=float(self._config.ai.runtime.shutdown_timeout_seconds))
                if isinstance(exc, LocalModelError):
                    self._lifecycle.force_state(
                        ModelLifecycleState.UNLOADED
                        if exc.error_code == MODEL_CANCELLED
                        else ModelLifecycleState.FAILED
                    )
                    self._last_error_code = exc.error_code
                    self._last_error_message = exc.message
                    raise
                self._lifecycle.force_state(ModelLifecycleState.FAILED)
                self._last_error_code = MODEL_LOAD_FAILED
                self._last_error_message = str(exc)
                raise LocalModelError(f"Unexpected model startup failure: {exc}", MODEL_LOAD_FAILED) from exc

    def _validate_request(self, req: InferenceRequest, cpu_prof: CpuProfileSettings) -> tuple[int, float, float]:
        if not isinstance(req.input_text, str) or not req.input_text.strip():
            raise LocalModelError("Inference input_text must be a non-empty string.", "INVALID_ARGUMENT")
        if not isinstance(req.generation_mode, GenerationMode):
            raise LocalModelError("Unknown generation mode.", "INVALID_ARGUMENT")

        gen_cfg = self._config.ai.generation
        max_out = req.maximum_output_tokens if req.maximum_output_tokens is not None else cpu_prof.max_output_tokens
        if isinstance(max_out, bool) or not isinstance(max_out, int) or max_out <= 0 or max_out > cpu_prof.max_output_tokens:
            raise LocalModelError(
                f"maximum_output_tokens must be between 1 and {cpu_prof.max_output_tokens}.",
                "INVALID_ARGUMENT",
            )

        temp = req.temperature if req.temperature is not None else float(gen_cfg.temperature)
        if isinstance(temp, bool) or not isinstance(temp, (int, float)) or not math.isfinite(float(temp)) or not (0.0 <= float(temp) <= 1.5):
            raise LocalModelError("temperature must be a finite number between 0.0 and 1.5.", "INVALID_ARGUMENT")

        top_p = req.top_p if req.top_p is not None else float(gen_cfg.top_p)
        if isinstance(top_p, bool) or not isinstance(top_p, (int, float)) or not math.isfinite(float(top_p)) or not (0.0 < float(top_p) <= 1.0):
            raise LocalModelError("top_p must be a finite number between 0.0 and 1.0.", "INVALID_ARGUMENT")

        return max_out, float(temp), float(top_p)

    def generate(
        self,
        request: InferenceRequest,
        *,
        allow_when_disabled: bool = False,
    ) -> InferenceResult:
        """Execute bounded local preview inference (never triggers desktop actions)."""
        model_id = self._config.ai.model_id
        runtime_id = self._config.ai.backend

        if not self._config.ai.enabled and not allow_when_disabled:
            return InferenceResult(
                request_id=request.request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="DISABLED",
                error_code=MODEL_DISABLED,
                message="Sir, local AI model abhi disabled/unavailable hai. Basic desktop commands working hain.",
                tool_execution_performed=False,
            )

        if self._lifecycle.state == ModelLifecycleState.GENERATING:
            return InferenceResult(
                request_id=request.request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="FAILED",
                error_code=MODEL_ALREADY_GENERATING,
                message="Another local generation request is already running.",
                tool_execution_performed=False,
            )

        cancel_ev = self._cancellations.register(request.request_id, request.cancellation_token)
        try:
            if cancel_ev.is_set():
                return InferenceResult(
                    request_id=request.request_id,
                    model_id=model_id,
                    runtime_id=runtime_id,
                    status="CANCELLED",
                    error_code=MODEL_CANCELLED,
                    message="Inference request cancelled before execution.",
                    tool_execution_performed=False,
                )

            manifest = self._get_manifest()
            cpu_prof = self._effective_cpu_profile(manifest)
            max_out, temp, top_p = self._validate_request(request, cpu_prof)

            if not self._config.ai.model_preview_only or self._config.ai.automatic_action_execution:
                raise LocalModelError(
                    "Autonomous AI desktop execution is disabled in Part 5.2.",
                    MODEL_ACTION_EXECUTION_DISABLED,
                )

            # Lazy load if not yet ready
            if self._lifecycle.state != ModelLifecycleState.READY or self._server.client is None:
                self.load(allow_when_disabled=allow_when_disabled, cancellation_token=cancel_ev)

            client = self._server.client
            if client is None or self._lifecycle.state != ModelLifecycleState.READY:
                raise LocalModelError("Local model failed to reach READY state.", MODEL_LOAD_FAILED)

            messages = self._prompts.build_messages(
                user_text=request.input_text,
                generation_mode=request.generation_mode,
                locale_hint=request.locale_hint,
            )
            self._budget.check_budget(
                messages=messages,
                reserved_output_tokens=max_out,
                effective_context_tokens=cpu_prof.context_tokens,
                client=client,
            )

            self._lifecycle.cancel_idle_timer()
            self._lifecycle.transition(ModelLifecycleState.GENERATING)

            gen_timeout = float(self._config.ai.runtime.generation_timeout_seconds)
            if request.deadline is not None:
                rem = request.deadline - time.monotonic()
                if rem <= 0:
                    raise LocalModelError("Inference deadline expired.", MODEL_GENERATION_TIMEOUT)
                gen_timeout = min(gen_timeout, rem)

            t0 = time.perf_counter()
            raw_resp = client.chat_completion(
                model=model_id,
                messages=messages,
                max_tokens=max_out,
                temperature=temp,
                top_p=top_p,
                seed=request.seed if request.seed is not None else self._config.ai.generation.seed,
                timeout_seconds=gen_timeout,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            if cancel_ev.is_set():
                # Discard late response rather than returning cancelled output as actionable
                raise LocalModelError("Inference cancelled before completion was accepted.", MODEL_CANCELLED)

            parsed = parse_chat_completion_response(raw_resp, inference_duration_ms=elapsed_ms)
            res_obs = self._server.process_manager.verify_ownership_and_port(require_socket_bound=False)
            self._lifecycle.transition(ModelLifecycleState.READY)
            self._operationally_verified = True
            self._lifecycle.schedule_idle_unload(float(cpu_prof.idle_unload_seconds), self.unload)

            log_model_event(
                self._logger,
                event="inference_completed",
                request_id=request.request_id,
                model_id=model_id,
                runtime_version=manifest.runtime_version,
                state=self._lifecycle.state.value,
                duration_ms=elapsed_ms,
                prompt_tokens=parsed.prompt_tokens,
                completion_tokens=parsed.completion_tokens,
            )

            warnings: tuple[str, ...] = ("Output reached max_output_tokens limit and was truncated.",) if parsed.truncated else ()
            return InferenceResult(
                request_id=request.request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="OK",
                generated_text=parsed.generated_text,
                finish_reason=parsed.finish_reason,
                prompt_tokens=parsed.prompt_tokens,
                completion_tokens=parsed.completion_tokens,
                cold_start_duration_ms=self._cold_start_ms,
                inference_duration_ms=elapsed_ms,
                tokens_per_second=parsed.tokens_per_second,
                resource_observations=res_obs,
                truncated=parsed.truncated,
                warnings=warnings,
                message="Local preview generation succeeded (untrusted preview only; no desktop actions executed).",
                tool_execution_performed=False,
                untrusted_preview=True,
            )
        except LocalModelError as exc:
            if exc.error_code == MODEL_CANCELLED:
                self._lifecycle.force_state(ModelLifecycleState.CANCELLING)
                self.unload()
                status_str = "CANCELLED"
            elif exc.error_code == MODEL_RESOURCE_INSUFFICIENT:
                status_str = "RESOURCE_BLOCKED"
            elif exc.error_code in {"INVALID_ARGUMENT", "CONTEXT_LIMIT_EXCEEDED"}:
                if self._lifecycle.state == ModelLifecycleState.GENERATING:
                    self._lifecycle.force_state(ModelLifecycleState.READY)
                status_str = "INVALID_ARGUMENT"
            else:
                if self._lifecycle.state == ModelLifecycleState.GENERATING:
                    self._lifecycle.force_state(ModelLifecycleState.FAILED)
                status_str = "FAILED"
                if exc.error_code in {MODEL_INFERENCE_FAILED, MODEL_GENERATION_TIMEOUT}:
                    self.unload()

            self._last_error_code = exc.error_code
            self._last_error_message = exc.message
            log_model_event(
                self._logger,
                event="inference_failed",
                request_id=request.request_id,
                model_id=model_id,
                state=self._lifecycle.state.value,
                error_code=exc.error_code,
            )
            return InferenceResult(
                request_id=request.request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status=status_str,
                error_code=exc.error_code,
                message=exc.message,
                tool_execution_performed=False,
            )
        finally:
            self._cancellations.unregister(request.request_id)

    def generate_structured(
        self,
        *,
        request_id: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None = None,
        grammar: str | None = None,
        max_output_tokens: int = 128,
        temperature: float = 0.0,
        top_p: float = 1.0,
        seed: int | None = 42,
        deadline: float | None = None,
        cancellation_token: threading.Event | None = None,
        allow_when_disabled: bool = False,
    ) -> InferenceResult:
        """Execute bounded schema-constrained generation with trusted system messages (no side effects)."""
        model_id = self._config.ai.model_id
        runtime_id = self._config.ai.backend

        if not self._config.ai.enabled and not allow_when_disabled:
            return InferenceResult(
                request_id=request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="DISABLED",
                error_code=MODEL_DISABLED,
                message="Local AI inference is disabled in configuration.",
                tool_execution_performed=False,
            )

        if self._lifecycle.state == ModelLifecycleState.GENERATING:
            return InferenceResult(
                request_id=request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="FAILED",
                error_code=MODEL_ALREADY_GENERATING,
                message="Another local generation request is already running.",
                tool_execution_performed=False,
            )

        cancel_ev = self._cancellations.register(request_id, cancellation_token)
        try:
            if cancel_ev.is_set():
                return InferenceResult(
                    request_id=request_id,
                    model_id=model_id,
                    runtime_id=runtime_id,
                    status="CANCELLED",
                    error_code=MODEL_CANCELLED,
                    message="Structured generation cancelled before start.",
                    tool_execution_performed=False,
                )

            manifest = self._get_manifest()
            cpu_prof = self._effective_cpu_profile(manifest)
            capped_out = max(1, min(int(max_output_tokens), cpu_prof.max_output_tokens))

            if self._lifecycle.state != ModelLifecycleState.READY or self._server.client is None:
                self.load(allow_when_disabled=allow_when_disabled, cancellation_token=cancel_ev)

            client = self._server.client
            if client is None or self._lifecycle.state != ModelLifecycleState.READY:
                raise LocalModelError("Local model failed to reach READY state.", MODEL_LOAD_FAILED)

            self._budget.check_budget(
                messages=messages,
                reserved_output_tokens=capped_out,
                effective_context_tokens=cpu_prof.context_tokens,
                client=client,
            )

            self._lifecycle.cancel_idle_timer()
            self._lifecycle.transition(ModelLifecycleState.GENERATING)

            gen_timeout = float(self._config.ai.runtime.generation_timeout_seconds)
            if deadline is not None:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise LocalModelError("Structured inference deadline expired.", MODEL_GENERATION_TIMEOUT)
                gen_timeout = min(gen_timeout, rem)

            t0 = time.perf_counter()
            raw_resp = client.chat_completion(
                model=model_id,
                messages=messages,
                max_tokens=capped_out,
                temperature=float(temperature),
                top_p=float(top_p),
                seed=seed,
                response_format=response_format,
                grammar=grammar,
                timeout_seconds=gen_timeout,
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            if cancel_ev.is_set():
                raise LocalModelError("Structured inference cancelled prior to acceptance.", MODEL_CANCELLED)

            parsed = parse_chat_completion_response(raw_resp, inference_duration_ms=elapsed_ms)
            res_obs = self._server.process_manager.verify_ownership_and_port(require_socket_bound=False)
            self._lifecycle.transition(ModelLifecycleState.READY)
            self._operationally_verified = True
            self._lifecycle.schedule_idle_unload(float(cpu_prof.idle_unload_seconds), self.unload)

            log_model_event(
                self._logger,
                event="structured_inference_completed",
                request_id=request_id,
                model_id=model_id,
                runtime_version=manifest.runtime_version,
                state=self._lifecycle.state.value,
                duration_ms=elapsed_ms,
                prompt_tokens=parsed.prompt_tokens,
                completion_tokens=parsed.completion_tokens,
            )

            warnings: tuple[str, ...] = ("STRUCTURED_OUTPUT_TRUNCATED",) if parsed.truncated else ()
            return InferenceResult(
                request_id=request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status="OK",
                generated_text=parsed.generated_text,
                finish_reason=parsed.finish_reason,
                prompt_tokens=parsed.prompt_tokens,
                completion_tokens=parsed.completion_tokens,
                cold_start_duration_ms=self._cold_start_ms,
                inference_duration_ms=elapsed_ms,
                tokens_per_second=parsed.tokens_per_second,
                resource_observations=res_obs,
                truncated=parsed.truncated,
                warnings=warnings,
                message="Structured local generation completed cleanly (untrusted until validated).",
                tool_execution_performed=False,
                untrusted_preview=True,
            )
        except LocalModelError as exc:
            if exc.error_code == MODEL_CANCELLED:
                self._lifecycle.force_state(ModelLifecycleState.CANCELLING)
                self.unload()
                status_str = "CANCELLED"
            elif exc.error_code == MODEL_RESOURCE_INSUFFICIENT:
                status_str = "RESOURCE_BLOCKED"
            elif exc.error_code in {"INVALID_ARGUMENT", "CONTEXT_LIMIT_EXCEEDED"}:
                if self._lifecycle.state == ModelLifecycleState.GENERATING:
                    self._lifecycle.force_state(ModelLifecycleState.READY)
                status_str = "INVALID_ARGUMENT"
            else:
                if self._lifecycle.state == ModelLifecycleState.GENERATING:
                    self._lifecycle.force_state(ModelLifecycleState.FAILED)
                status_str = "FAILED"
                if exc.error_code in {MODEL_INFERENCE_FAILED, MODEL_GENERATION_TIMEOUT}:
                    self.unload()
            self._last_error_code = exc.error_code
            self._last_error_message = exc.message
            log_model_event(
                self._logger,
                event="structured_inference_failed",
                request_id=request_id,
                model_id=model_id,
                state=self._lifecycle.state.value,
                error_code=exc.error_code,
            )
            return InferenceResult(
                request_id=request_id,
                model_id=model_id,
                runtime_id=runtime_id,
                status=status_str,
                error_code=exc.error_code,
                message=exc.message,
                tool_execution_performed=False,
            )
        finally:
            self._cancellations.unregister(request_id)

    def cancel(self, request_id: str | None = None) -> bool:
        """Cancel active inference request and stop owned worker cleanly if running."""
        signaled = self._cancellations.cancel(request_id) if request_id else (self._cancellations.cancel_all() > 0)
        if self._lifecycle.state in {ModelLifecycleState.LOADING, ModelLifecycleState.GENERATING}:
            self._lifecycle.force_state(ModelLifecycleState.CANCELLING)
            self.unload()
            signaled = True
        return signaled

    def unload(self) -> tuple[bool, str | None]:
        """Stop owned local server process cleanly and release heavy worker reservation."""
        self._lifecycle.cancel_idle_timer()
        if self._lifecycle.state not in {ModelLifecycleState.DISABLED, ModelLifecycleState.STOPPED}:
            try:
                self._lifecycle.transition(ModelLifecycleState.UNLOADING)
            except RuntimeError:
                self._lifecycle.force_state(ModelLifecycleState.UNLOADING)

        ok, err_code = self._server.stop(timeout_seconds=float(self._config.ai.runtime.shutdown_timeout_seconds))
        self._heavy.release(self._worker_owner_id)
        target_state = (
            ModelLifecycleState.DISABLED
            if not self._config.ai.enabled
            else (ModelLifecycleState.UNLOADED if ok else ModelLifecycleState.FAILED)
        )
        self._lifecycle.force_state(target_state)
        log_model_event(
            self._logger,
            event="model_unloaded",
            model_id=self._config.ai.model_id,
            state=target_state.value,
            error_code=err_code,
        )
        return ok, err_code

    def shutdown(self) -> tuple[bool, str | None]:
        self._cancellations.cancel_all()
        ok, err_code = self.unload()
        self._lifecycle.force_state(ModelLifecycleState.STOPPED)
        return ok, err_code
