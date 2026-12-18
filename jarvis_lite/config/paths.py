"""Safe, CWD-independent path resolution for JARVIS Lite."""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path

from jarvis_lite.config.errors import ConfigurationPathError
from jarvis_lite.config.schema import JarvisConfig

_FORBIDDEN_SYSTEM_PREFIXES = (
    r"c:\windows",
    r"c:\program files",
    r"c:\program files (x86)",
)


def resolve_project_root() -> Path:
    """Resolve the repository root independently of the current working directory."""
    return Path(__file__).resolve().parents[2]


def _is_forbidden_system_path(path: Path) -> bool:
    norm = str(path.resolve()).lower()
    win_dir = os.environ.get("SystemRoot", r"C:\Windows").lower()
    if norm == win_dir or norm.startswith(win_dir + "\\"):
        return True
    return any(norm == p or norm.startswith(p + "\\") for p in _FORBIDDEN_SYSTEM_PREFIXES)


def resolve_app_path(
    base_dir: Path,
    raw_path: str,
    *,
    allow_absolute: bool = False,
    writable: bool = True,
) -> Path:
    """Resolve a configured path safely against base_dir."""
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ConfigurationPathError("Configured path must be a non-empty string.")

    candidate = Path(raw_path)
    if candidate.is_absolute():
        if not allow_absolute:
            raise ConfigurationPathError(
                f"Absolute path '{raw_path}' is not permitted for this setting."
            )
        resolved = candidate.resolve()
    else:
        base_resolved = base_dir.resolve()
        resolved = (base_resolved / candidate).resolve()
        try:
            resolved.relative_to(base_resolved)
        except ValueError as exc:
            raise ConfigurationPathError(
                f"Path '{raw_path}' escapes project directory '{base_resolved}'."
            ) from exc

    if writable and _is_forbidden_system_path(resolved):
        raise ConfigurationPathError(
            f"Writable path '{resolved}' cannot target a protected system directory."
        )

    return resolved


@dataclass(frozen=True)
class ResolvedPaths:
    """Resolved filesystem paths for JARVIS Lite."""

    project_root: Path
    config_dir: Path
    config_file: Path
    local_config_file: Path
    example_config_file: Path
    models_dir: Path
    data_dir: Path
    cache_dir: Path
    logs_dir: Path
    temporary_dir: Path
    diagnostics_dir: Path
    memory_db_path: Path

    def to_dict(self) -> dict[str, str]:
        return {k: str(v) for k, v in asdict(self).items()}


def resolve_all_paths(config: JarvisConfig, project_root: Path | None = None) -> ResolvedPaths:
    """Resolve all application paths from a validated JarvisConfig."""
    root = (project_root or resolve_project_root()).resolve()
    config_dir = root / "config"
    return ResolvedPaths(
        project_root=root,
        config_dir=config_dir,
        config_file=config_dir / "config.toml",
        local_config_file=config_dir / "config.local.toml",
        example_config_file=config_dir / "config.example.toml",
        models_dir=resolve_app_path(root, config.paths.models, allow_absolute=True, writable=False),
        data_dir=resolve_app_path(root, config.paths.data, allow_absolute=False, writable=True),
        cache_dir=resolve_app_path(root, config.paths.cache, allow_absolute=False, writable=True),
        logs_dir=resolve_app_path(root, config.logging.directory, allow_absolute=False, writable=True),
        temporary_dir=resolve_app_path(root, config.paths.temporary, allow_absolute=False, writable=True),
        diagnostics_dir=resolve_app_path(
            root, config.diagnostics.report_directory, allow_absolute=False, writable=True
        ),
        memory_db_path=resolve_app_path(
            root, config.memory.database_path, allow_absolute=False, writable=True
        ),
    )


def redact_path(path: Path | str, project_root: Path | None = None) -> str:
    """Return a privacy-safe relative path if inside project_root, or basename."""
    p = Path(path)
    if project_root is not None:
        try:
            return str(p.resolve().relative_to(project_root.resolve()))
        except ValueError:
            pass
    return p.name
