"""离线唤醒词引擎：支持浏览器短语匹配与可选 openWakeWord 本地模型检测。"""

from __future__ import annotations

import importlib.util
import logging
import re
from typing import Any

from backend.config import Settings

logger = logging.getLogger(__name__)

_LEADING_PUNCT_RE = re.compile(r"^[\s,，。！!？?、:：;；~～\-—]+")


def parse_wake_phrases(csv_str: str) -> list[str]:
    """解析逗号分隔的唤醒词列表并去重。"""
    if not csv_str:
        return []
    seen: set[str] = set()
    phrases: list[str] = []
    for part in re.split(r"[,，\n]+", csv_str):
        cleaned = part.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            phrases.append(cleaned)
    return phrases


def match_wake_phrase(transcript: str, phrases: list[str]) -> tuple[bool, str]:
    """不区分大小写检测文本中是否包含唤醒词，返回 (是否命中, 去除唤醒词后的指令)。"""
    text = (transcript or "").strip()
    if not text or not phrases:
        return False, ""

    lowered = text.lower()
    # 优先匹配较长短语
    for phrase in sorted(phrases, key=len, reverse=True):
        p_lower = phrase.lower()
        idx = lowered.find(p_lower)
        if idx != -1:
            remainder = text[idx + len(phrase) :]
            remainder = _LEADING_PUNCT_RE.sub("", remainder).strip()
            return True, remainder
    return False, ""


class WakeWordEngine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._oww_model: Any = None

    @property
    def openwakeword_installed(self) -> bool:
        return importlib.util.find_spec("openwakeword") is not None

    @property
    def phrases(self) -> list[str]:
        return parse_wake_phrases(self.settings.wake_word_phrases)

    def match_text(self, transcript: str) -> tuple[bool, str]:
        return match_wake_phrase(transcript, self.phrases)

    def status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.settings.wake_word_enabled),
            "engine": self.settings.wake_word_engine,
            "openwakeword_installed": self.openwakeword_installed,
            "phrases": self.phrases,
            "model_path": self.settings.wake_word_model_path,
            "threshold": float(self.settings.wake_word_threshold),
        }

    def detect_pcm16(self, pcm_bytes: bytes) -> dict[str, Any]:
        """可选：使用 openWakeWord 对 PCM16 帧进行本地唤醒词评分。"""
        if not self.openwakeword_installed:
            return {"triggered": False, "score": 0.0, "label": "", "available": False}

        try:
            import numpy as np  # type: ignore[import-not-found]
            from openwakeword.model import Model  # type: ignore[import-not-found]

            if self._oww_model is None:
                model_path = self.settings.wake_word_model_path.strip()
                if model_path:
                    self._oww_model = Model(wakeword_models=[model_path])
                else:
                    self._oww_model = Model()

            audio = np.frombuffer(pcm_bytes, dtype=np.int16)
            scores = self._oww_model.predict(audio)
            best_label = ""
            best_score = 0.0
            for label, score in scores.items():
                val = float(score)
                if val > best_score:
                    best_score = val
                    best_label = str(label)
            return {
                "triggered": best_score >= float(self.settings.wake_word_threshold),
                "score": round(best_score, 4),
                "label": best_label,
                "available": True,
            }
        except Exception as exc:
            logger.warning("openWakeWord 推理异常: %s", exc)
            return {"triggered": False, "score": 0.0, "label": "", "available": False, "error": str(exc)}
