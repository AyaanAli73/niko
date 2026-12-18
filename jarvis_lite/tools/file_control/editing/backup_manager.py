"""Original-byte backup creation, SHA-256 read-back verification, and bounded storage policy."""

from __future__ import annotations

import os
import shutil
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

from jarvis_lite.config.paths import resolve_app_path, resolve_project_root
from jarvis_lite.config.schema import FilesTextBackupsConfig
from jarvis_lite.tools.file_control.editing.content_version import compute_sha256
from jarvis_lite.tools.file_control.editing.errors import TextControlError
from jarvis_lite.tools.file_control.editing.models import BackupRecord
from jarvis_lite.tools.file_control.reparse_guard import (
    has_reparse_ancestor,
    inspect_path_reparse_state,
)


class TextBackupManager:
    """Manages original-byte verified backups under application-controlled local storage."""

    def __init__(
        self,
        *,
        config: FilesTextBackupsConfig,
        project_root: Path | None = None,
    ) -> None:
        self._config = config
        self._project_root = (project_root or resolve_project_root()).resolve()
        self._backup_dir = resolve_app_path(
            self._project_root,
            config.directory,
            allow_absolute=False,
            writable=True,
        )

    @property
    def backup_dir(self) -> Path:
        return self._backup_dir

    def inspect_capacity(self) -> dict[str, int]:
        """Inspect current backup count and total bytes without deleting or pruning anything."""
        if not self._backup_dir.exists():
            return {"count": 0, "total_bytes": 0}
        cnt = 0
        total = 0
        try:
            with os.scandir(self._backup_dir) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if stat.S_ISREG(st.st_mode):
                        cnt += 1
                        total += int(st.st_size)
        except OSError:
            pass
        return {"count": cnt, "total_bytes": total}

    def create_verified_backup(
        self,
        *,
        root_id: str,
        source_relative_path: str,
        original_bytes: bytes,
    ) -> BackupRecord:
        """Exclusively store and SHA-256 verify exact original bytes before any replacement."""
        if not self._config.enabled:
            raise TextControlError(
                "BACKUP_CREATION_FAILED",
                "Text backup storage is disabled while replacement requires a verified backup.",
            )

        req_size = len(original_bytes)
        if req_size > self._config.max_single_backup_bytes:
            raise TextControlError(
                "BACKUP_STORAGE_LIMIT_REACHED",
                f"Original file ({req_size} bytes) exceeds max single backup limit ({self._config.max_single_backup_bytes} bytes).",
            )

        self._backup_dir.mkdir(parents=True, exist_ok=True)
        has_rep, _ = has_reparse_ancestor(self._backup_dir, stop_at=self._project_root)
        if has_rep:
            raise TextControlError(
                "BACKUP_CREATION_FAILED",
                "Backup directory path uses a symbolic link or junction.",
            )

        cap = self.inspect_capacity()
        if cap["count"] >= self._config.max_backup_count:
            raise TextControlError(
                "BACKUP_STORAGE_LIMIT_REACHED",
                f"Backup count limit ({self._config.max_backup_count}) reached in '{self._config.directory}'; manual cleanup required.",
            )
        if (cap["total_bytes"] + req_size) > self._config.max_total_bytes:
            raise TextControlError(
                "BACKUP_STORAGE_LIMIT_REACHED",
                f"Total backup capacity limit ({self._config.max_total_bytes} bytes) reached; manual cleanup required.",
            )

        try:
            usage = shutil.disk_usage(self._backup_dir)
            if usage.free < max(req_size * 2, 65536):
                raise TextControlError(
                    "BACKUP_STORAGE_LIMIT_REACHED",
                    "Insufficient free disk space to write backup safely.",
                )
        except TextControlError:
            raise
        except OSError as exc:
            raise TextControlError("BACKUP_CREATION_FAILED", f"Cannot check backup volume space: {type(exc).__name__}") from exc

        expected_sha = compute_sha256(original_bytes)
        ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_id = uuid.uuid4().hex[:10]
        filename = f"{ts_slug}_{root_id}_{backup_id}.bak"
        backup_abs = self._backup_dir / filename

        try:
            with open(backup_abs, "xb") as fh:
                fh.write(original_bytes)
                fh.flush()
                os.fsync(fh.fileno())
        except OSError as exc:
            raise TextControlError(
                "BACKUP_CREATION_FAILED",
                f"Failed to create exclusive backup file: {type(exc).__name__}",
            ) from exc

        # Strict post-backup verification
        rep = inspect_path_reparse_state(backup_abs)
        if not rep.exists or rep.is_reparse_or_symlink:
            raise TextControlError(
                "BACKUP_VERIFICATION_FAILED",
                "Backup path missing or is a reparse point after write.",
            )
        try:
            st = os.lstat(backup_abs)
            if not stat.S_ISREG(st.st_mode) or int(st.st_size) != req_size:
                raise TextControlError(
                    "BACKUP_VERIFICATION_FAILED",
                    "Backup size mismatch during verification read-back.",
                )
            with open(backup_abs, "rb") as rfh:
                actual_bytes = rfh.read(req_size + 1)
        except TextControlError:
            raise
        except OSError as exc:
            raise TextControlError(
                "BACKUP_VERIFICATION_FAILED",
                f"Failed reading back backup file for SHA-256 check: {type(exc).__name__}",
            ) from exc

        if compute_sha256(actual_bytes) != expected_sha:
            raise TextControlError(
                "BACKUP_VERIFICATION_FAILED",
                "Backup SHA-256 verification failed; aborting original file modification.",
            )

        return BackupRecord(
            backup_id=backup_id,
            root_id=root_id,
            source_relative_path=source_relative_path,
            backup_relative_path=f"{self._config.directory}/{filename}",
            backup_abs_path=backup_abs,
            size_bytes=req_size,
            sha256=expected_sha,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            verified=True,
        )
