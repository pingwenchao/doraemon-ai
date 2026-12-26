"""可插拔 TTS 语音合成器。

默认使用免费的 Edge-TTS 跑通全流程；
Milestone 2 可在 RTX 4060 (8GB) 本地启动 CosyVoice 或 GPT-SoVITS 服务，
然后在设置中切换 `TTS_PROVIDER=cosyvoice` 或 `gptsovits` 无缝升级音色。
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

import edge_tts
import httpx

from backend.config import Settings

logger = logging.getLogger(__name__)


class BaseTTSProvider(ABC):
    @abstractmethod
    async def synthesize(self, text: str) -> tuple[bytes, str]:
        """返回 (音频字节, mime_type)；失败或关闭时返回 (b"", "")。"""


class SilentProvider(BaseTTSProvider):
    async def synthesize(self, text: str) -> tuple[bytes, str]:
        return b"", ""


class EdgeTTSProvider(BaseTTSProvider):
    def __init__(
        self,
        voice: str = "zh-CN-XiaoyiNeural",
        rate: str = "+5%",
        pitch: str = "+8Hz",
    ) -> None:
        self.voice = voice or "zh-CN-XiaoyiNeural"
        self.rate = rate or "+0%"
        self.pitch = pitch or "+0Hz"

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        clean = text.strip()
        if not clean:
            return b"", "audio/mpeg"
        try:
            comm = edge_tts.Communicate(
                clean,
                voice=self.voice,
                rate=self.rate,
                pitch=self.pitch,
            )
            chunks: list[bytes] = []
            async for item in comm.stream():
                if item.get("type") == "audio":
                    chunks.append(item["data"])
            return b"".join(chunks), "audio/mpeg"
        except Exception as exc:
            logger.warning("Edge-TTS 合成失败（已自动降级为静音文字）: %s", exc)
            return b"", "audio/mpeg"


class CosyVoiceHTTPProvider(BaseTTSProvider):
    """本地 CosyVoice HTTP 服务适配器（默认 POST {base_url}/tts）。"""

    def __init__(self, base_url: str = "http://127.0.0.1:9880") -> None:
        self.base_url = base_url.rstrip("/")

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        clean = text.strip()
        if not clean:
            return b"", "audio/wav"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/tts",
                    json={"text": clean, "stream": False},
                )
                if resp.status_code == 200 and resp.content:
                    mime = resp.headers.get("content-type", "audio/wav").split(";")[0]
                    return resp.content, mime
                logger.warning("CosyVoice 返回异常状态: HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("CosyVoice 请求失败: %s", exc)
        return b"", "audio/wav"


class GPTSoVITSHTTPProvider(BaseTTSProvider):
    """本地 GPT-SoVITS api_v2.py HTTP 服务适配器（默认 POST {base_url}/tts）。"""

    def __init__(self, base_url: str = "http://127.0.0.1:9880") -> None:
        self.base_url = base_url.rstrip("/")

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        clean = text.strip()
        if not clean:
            return b"", "audio/wav"
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/tts",
                    json={"text": clean, "text_lang": "zh", "media_type": "wav"},
                )
                if resp.status_code == 200 and resp.content:
                    mime = resp.headers.get("content-type", "audio/wav").split(";")[0]
                    return resp.content, mime
                logger.warning("GPT-SoVITS 返回异常状态: HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("GPT-SoVITS 请求失败: %s", exc)
        return b"", "audio/wav"


def create_tts_provider(settings: Settings) -> BaseTTSProvider:
    mode = (settings.tts_provider or "edge").strip().lower()
    if mode == "none":
        return SilentProvider()
    if mode == "cosyvoice":
        return CosyVoiceHTTPProvider(base_url=settings.cosyvoice_url)
    if mode == "gptsovits":
        return GPTSoVITSHTTPProvider(base_url=settings.gptsovits_url)
    return EdgeTTSProvider(
        voice=settings.edge_tts_voice,
        rate=settings.edge_tts_rate,
        pitch=settings.edge_tts_pitch,
    )
