"""Fixed-duration PCM frame splitter handling arbitrary callback chunk boundaries."""

from __future__ import annotations

from jarvis_lite.voice.activity.errors import VadError
from jarvis_lite.voice.activity.models import AudioFrame
from jarvis_lite.voice.models import TARGET_CAPTURE_FORMAT, AudioFormat


class FrameSplitter:
    """Accumulates variable-length PCM chunks into ordered fixed-duration analysis frames."""

    def __init__(
        self,
        *,
        audio_format: AudioFormat = TARGET_CAPTURE_FORMAT,
        frame_duration_ms: int = 20,
    ) -> None:
        if (
            audio_format.sample_rate != TARGET_CAPTURE_FORMAT.sample_rate
            or audio_format.channels != TARGET_CAPTURE_FORMAT.channels
            or audio_format.sample_width_bytes != TARGET_CAPTURE_FORMAT.sample_width_bytes
            or audio_format.dtype != "int16"
            or audio_format.endianness != "little"
        ):
            raise VadError(
                "VAD_FORMAT_UNSUPPORTED",
                (
                    f"VAD requires canonical 16000 Hz / 1 ch / int16 PCM; received "
                    f"{audio_format.sample_rate} Hz / {audio_format.channels} ch / {audio_format.dtype}."
                ),
            )
        if frame_duration_ms not in {10, 20, 30, 40}:
            raise VadError(
                "VAD_FRAME_INVALID",
                f"Unsupported frame_duration_ms {frame_duration_ms}; expected 10, 20, 30, or 40.",
            )

        self._format = audio_format
        self._frame_duration_ms = frame_duration_ms
        self._samples_per_frame = (audio_format.sample_rate * frame_duration_ms) // 1000
        self._bytes_per_frame = self._samples_per_frame * audio_format.bytes_per_frame
        self._remainder = bytearray()
        self._next_frame_index = 0
        self._next_sample = 0
        self._total_samples_received = 0

    @property
    def samples_per_frame(self) -> int:
        return self._samples_per_frame

    @property
    def bytes_per_frame(self) -> int:
        return self._bytes_per_frame

    @property
    def frame_duration_ms(self) -> int:
        return self._frame_duration_ms

    @property
    def total_samples_received(self) -> int:
        return self._total_samples_received

    @property
    def buffered_bytes(self) -> int:
        return len(self._remainder)

    def feed(self, chunk: bytes) -> list[AudioFrame]:
        """Append PCM bytes and emit all complete frames preserving exact sample positions."""
        if not chunk:
            return []
        if len(chunk) % self._format.bytes_per_frame != 0:
            raise VadError(
                "VAD_FRAME_INVALID",
                f"Malformed PCM chunk length {len(chunk)}; must be aligned to {self._format.bytes_per_frame} bytes.",
            )

        self._total_samples_received += len(chunk) // self._format.bytes_per_frame
        self._remainder.extend(chunk)

        frames: list[AudioFrame] = []
        offset = 0
        avail = len(self._remainder)
        step = self._bytes_per_frame
        while avail - offset >= step:
            payload = bytes(self._remainder[offset : offset + step])
            start_s = self._next_sample
            end_s = start_s + self._samples_per_frame
            frames.append(
                AudioFrame(
                    frame_index=self._next_frame_index,
                    start_sample=start_s,
                    end_sample=end_s,
                    sample_count=self._samples_per_frame,
                    pcm_payload=payload,
                    is_partial=False,
                )
            )
            self._next_frame_index += 1
            self._next_sample = end_s
            offset += step

        if offset > 0:
            del self._remainder[:offset]
        return frames

    def flush_partial(self) -> AudioFrame | None:
        """Emit remaining unaligned tail samples as a partial frame without padding payload."""
        if not self._remainder:
            return None
        payload = bytes(self._remainder)
        self._remainder.clear()
        sample_count = len(payload) // self._format.bytes_per_frame
        start_s = self._next_sample
        end_s = start_s + sample_count
        frame = AudioFrame(
            frame_index=self._next_frame_index,
            start_sample=start_s,
            end_sample=end_s,
            sample_count=sample_count,
            pcm_payload=payload,
            is_partial=True,
        )
        self._next_frame_index += 1
        self._next_sample = end_s
        return frame

    def reset(self) -> None:
        self._remainder.clear()
        self._next_frame_index = 0
        self._next_sample = 0
        self._total_samples_received = 0
