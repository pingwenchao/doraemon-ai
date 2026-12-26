"""统一 OpenAI 兼容流式 LLM 客户端（支持 DeepSeek / Gemini / Ollama / Custom）。"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

import httpx

from backend.config import Settings, get_provider_config, is_provider_configured

logger = logging.getLogger(__name__)


def resolve_provider_for_turn(
    requested_provider: str | None,
    has_image: bool,
    settings: Settings,
) -> tuple[str, str | None]:
    """根据是否附带图片自动路由至支持视觉的模型（例如 DeepSeek -> Gemini）。"""
    provider = (requested_provider or settings.default_provider).strip().lower()
    if not has_image:
        return provider, None

    try:
        _, _, _, supports_vision = get_provider_config(settings, provider)
    except ValueError:
        provider = settings.default_provider.strip().lower()
        _, _, _, supports_vision = get_provider_config(settings, provider)

    if supports_vision:
        return provider, None

    if is_provider_configured(settings, "gemini"):
        return "gemini", "已切换透视眼镜（Gemini 视觉）帮你看图"
    if (
        is_provider_configured(settings, "custom")
        and settings.custom_supports_vision
    ):
        return "custom", "已切换透视眼镜（自定义视觉模型）帮你看图"

    return provider, "当前模型不支持看图，建议在右侧设置中配置 Gemini API Key 开启透视眼镜"


class UnifiedLLMClient:
    def __init__(self, settings: Settings, timeout_seconds: float = 90.0) -> None:
        self.settings = settings
        self.timeout = httpx.Timeout(timeout_seconds, connect=15.0)

    async def stream_chat(
        self,
        provider: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model_override: str | None = None,
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict[str, Any]]:
        api_key, base_url, default_model, _ = get_provider_config(
            self.settings, provider
        )
        model = (model_override or default_model).strip()

        if provider != "ollama" and not api_key:
            raise RuntimeError(
                f"尚未配置 {provider.upper()} 的 API Key。请在右侧「大脑与声音设置」或 .env 文件中填入后再试。"
            )
        if not base_url or not model:
            raise RuntimeError(f"{provider.upper()} 的 Base URL 或模型名未配置完整。")

        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key or 'ollama'}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        tool_calls_acc: dict[int, dict[str, Any]] = {}

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    detail = body.decode("utf-8", errors="ignore")[:300]
                    raise RuntimeError(
                        f"调用 {provider.upper()} ({model}) 失败 (HTTP {resp.status_code}): {detail}"
                    )

                async for raw_line in resp.aiter_lines():
                    line = raw_line.strip()
                    if not line or line.startswith(":"):
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}

                    content = delta.get("content")
                    if content:
                        if isinstance(content, str):
                            yield {"type": "text_delta", "text": content}
                        elif isinstance(content, list):
                            for part in content:
                                if isinstance(part, dict) and part.get("text"):
                                    yield {"type": "text_delta", "text": str(part["text"])}

                    tc_deltas = delta.get("tool_calls") or []
                    for tc in tc_deltas:
                        idx = int(tc.get("index", 0))
                        entry = tool_calls_acc.setdefault(
                            idx,
                            {
                                "id": tc.get("id") or f"call_{idx}",
                                "type": "function",
                                "function": {"name": "", "arguments": ""},
                            },
                        )
                        if tc.get("id"):
                            entry["id"] = tc["id"]
                        fn = tc.get("function") or {}
                        if fn.get("name"):
                            entry["function"]["name"] += fn["name"]
                        if fn.get("arguments"):
                            entry["function"]["arguments"] += fn["arguments"]

        if tool_calls_acc:
            ordered = [tool_calls_acc[k] for k in sorted(tool_calls_acc.keys())]
            yield {"type": "tool_calls", "tool_calls": ordered}
