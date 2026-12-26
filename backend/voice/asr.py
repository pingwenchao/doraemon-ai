"""语音识别 (ASR)：本地 SenseVoice (FunASR) 实现与情绪/声学事件解析。

支持解析 SenseVoice 输出的富文本标签（例如 `<|zh|><|HAPPY|><|Laughter|>今天真开心`），
在未安装 `funasr` / `torch` 时优雅降级并给出 RTX 4060 安装指引。
"""

from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import re
import tempfile
from abc import ABC, abstractmethod
from typing import Any

from backend.config import Settings

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<\|([^|>]+)\|>")

EMOTION_MAP: dict[str, str] = {
    "HAPPY": "happy",
    "SAD": "sad",
    "ANGRY": "angry",
    "NEUTRAL": "neutral",
    "FEARFUL": "anxious",
    "DISGUSTED": "upset",
    "SURPRISED": "surprised",
}

LANGUAGE_TAGS = frozenset({"zh", "en", "yue", "ja", "ko", "nospeech", "auto"})
EVENT_TAGS = frozenset(
    {
        "Speech",
        "BGM",
        "Applause",
        "Laughter",
        "Cry",
        "Crying",
        "Sneeze",
        "Breath",
        "Cough",
        "Sigh",
    }
)

MIME_SUFFIX_MAP: dict[str, str] = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
}


def parse_sensevoice_output(raw_text: str) -> dict[str, Any]:
    """解析 SenseVoice 富文本输出为结构化字典。"""
    language = "zh"
    emotion = "neutral"
    events: list[str] = []

    for token in _TAG_RE.findall(raw_text or ""):
        cleaned = token.strip()
        upper = cleaned.upper()
        lower = cleaned.lower()
        if lower in LANGUAGE_TAGS:
            language = lower
        elif upper in EMOTION_MAP:
            emotion = EMOTION_MAP[upper]
        elif cleaned in EVENT_TAGS or upper in {e.upper() for e in EVENT_TAGS}:
            events.append(cleaned)

    clean_text = _TAG_RE.sub("", raw_text or "").strip()
    return {
        "text": clean_text,
        "emotion": emotion,
        "events": events,
        "language": language,
    }


class BaseASRProvider(ABC):
    @abstractmethod
    async def transcribe(
        self, audio_bytes: bytes, content_type: str = "audio/webm"
    ) -> dict[str, Any]:
        """将音频转写为 {'text': str, 'emotion': str, 'events': list[str], 'language': str}。"""

    def is_available(self) -> bool:
        return False


class SenseVoiceASRProvider(BaseASRProvider):
    """基于阿里 FunASR SenseVoiceSmall 的本地低延迟语音识别器。"""

    def __init__(
        self,
        model_id: str = "iic/SenseVoiceSmall",
        device: str = "cuda:0",
    ) -> None:
        self.model_id = model_id or "iic/SenseVoiceSmall"
        self.device = device or "cuda:0"
        self._model: Any = None
        self._load_lock = asyncio.Lock()

    def is_available(self) -> bool:
        return importlib.util.find_spec("funasr") is not None

    def _ensure_model_sync(self) -> Any:
        if self._model is not None:
            return self._model
        if not self.is_available():
            raise NotImplementedError(
                "尚未安装本地 funasr / torch (CUDA)。"
                "可运行 scripts/install_gpu_voice.ps1 一键安装 RTX 4060 语音依赖，"
                "或继续使用页面中的浏览器原生麦克风按钮。"
            )
        from funasr import AutoModel  # type: ignore[import-not-found]

        logger.info("正在加载 SenseVoice 模型: %s (%s)", self.model_id, self.device)
        self._model = AutoModel(
            model=self.model_id,
            device=self.device,
            disable_update=True,
        )
        return self._model

    def _run_inference_sync(self, file_path: str) -> dict[str, Any]:
        model = self._ensure_model_sync()
        res = model.generate(
            input=file_path,
            cache={},
            language="auto",
            use_itn=True,
            batch_size_s=60,
        )
        if not res:
            return {"text": "", "emotion": "neutral", "events": [], "language": "zh"}
        raw = str(res[0].get("text", "")) if isinstance(res[0], dict) else str(res[0])
        return parse_sensevoice_output(raw)

    async def transcribe(
        self, audio_bytes: bytes, content_type: str = "audio/webm"
    ) -> dict[str, Any]:
        if not audio_bytes:
            return {"text": "", "emotion": "neutral", "events": [], "language": "zh"}
        if not self.is_available():
            raise NotImplementedError(
                "本地 SenseVoice ASR 尚未安装依赖。"
                "请运行 .\\scripts\\install_gpu_voice.ps1（RTX 4060 CUDA）后重试，"
                "或切换回浏览器原生语音输入。"
            )

        mime_base = (content_type or "audio/webm").split(";")[0].strip().lower()
        suffix = MIME_SUFFIX_MAP.get(mime_base, ".webm")

        tmp_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name

            async with self._load_lock:
                return await asyncio.to_thread(self._run_inference_sync, tmp_path)
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass


class SenseVoicePlaceholderProvider(SenseVoiceASRProvider):
    """向后兼容别名。"""


def create_asr_provider(settings: Settings) -> BaseASRProvider:
    return SenseVoiceASRProvider(
        model_id=settings.sensevoice_model,
        device=settings.sensevoice_device,
    )
