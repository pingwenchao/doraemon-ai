"""主动关怀调度器 & 每日「哆啦A梦观察日记」生成器。"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from backend.config import Settings, is_provider_configured

if TYPE_CHECKING:
    from backend.brain.llm import UnifiedLLMClient
    from backend.memory.store import MemoryStore

logger = logging.getLogger(__name__)


def _parse_hhmm(value: str) -> int | None:
    parts = (value or "").strip().split(":")
    if len(parts) != 2:
        return None
    try:
        h, m = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return h * 60 + m
    return None


def is_in_dnd(now: datetime, dnd_start: str, dnd_end: str) -> bool:
    """判断当前时刻是否处于免打扰时段（支持跨午夜区间，如 23:30~08:00）。"""
    start_m = _parse_hhmm(dnd_start)
    end_m = _parse_hhmm(dnd_end)
    if start_m is None or end_m is None or start_m == end_m:
        return False
    cur_m = now.hour * 60 + now.minute
    if start_m < end_m:
        return start_m <= cur_m < end_m
    # 跨午夜
    return cur_m >= start_m or cur_m < end_m


class ProactiveCareManager:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        llm_client: UnifiedLLMClient,
    ) -> None:
        self.settings = settings
        self.store = store
        self.llm_client = llm_client
        self._last_care_at: datetime | None = None

    def check_and_build_care(
        self, now: datetime | None = None
    ) -> dict[str, Any] | None:
        """检查是否应该主动搭话；遵循免打扰时段与冷却时间限制。"""
        if not self.settings.proactive_care_enabled:
            return None

        current = now or datetime.now().astimezone()
        if current.tzinfo is None:
            current = current.astimezone()

        if is_in_dnd(current, self.settings.dnd_start, self.settings.dnd_end):
            return None

        cooldown = max(1, int(self.settings.proactive_cooldown_minutes))
        if self._last_care_at is not None and (
            current - self._last_care_at
        ) < timedelta(minutes=cooldown):
            return None

        state = self.store.get_state()
        energy = int(state.get("energy", 85))
        nickname = self.settings.user_nickname.strip() or "大雄"

        # 1. 低体力 -> 想吃铜锣烧
        if energy <= 30:
            self._last_care_at = current
            return {
                "kind": "low_energy",
                "emotion": "dorayaki",
                "text": f"咕噜咕噜……{nickname}，我快没电啦，能不能投喂我一个香喷喷的铜锣烧补充能量呀？",
            }

        # 2. 深夜熬夜提醒（位于免打扰之前或关闭免打扰时）
        cur_minutes = current.hour * 60 + current.minute
        if cur_minutes >= 22 * 60 + 30 or cur_minutes < 4 * 60:
            self._last_care_at = current
            return {
                "kind": "late_night",
                "emotion": "sigh",
                "text": f"真是拿你没办法呀，{nickname}，这么晚还没休息吗？记得早点保存进度去睡觉哦。",
            }

        # 3. 长时间未互动主动问候 (>90 分钟)
        last_str = state.get("last_interaction_at", "")
        if last_str:
            try:
                last_dt = datetime.fromisoformat(last_str)
                if last_dt.tzinfo is None:
                    last_dt = last_dt.astimezone()
                if (current - last_dt) >= timedelta(minutes=90):
                    self._last_care_at = current
                    return {
                        "kind": "idle_checkin",
                        "emotion": "happy",
                        "text": f"{nickname}，忙了一阵子啦，要不要站起来伸个懒腰、喝口温水，顺便和我聊两句？",
                    }
            except ValueError:
                pass

        return None

    async def generate_daily_diary(
        self, date_str: str | None = None
    ) -> dict[str, Any]:
        """将指定日期的对话总结为 3~5 句「哆啦A梦观察日记」并持久化。"""
        target_date = (
            date_str.strip()
            if date_str
            else datetime.now().astimezone().strftime("%Y-%m-%d")
        )
        messages = self.store.get_messages_for_date(target_date)
        state = self.store.get_state()
        mood_avg = int(state.get("mood", 80))
        nickname = self.settings.user_nickname.strip() or "大雄"

        if not messages:
            summary = f"{target_date}：{nickname}今天还没有怎么找我聊天，希望他一切顺利，记得按时吃晚饭哦。"
            return self.store.save_diary(
                diary_date=target_date,
                summary=summary,
                mood_avg=mood_avg,
                message_count=0,
            )

        provider = self.settings.default_provider.strip().lower()
        summary = ""
        if is_provider_configured(self.settings, provider):
            try:
                transcript_lines = [
                    f"{'用户' if m['role'] == 'user' else '哆啦A梦'}：{m['content']}"
                    for m in messages[-30:]
                ]
                prompt_msgs = [
                    {
                        "role": "system",
                        "content": (
                            "你是哆啦A梦，请用温柔可爱的第一人称口吻写一篇简短的「今日观察日记」（3~4句，不超过120字），"
                            "总结今天和伙伴聊了什么、他的状态，以及明天想关心他的小事。"
                            "不要输出情绪方括号标签或 markdown 标题。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"日期：{target_date}\n对话记录：\n" + "\n".join(transcript_lines),
                    },
                ]
                parts: list[str] = []
                async for evt in self.llm_client.stream_chat(
                    provider=provider,
                    messages=prompt_msgs,
                    tools=None,
                    temperature=0.6,
                    max_tokens=220,
                ):
                    if evt["type"] == "text_delta":
                        parts.append(evt["text"])
                summary = "".join(parts).strip()
            except Exception as exc:
                logger.debug("LLM 生成观察日记失败，回退规则摘要: %s", exc)

        if not summary:
            user_msgs = [m["content"] for m in messages if m["role"] == "user"]
            sample_topics = "；".join(t[:24] for t in user_msgs[-3:]) if user_msgs else "轻松闲聊"
            summary = (
                f"今天和{nickname}一共聊了 {len(messages)} 条消息，"
                f"聊到了「{sample_topics}」。明天也要继续元气满满地陪着他，希望他别熬夜！"
            )

        return self.store.save_diary(
            diary_date=target_date,
            summary=summary,
            mood_avg=mood_avg,
            message_count=len(messages),
        )
