"""可插拔 TTS 语音合成器：支持 Edge-TTS、CosyVoice (流式)、GPT-SoVITS 与静音模式。

Milestone 2 增强：
- 支持 `synthesize_stream()` 流式音频分片；
- 支持 `health_check()` 本地服务连通性检测；
- 支持 CosyVoice / GPT-SoVITS 的参考音频、参考文本与语种参数配置。

提示：使用角色配音样本微调或克隆音色时，请严格仅限个人学习研究使用，勿公开传播或商用。
"""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

import edge_tts
import httpx

from backend.config import Settings

logger = logging.getLogger(__name__)


class BaseTTSProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    async def synthesize(self, text: str) -> tuple[bytes, str]:
        """返回 (音频字节, mime_type)；失败或关闭时返回 (b"", "")。"""

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[bytes, str]]:
        """默认流式实现：产出完整音频字节块。"""
        audio, mime = await self.synthesize(text)
        if audio:
            yield audio, mime

    async def health_check(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "ok": True,
            "latency_ms": 0,
            "message": "就绪",
        }


class SilentProvider(BaseTTSProvider):
    provider_name = "none"

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        return b"", ""

    async def health_check(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "ok": True,
            "latency_ms": 0,
            "message": "当前为静音模式（仅文字回复）",
        }


class EdgeTTSProvider(BaseTTSProvider):
    provider_name = "edge"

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
        chunks: list[bytes] = []
        async for chunk, _mime in self.synthesize_stream(text):
            chunks.append(chunk)
        return b"".join(chunks), "audio/mpeg"

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[bytes, str]]:
        clean = text.strip()
        if not clean:
            return
        try:
            comm = edge_tts.Communicate(
                clean,
                voice=self.voice,
                rate=self.rate,
                pitch=self.pitch,
            )
            async for item in comm.stream():
                if item.get("type") == "audio" and item.get("data"):
                    yield item["data"], "audio/mpeg"
        except Exception as exc:
            logger.warning("Edge-TTS 合成失败（已自动降级为静音文字）: %s", exc)

    async def health_check(self) -> dict[str, Any]:
        return {
            "provider": self.provider_name,
            "ok": True,
            "latency_ms": 0,
            "voice": self.voice,
            "message": f"Edge-TTS 已就绪（音色: {self.voice}，点击「测试试听」可校验网络）",
        }


async def _probe_http_service(provider_name: str, base_url: str) -> dict[str, Any]:
    url = base_url.rstrip("/")
    t0 = time.perf_counter()
    last_err = ""
    async with httpx.AsyncClient(timeout=3.0) as client:
        for path in ("/health", "/docs", ""):
            try:
                resp = await client.get(f"{url}{path}")
                latency = int((time.perf_counter() - t0) * 1000)
                if resp.status_code < 500:
                    return {
                        "provider": provider_name,
                        "ok": True,
                        "url": url,
                        "status_code": resp.status_code,
                        "latency_ms": latency,
                        "message": f"{provider_name} 服务在线（{latency}ms）",
                    }
            except Exception as exc:
                last_err = str(exc)
    latency = int((time.perf_counter() - t0) * 1000)
    return {
        "provider": provider_name,
        "ok": False,
        "url": url,
        "latency_ms": latency,
        "message": f"无法连接到 {url}：{last_err or '服务未启动'}（将自动降级为文字回复）",
    }


class CosyVoiceHTTPProvider(BaseTTSProvider):
    """本地 CosyVoice / CosyVoice 2 HTTP 服务适配器（支持流式分片）。"""

    provider_name = "cosyvoice"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:9880",
        mode: str = "zero_shot",
        prompt_audio: str = "",
        prompt_text: str = "",
        stream: bool = True,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.mode = mode or "zero_shot"
        self.prompt_audio = prompt_audio.strip()
        self.prompt_text = prompt_text.strip()
        self.stream = bool(stream)

    def build_payload(self, text: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": text.strip(),
            "mode": self.mode,
            "stream": self.stream,
        }
        if self.prompt_audio:
            payload["prompt_audio"] = self.prompt_audio
        if self.prompt_text:
            payload["prompt_text"] = self.prompt_text
        return payload

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[bytes, str]]:
        clean = text.strip()
        if not clean:
            return
        payload = self.build_payload(clean)
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                if self.stream:
                    async with client.stream(
                        "POST", f"{self.base_url}/tts", json=payload
                    ) as resp:
                        if resp.status_code != 200:
                            logger.warning("CosyVoice 流式返回异常: HTTP %s", resp.status_code)
                            return
                        mime = resp.headers.get("content-type", "audio/wav").split(";")[0]
                        async for chunk in resp.aiter_bytes():
                            if chunk:
                                yield chunk, mime
                else:
                    resp = await client.post(f"{self.base_url}/tts", json=payload)
                    if resp.status_code == 200 and resp.content:
                        mime = resp.headers.get("content-type", "audio/wav").split(";")[0]
                        yield resp.content, mime
                    else:
                        logger.warning("CosyVoice 返回异常状态: HTTP %s", resp.status_code)
        except Exception as exc:
            logger.warning("CosyVoice 请求失败（已自动降级为静音文字）: %s", exc)

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        chunks: list[bytes] = []
        mime_out = "audio/wav"
        async for chunk, mime in self.synthesize_stream(text):
            chunks.append(chunk)
            mime_out = mime
        return b"".join(chunks), mime_out

    async def health_check(self) -> dict[str, Any]:
        return await _probe_http_service("cosyvoice", self.base_url)


class GPTSoVITSHTTPProvider(BaseTTSProvider):
    """本地 GPT-SoVITS api_v2.py HTTP 服务适配器（默认 POST {base_url}/tts）。"""

    provider_name = "gptsovits"

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:9880",
        ref_audio_path: str = "",
        prompt_text: str = "",
        prompt_lang: str = "zh",
        text_lang: str = "zh",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.ref_audio_path = ref_audio_path.strip()
        self.prompt_text = prompt_text.strip()
        self.prompt_lang = prompt_lang.strip() or "zh"
        self.text_lang = text_lang.strip() or "zh"

    def build_payload(self, text: str) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": text.strip(),
            "text_lang": self.text_lang,
            "prompt_lang": self.prompt_lang,
            "media_type": "wav",
        }
        if self.ref_audio_path:
            payload["ref_audio_path"] = self.ref_audio_path
        if self.prompt_text:
            payload["prompt_text"] = self.prompt_text
        return payload

    async def synthesize_stream(self, text: str) -> AsyncIterator[tuple[bytes, str]]:
        clean = text.strip()
        if not clean:
            return
        payload = self.build_payload(clean)
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                async with client.stream(
                    "POST", f"{self.base_url}/tts", json=payload
                ) as resp:
                    if resp.status_code != 200:
                        logger.warning("GPT-SoVITS 返回异常状态: HTTP %s", resp.status_code)
                        return
                    mime = resp.headers.get("content-type", "audio/wav").split(";")[0]
                    async for chunk in resp.aiter_bytes():
                        if chunk:
                            yield chunk, mime
        except Exception as exc:
            logger.warning("GPT-SoVITS 请求失败（已自动降级为静音文字）: %s", exc)

    async def synthesize(self, text: str) -> tuple[bytes, str]:
        chunks: list[bytes] = []
        mime_out = "audio/wav"
        async for chunk, mime in self.synthesize_stream(text):
            chunks.append(chunk)
            mime_out = mime
        return b"".join(chunks), mime_out

    async def health_check(self) -> dict[str, Any]:
        return await _probe_http_service("gptsovits", self.base_url)


def create_tts_provider(settings: Settings) -> BaseTTSProvider:
    mode = (settings.tts_provider or "edge").strip().lower()
    if mode == "none":
        return SilentProvider()
    if mode == "cosyvoice":
        return CosyVoiceHTTPProvider(
            base_url=settings.cosyvoice_url,
            mode=settings.cosyvoice_mode,
            prompt_audio=settings.cosyvoice_prompt_audio,
            prompt_text=settings.cosyvoice_prompt_text,
            stream=settings.cosyvoice_stream,
        )
    if mode == "gptsovits":
        return GPTSoVITSHTTPProvider(
            base_url=settings.gptsovits_url,
            ref_audio_path=settings.gptsovits_ref_audio,
            prompt_text=settings.gptsovits_prompt_text,
            prompt_lang=settings.gptsovits_prompt_lang,
            text_lang=settings.gptsovits_text_lang,
        )
    return EdgeTTSProvider(
        voice=settings.edge_tts_voice,
        rate=settings.edge_tts_rate,
        pitch=settings.edge_tts_pitch,
    )
