"""后台异步记忆提炼器：对话完成后静默提取值得长期记住的用户信息。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import TYPE_CHECKING

from backend.config import Settings, is_provider_configured

if TYPE_CHECKING:
    from backend.brain.llm import UnifiedLLMClient
    from backend.memory.store import MemoryStore

logger = logging.getLogger(__name__)

EXTRACTION_SYSTEM_PROMPT = (
    "你是一个记忆提取助手。请从用户与哆啦A梦的一轮对话中，提取 0 到 2 条值得长期记住的用户个人事实、"
    "偏好、习惯或近期计划。不要记录寒暄、临时情绪或无关细节。\n"
    "仅输出 JSON 数组，不要输出任何额外解释或 markdown 代码块。\n"
    "格式示例：[{\"category\": \"preference\", \"content\": \"用户喜欢喝拿铁\", \"importance\": 3}]\n"
    "category 可选值：fact, preference, plan, habit, goal。\n"
    "如果没有值得记住的新信息，直接输出 []。"
)


def _parse_json_list(raw: str) -> list[dict]:
    cleaned = raw.strip()
    if not cleaned:
        return []
    # 剥离可能出现的 ```json ... ``` 包裹
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
    if match:
        cleaned = match.group(0)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    return [item for item in data if isinstance(item, dict)]


class MemoryExtractor:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        llm_client: UnifiedLLMClient,
    ) -> None:
        self.settings = settings
        self.store = store
        self.llm_client = llm_client
        self._tasks: set[asyncio.Task[None]] = set()

    def extract_async(
        self,
        user_text: str,
        assistant_text: str,
        provider: str,
    ) -> None:
        if not user_text.strip() or len(user_text.strip()) < 4:
            return
        if not is_provider_configured(self.settings, provider):
            return

        task = asyncio.create_task(
            self._extract(user_text, assistant_text, provider)
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _extract(
        self, user_text: str, assistant_text: str, provider: str
    ) -> None:
        try:
            messages = [
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"用户：{user_text}\n哆啦A梦：{assistant_text}",
                },
            ]
            chunks: list[str] = []
            async for event in self.llm_client.stream_chat(
                provider=provider,
                messages=messages,
                tools=None,
                temperature=0.1,
                max_tokens=256,
            ):
                if event["type"] == "text_delta":
                    chunks.append(event["text"])

            items = _parse_json_list("".join(chunks))
            for item in items[:2]:
                content = str(item.get("content", "")).strip()
                if not content or len(content) < 3:
                    continue
                category = str(item.get("category", "fact")).strip()
                try:
                    importance = int(item.get("importance", 3))
                except (TypeError, ValueError):
                    importance = 3
                self.store.add_memory(
                    content=content, category=category, importance=importance
                )
        except Exception as exc:
            logger.debug("异步记忆提炼跳过: %s", exc)
