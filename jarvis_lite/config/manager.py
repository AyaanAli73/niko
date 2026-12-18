"""Central configuration manager for JARVIS Lite."""

from __future__ import annotations

import shutil
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from jarvis_lite.config.defaults import get_default_config_dict
from jarvis_lite.config.errors import ConfigurationNotFoundError
from jarvis_lite.config.loader import build_config_from_dict, deep_merge, load_toml_file
from jarvis_lite.config.paths import ResolvedPaths, resolve_all_paths, resolve_project_root
from jarvis_lite.config.profiles import PROFILE_DEFAULTS, resolve_hardware_profile
from jarvis_lite.config.schema import EffectiveConfigSnapshot, JarvisConfig
from jarvis_lite.config.validator import validate_config_dict


class ConfigurationManager:
    """Manages loading, merging, profile resolution, validation, and safe reload."""

    def __init__(
        self,
        project_root: Path | None = None,
        *,
        profile_resolver: Any = None,
    ) -> None:
        self._project_root = (project_root or resolve_project_root()).resolve()
        self._profile_resolver = profile_resolver or resolve_hardware_profile
        self._snapshot: EffectiveConfigSnapshot | None = None
        self._last_overrides: dict[str, Any] = {}
        self._last_require_main: bool = False

    def load(
        self,
        *,
        runtime_overrides: dict[str, Any] | None = None,
        require_main_config: bool = False,
    ) -> EffectiveConfigSnapshot:
        """Load, merge, resolve profile, validate, and store an effective snapshot."""
        overrides = deepcopy(runtime_overrides) if runtime_overrides else {}
        config_dir = self._project_root / "config"
        main_path = config_dir / "config.toml"
        local_path = config_dir / "config.local.toml"

        sources: list[str] = ["builtin_defaults"]
        base_defaults = get_default_config_dict()

        main_data = load_toml_file(main_path, required=require_main_config)
        if main_data:
            sources.append("config/config.toml")

        local_data = load_toml_file(local_path, required=False)
        if local_data:
            sources.append("config/config.local.toml")

        # Determine requested profile across layers (highest precedence wins)
        requested_profile = base_defaults["performance"]["profile"]
        if isinstance(main_data.get("performance"), dict) and "profile" in main_data["performance"]:
            requested_profile = main_data["performance"]["profile"]
        if isinstance(local_data.get("performance"), dict) and "profile" in local_data["performance"]:
            requested_profile = local_data["performance"]["profile"]
        if isinstance(overrides.get("performance"), dict) and "profile" in overrides["performance"]:
            requested_profile = overrides["performance"]["profile"]

        hw_profile, effective_profile, prof_warnings, constraints = self._profile_resolver(
            requested_profile, self._project_root
        )

        merged = base_defaults
        if effective_profile in PROFILE_DEFAULTS:
            merged = deep_merge(merged, PROFILE_DEFAULTS[effective_profile])
            sources.insert(1, f"profile:{effective_profile}")

        if main_data:
            merged = deep_merge(merged, main_data)
        if local_data:
            merged = deep_merge(merged, local_data)
        if overrides:
            merged = deep_merge(merged, overrides)
            sources.append("runtime_overrides")

        issues = validate_config_dict(merged, raise_on_error=True)
        warnings = list(prof_warnings) + [i.message for i in issues if i.severity == "warning"]

        cfg = build_config_from_dict(merged)
        # Validate path safety
        resolve_all_paths(cfg, self._project_root)

        snapshot = EffectiveConfigSnapshot(
            config=cfg,
            requested_profile=str(requested_profile),
            recommended_hardware_profile=hw_profile,
            effective_profile=effective_profile,
            sources=sources,
            explicit_overrides=overrides,
            warnings=list(dict.fromkeys(warnings)),
            constraints_applied=constraints,
        )
        self._snapshot = snapshot
        self._last_overrides = overrides
        self._last_require_main = require_main_config
        return snapshot

    def reload(self) -> EffectiveConfigSnapshot:
        """Reload configuration; if reload fails, preserve the previous valid snapshot."""
        return self.load(
            runtime_overrides=self._last_overrides,
            require_main_config=self._last_require_main,
        )

    def get_snapshot(self) -> EffectiveConfigSnapshot:
        if self._snapshot is None:
            return self.load()
        return self._snapshot

    def get_config(self) -> JarvisConfig:
        return self.get_snapshot().config

    def get_effective_profile(self) -> str:
        return self.get_snapshot().effective_profile

    def get_paths(self) -> ResolvedPaths:
        return resolve_all_paths(self.get_config(), self._project_root)

    def get_warnings(self) -> list[str]:
        return list(self.get_snapshot().warnings)

    def get_sources(self) -> list[str]:
        return list(self.get_snapshot().sources)

    def export_effective_config(self) -> dict[str, Any]:
        return self.get_snapshot().to_dict()

    def init_config(self, *, force: bool = False) -> tuple[Path, bool, Path | None]:
        """Initialize config/config.toml from config/config.example.toml.

        Returns (target_path, created_or_replaced, backup_path).
        """
        config_dir = self._project_root / "config"
        example_path = config_dir / "config.example.toml"
        target_path = config_dir / "config.toml"

        if not example_path.is_file():
            raise ConfigurationNotFoundError(
                f"Template configuration not found: {example_path}"
            )

        backup_path: Path | None = None
        if target_path.exists():
            if not force:
                return target_path, False, None
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = config_dir / f"config.toml.bak_{ts}"
            counter = 1
            while backup_path.exists():
                backup_path = config_dir / f"config.toml.bak_{ts}_{counter}"
                counter += 1
            shutil.copy2(target_path, backup_path)

        config_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(example_path, target_path)
        return target_path, True, backup_path
