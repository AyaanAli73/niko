"""Memory-only bounded Tesseract subprocess runner (Part 8.3)."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

from jarvis_lite.vision.visual.errors import VisualObservationError
from jarvis_lite.vision.visual.tesseract_assets import validate_language_mode


def run_tesseract_tsv(
    png_bytes: bytes,
    executable_path: Path,
    tessdata_dir: Path,
    language: str = "eng+hin",
    psm: int = 6,
    oem: int = 1,
    timeout_seconds: float = 8.0,
    max_output_bytes: int = 4_194_304,
    cancel_event: threading.Event | None = None,
) -> tuple[bytes, float]:
    """Execute tesseract.exe via stdin/stdout pipes without temporary image files."""
    if cancel_event is not None and cancel_event.is_set():
        raise VisualObservationError("CANCELLED", "OCR cancelled before process launch.")

    validated_lang = validate_language_mode(language)
    if oem != 1:
        raise VisualObservationError("FAILED", f"Only OEM 1 (LSTM) is permitted; got {oem}.")
    if psm < 0 or psm > 13:
        raise VisualObservationError("FAILED", f"Invalid PSM {psm}; expected 0..13.")
    if not png_bytes:
        raise VisualObservationError("IMAGE_INVALID", "Cannot run OCR on empty image bytes.")

    argv = [
        str(executable_path),
        "stdin",
        "stdout",
        "--tessdata-dir",
        str(tessdata_dir),
        "-l",
        validated_lang,
        "--oem",
        str(oem),
        "--psm",
        str(psm),
        "tsv",
    ]
    env = os.environ.copy()
    env["OMP_THREAD_LIMIT"] = "2"

    start = time.monotonic()
    deadline = start + max(0.5, float(timeout_seconds))
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        shell=False,
    )

    stdout_chunks: list[bytes] = []
    stderr_chunks: list[bytes] = []

    def _read_stream(stream: object, target: list[bytes], limit: int) -> None:
        total = 0
        while True:
            chunk = stream.read(65536)  # type: ignore[attr-defined]
            if not chunk:
                break
            if total < limit:
                target.append(chunk[: limit - total])
            total += len(chunk)

    stdout_thread = threading.Thread(
        target=_read_stream, args=(proc.stdout, stdout_chunks, max_output_bytes), daemon=True
    )
    stderr_thread = threading.Thread(
        target=_read_stream, args=(proc.stderr, stderr_chunks, 65536), daemon=True
    )
    stdout_thread.start()
    stderr_thread.start()

    try:
        assert proc.stdin is not None
        try:
            proc.stdin.write(png_bytes)
            proc.stdin.close()
        except BrokenPipeError:
            pass

        while proc.poll() is None:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.5)
                raise VisualObservationError("CANCELLED", "OCR cancelled during Tesseract execution.")

            if time.monotonic() >= deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=1.5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=1.5)
                raise VisualObservationError(
                    "OCR_TIMEOUT",
                    f"Tesseract OCR exceeded {timeout_seconds:.1f}s timeout.",
                )
            time.sleep(0.02)

        stdout_thread.join(timeout=1.0)
        stderr_thread.join(timeout=1.0)
        elapsed_ms = (time.monotonic() - start) * 1000.0

        if cancel_event is not None and cancel_event.is_set():
            raise VisualObservationError("CANCELLED", "OCR cancelled; late output discarded.")

        if proc.returncode != 0:
            raise VisualObservationError(
                "OCR_OUTPUT_INVALID",
                f"Tesseract exited with code {proc.returncode}.",
            )
        return b"".join(stdout_chunks), round(elapsed_ms, 2)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=1.0)
