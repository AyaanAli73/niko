"""Isolated JARVIS-owned browser profile management and ownership protection."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import psutil

from jarvis_lite.tools.browser_control.errors import BrowserProfileError
from jarvis_lite.tools.browser_control.models import BrowserProfileMode, BrowserProfileSpec

MARKER_FILENAME = ".jarvis_browser_profile.json"
LOCK_FILENAME = ".jarvis_profile.lock"

_FORBIDDEN_PERSONAL_FRAGMENTS = (
    "google\\chrome\\user data",
    "google/chrome/user data",
    "microsoft\\edge\\user data",
    "microsoft/edge/user data",
    "mozilla\\firefox\\profiles",
    "appdata\\local\\google\\chrome",
    "appdata\\local\\microsoft\\edge",
)


def _is_personal_browser_path(path: Path) -> bool:
    norm = str(path.resolve(strict=False)).lower()
    return any(frag in norm for frag in _FORBIDDEN_PERSONAL_FRAGMENTS)


def _check_no_symlink_components(path: Path, stop_at: Path | None = None) -> None:
    cur = path
    while True:
        if cur.exists() and cur.is_symlink():
            raise BrowserProfileError(
                f"Browser profile path must not traverse a symlink or junction: '{cur}'.",
                error_code="BROWSER_PROFILE_INVALID",
            )
        if stop_at is not None and cur == stop_at:
            break
        if cur.parent == cur:
            break
        cur = cur.parent


def _is_pid_running(pid: int) -> bool:
    if pid <= 0:
        return False
    return psutil.pid_exists(pid)


class BrowserProfileManager:
    """Creates, validates, locks, and cleans up JARVIS-owned browser automation profiles."""

    def __init__(self, project_root: Path, profile_directory: str = "data/browser/profiles") -> None:
        self._project_root = project_root.resolve()
        raw_dir = Path(profile_directory)
        if raw_dir.is_absolute():
            raise BrowserProfileError(
                "Configured browser.profile_directory must be relative to the project root.",
                error_code="BROWSER_PROFILE_INVALID",
            )
        resolved_root = (self._project_root / raw_dir).resolve(strict=False)
        try:
            resolved_root.relative_to(self._project_root)
        except ValueError as exc:
            raise BrowserProfileError(
                "Configured browser.profile_directory escapes the project root.",
                error_code="BROWSER_PROFILE_INVALID",
            ) from exc
        if _is_personal_browser_path(resolved_root):
            raise BrowserProfileError(
                "Configured browser.profile_directory cannot point to a personal browser profile.",
                error_code="BROWSER_PROFILE_INVALID",
            )
        self._profiles_root = resolved_root

    @property
    def profiles_root(self) -> Path:
        return self._profiles_root

    def prepare_profile(
        self,
        *,
        mode: BrowserProfileMode | str,
        browser_id: str,
        session_id: str,
    ) -> BrowserProfileSpec:
        """Create and lock an isolated JARVIS-owned profile directory."""
        profile_mode = (
            mode if isinstance(mode, BrowserProfileMode) else BrowserProfileMode(str(mode).strip().lower())
        )
        safe_browser = "".join(c if c.isalnum() or c == "_" else "_" for c in browser_id.lower()) or "browser"

        if profile_mode == BrowserProfileMode.EPHEMERAL:
            base_tmp = self._profiles_root / "_ephemeral"
            base_tmp.mkdir(parents=True, exist_ok=True)
            _check_no_symlink_components(base_tmp, stop_at=self._project_root)
            profile_path = Path(
                tempfile.mkdtemp(prefix=f"jarvis_{safe_browser}_{session_id[:8]}_", dir=str(base_tmp))
            )
            marker_path = profile_path / MARKER_FILENAME
            marker_path.write_text(
                json.dumps(
                    {
                        "owner": "jarvis_lite",
                        "mode": "ephemeral",
                        "browser_id": safe_browser,
                        "session_id": session_id,
                        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            lock_path = self._acquire_lock(profile_path, session_id)
            return BrowserProfileSpec(
                mode=BrowserProfileMode.EPHEMERAL,
                browser_id=safe_browser,
                profile_dir=str(profile_path),
                ephemeral=True,
                owned_by_jarvis=True,
                created=True,
                lock_file=str(lock_path),
            )

        # Persistent JARVIS-owned profile
        self._profiles_root.mkdir(parents=True, exist_ok=True)
        _check_no_symlink_components(self._profiles_root, stop_at=self._project_root)
        profile_path = (self._profiles_root / f"jarvis_{safe_browser}").resolve(strict=False)
        try:
            profile_path.relative_to(self._profiles_root)
        except ValueError as exc:
            raise BrowserProfileError(
                "Resolved persistent profile escaped JARVIS profile storage.",
                error_code="BROWSER_PROFILE_INVALID",
            ) from exc

        if _is_personal_browser_path(profile_path):
            raise BrowserProfileError(
                "Refusing to access personal user browser profile.",
                error_code="BROWSER_PROFILE_INVALID",
            )

        created = not profile_path.exists()
        if created:
            profile_path.mkdir(parents=True, exist_ok=True)
        else:
            _check_no_symlink_components(profile_path, stop_at=self._project_root)
            marker_path = profile_path / MARKER_FILENAME
            if not marker_path.is_file():
                # Only allow non-empty directory if marker confirms JARVIS ownership
                if any(profile_path.iterdir()):
                    raise BrowserProfileError(
                        f"Existing profile directory '{profile_path}' lacks JARVIS ownership marker.",
                        error_code="BROWSER_PROFILE_INVALID",
                    )

        marker_path = profile_path / MARKER_FILENAME
        if not marker_path.exists():
            marker_path.write_text(
                json.dumps(
                    {
                        "owner": "jarvis_lite",
                        "mode": "persistent",
                        "browser_id": safe_browser,
                        "session_id": session_id,
                        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

        lock_path = self._acquire_lock(profile_path, session_id)
        return BrowserProfileSpec(
            mode=BrowserProfileMode.PERSISTENT,
            browser_id=safe_browser,
            profile_dir=str(profile_path),
            ephemeral=False,
            owned_by_jarvis=True,
            created=created,
            lock_file=str(lock_path),
        )

    def _acquire_lock(self, profile_path: Path, session_id: str) -> Path:
        lock_path = profile_path / LOCK_FILENAME
        if lock_path.is_file():
            try:
                existing = json.loads(lock_path.read_text(encoding="utf-8"))
                old_pid = int(existing.get("pid", 0))
                old_session = str(existing.get("session_id", ""))
                if old_session != session_id and _is_pid_running(old_pid):
                    # Wait: pytest or same process launching a second session might check PID == os.getpid()
                    raise BrowserProfileError(
                        f"Browser profile '{profile_path.name}' is currently locked by active session '{old_session}' (PID {old_pid}).",
                        error_code="BROWSER_PROFILE_LOCKED",
                    )
            except BrowserProfileError:
                raise
            except (ValueError, OSError):
                pass
        lock_path.write_text(
            json.dumps(
                {
                    "pid": os.getpid(),
                    "session_id": session_id,
                    "acquired_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
            ),
            encoding="utf-8",
        )
        return lock_path

    def release_profile(self, spec: BrowserProfileSpec) -> tuple[bool, list[str]]:
        """Release profile lock and delete ephemeral profile directory safely."""
        warnings: list[str] = []
        removed = False
        profile_path = Path(spec.profile_dir)

        if spec.lock_file:
            lp = Path(spec.lock_file)
            if lp.is_file():
                try:
                    lp.unlink()
                except OSError as exc:
                    warnings.append(f"Could not remove lock file '{lp.name}': {exc}")

        if spec.ephemeral and profile_path.exists():
            # Double-check marker & boundary before recursive cleanup
            try:
                resolved = profile_path.resolve(strict=False)
                resolved.relative_to(self._profiles_root)
                marker = resolved / MARKER_FILENAME
                if not marker.is_file():
                    warnings.append("Skipping ephemeral profile deletion: ownership marker missing.")
                    return False, warnings
                shutil.rmtree(resolved, ignore_errors=False)
                removed = True
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Failed to remove ephemeral profile directory cleanly: {exc}")

        return removed, warnings
