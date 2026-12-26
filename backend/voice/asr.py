"""语音识别 (ASR) 可插拔接口与本地 SenseVoice 预留桩。

Milestone 1 默认由浏览器原生 Web Speech API (`zh-CN`) 提供零依赖语音输入；
Milestone 2 可在 RTX 4060 (8GB) 上安装 `funasr` 并加载 `iic/SenseVoiceSmall`
（仅需 ~1GB 显存，延迟约 100~200ms，且自带笑声/叹气/情绪标签识别）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class BaseASRProvider(ABC):
    @abstractmethod
    async def transcribe(self, audio_bytes: bytes, content_type: str = "audio/webm") -> dict[str, Any]:
        """将音频转写为 {'text': str, 'emotion': str}。"""


class SenseVoicePlaceholderProvider(BaseASRProvider):
    async def transcribe(self, audio_bytes: bytes, content_type: str = "audio/webm") -> dict[str, Any]:
        raise NotImplementedError(
            "本地 SenseVoice ASR 尚未启用（Milestone 2 预留）。"
            "当前请直接使用页面中的浏览器麦克风按钮；"
            "进阶升级时请在 .venv 中安装 funasr 与 torch (CUDA)，"
            "并实现 SenseVoiceASRProvider 加载 iic/SenseVoiceSmall 即可无缝接入 /api/asr。"
        )
