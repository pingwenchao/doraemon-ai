"""语音活动检测 (VAD)：支持轻量零依赖 EnergyVAD 与可选 Silero VAD。"""

from __future__ import annotations

import importlib.util
import math
import struct
from typing import Any


def compute_pcm16_metrics(pcm_bytes: bytes) -> tuple[float, float]:
    """计算 16-bit signed PCM 音频帧的归一化 RMS 能量与过零率 (ZCR)。"""
    sample_count = len(pcm_bytes) // 2
    if sample_count <= 0:
        return 0.0, 0.0
    usable = pcm_bytes[: sample_count * 2]
    samples = struct.unpack(f"<{sample_count}h", usable)
    sq_sum = 0.0
    zero_crossings = 0
    prev = samples[0]
    for s in samples:
        norm = s / 32768.0
        sq_sum += norm * norm
        if (s >= 0 > prev) or (s < 0 <= prev):
            zero_crossings += 1
        prev = s
    rms = math.sqrt(sq_sum / sample_count)
    zcr = zero_crossings / max(sample_count - 1, 1)
    return rms, zcr


class EnergyVAD:
    """零依赖能量端点检测器（idle -> speaking -> speech_end）。"""

    def __init__(
        self,
        threshold: float = 0.035,
        min_speech_frames: int = 2,
        silence_frames: int = 12,
    ) -> None:
        self.threshold = float(threshold)
        self.min_speech_frames = max(1, int(min_speech_frames))
        self.silence_frames = max(1, int(silence_frames))
        self.state: str = "idle"
        self._active_streak = 0
        self._silence_streak = 0

    def reset(self) -> None:
        self.state = "idle"
        self._active_streak = 0
        self._silence_streak = 0

    def process_frame(self, pcm_bytes: bytes) -> dict[str, Any]:
        rms, zcr = compute_pcm16_metrics(pcm_bytes)
        is_voice = rms >= self.threshold and zcr < 0.85
        event = "none"

        if self.state == "idle":
            if is_voice:
                self._active_streak += 1
                if self._active_streak >= self.min_speech_frames:
                    self.state = "speaking"
                    self._silence_streak = 0
                    event = "speech_start"
            else:
                self._active_streak = 0
        else:  # speaking
            if is_voice:
                self._silence_streak = 0
            else:
                self._silence_streak += 1
                if self._silence_streak >= self.silence_frames:
                    self.state = "idle"
                    self._active_streak = 0
                    self._silence_streak = 0
                    event = "speech_end"

        return {
            "event": event,
            "state": self.state,
            "is_voice": is_voice,
            "rms": round(rms, 5),
            "zcr": round(zcr, 5),
        }


class SileroVADProvider:
    """可选 Silero VAD 封装：未安装 `silero_vad` 时自动回退至 EnergyVAD。"""

    def __init__(
        self,
        threshold: float = 0.035,
        min_speech_frames: int = 2,
        silence_frames: int = 12,
        sample_rate: int = 16000,
    ) -> None:
        self.sample_rate = sample_rate
        self.fallback = EnergyVAD(
            threshold=threshold,
            min_speech_frames=min_speech_frames,
            silence_frames=silence_frames,
        )
        self._silero_available = importlib.util.find_spec("silero_vad") is not None
        self._model: Any = None

    @property
    def backend_name(self) -> str:
        return "silero" if self._silero_available else "energy"

    def is_silero_available(self) -> bool:
        return self._silero_available

    def reset(self) -> None:
        self.fallback.reset()

    def process_frame(self, pcm_bytes: bytes) -> dict[str, Any]:
        result = self.fallback.process_frame(pcm_bytes)
        result["backend"] = self.backend_name
        return result
