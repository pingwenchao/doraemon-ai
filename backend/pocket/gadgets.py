"""内置的 5 件四次元口袋秘密道具。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from backend.memory.store import MemoryStore
from backend.pocket.registry import Gadget, PocketRegistry

WEEKDAY_NAMES = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")


def _get_time_period(hour: int) -> str:
    if 5 <= hour < 8:
        return "清晨"
    if 8 <= hour < 12:
        return "上午"
    if 12 <= hour < 14:
        return "中午"
    if 14 <= hour < 18:
        return "下午"
    if 18 <= hour < 22:
        return "晚上"
    return "深夜"


def format_current_time(now: datetime | None = None) -> str:
    current = now or datetime.now().astimezone()
    weekday = WEEKDAY_NAMES[current.weekday()]
    period = _get_time_period(current.hour)
    return f"{current.strftime('%Y-%m-%d')} {weekday} {period} {current.strftime('%H:%M:%S')}"


def create_default_pocket(store: MemoryStore) -> PocketRegistry:
    registry = PocketRegistry()

    # 1. 时光日历 (get_current_time)
    async def handle_get_current_time(_args: dict[str, Any]) -> dict[str, Any]:
        return {
            "ok": True,
            "result": f"现在是 {format_current_time()}",
        }

    registry.register(
        Gadget(
            name="get_current_time",
            display_name="时光日历",
            icon="📅",
            description="查看当前的本地日期、星期、具体时间以及时段（清晨/上午/下午/晚上/深夜）。",
            sample_prompt="现在几点啦？",
            parameters={
                "type": "object",
                "properties": {},
                "required": [],
            },
            handler=handle_get_current_time,
        )
    )

    # 2. 定时铃铛 (set_reminder)
    async def handle_set_reminder(args: dict[str, Any]) -> dict[str, Any]:
        content = str(args.get("content", "")).strip()
        if not content:
            return {"ok": False, "result": "请告诉我需要提醒什么事情呀。"}

        delay_seconds_raw = args.get("delay_seconds")
        delay_minutes_raw = args.get("delay_minutes")

        total_seconds = 0.0
        if delay_seconds_raw is not None:
            total_seconds += float(delay_seconds_raw)
        if delay_minutes_raw is not None:
            total_seconds += float(delay_minutes_raw) * 60.0

        if total_seconds <= 0:
            total_seconds = 60.0

        trigger_dt = datetime.now().astimezone() + timedelta(seconds=total_seconds)
        trigger_iso = trigger_dt.isoformat(timespec="seconds")
        reminder = store.add_reminder(content=content, trigger_at_iso=trigger_iso)
        human_time = trigger_dt.strftime("%H:%M:%S")

        return {
            "ok": True,
            "result": f"已设定定时铃铛（#{reminder['id']}）：将在 {human_time} 提醒「{content}」。",
            "ui_card": {
                "kind": "reminder",
                "id": reminder["id"],
                "content": content,
                "trigger_at": trigger_iso,
            },
        }

    registry.register(
        Gadget(
            name="set_reminder",
            display_name="定时铃铛",
            icon="⏰",
            description="设定一个倒计时提醒。到点后哆啦A梦会主动发出铃声并弹窗/语音提醒用户。",
            sample_prompt="定一个1分钟后的提醒，提醒我伸个懒腰",
            parameters={
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "提醒事项内容，例如：喝水、伸懒腰、交报告",
                    },
                    "delay_minutes": {
                        "type": "number",
                        "description": "多少分钟后提醒（支持小数，如 0.5 表示 30 秒）",
                    },
                    "delay_seconds": {
                        "type": "integer",
                        "description": "多少秒后提醒（可选，适合短提醒）",
                    },
                },
                "required": ["content"],
            },
            handler=handle_set_reminder,
        )
    )

    # 3. 记忆面包·写入 (save_memory)
    async def handle_save_memory(args: dict[str, Any]) -> dict[str, Any]:
        content = str(args.get("content", "")).strip()
        if not content:
            return {"ok": False, "result": "没有提供需要记住的内容呀。"}
        category = str(args.get("category", "fact")).strip() or "fact"
        try:
            importance = int(args.get("importance", 4))
        except (TypeError, ValueError):
            importance = 4
        saved = store.add_memory(content=content, category=category, importance=importance)
        return {
            "ok": True,
            "result": f"已经稳稳印在记忆面包上啦（#{saved['id']}）：{saved['content']}",
        }

    registry.register(
        Gadget(
            name="save_memory",
            display_name="记忆面包·写入",
            icon="🍞",
            description="当用户明确要求记住某个事实、喜好、习惯、目标或重要事项时调用，存入长期记忆。",
            sample_prompt="帮我记住：我最喜欢吃冰镇西瓜，不喜欢香菜",
            parameters={
                "type": "object",
                "properties": {
                    "content": {
                        "type": "string",
                        "description": "要记住的具体内容",
                    },
                    "category": {
                        "type": "string",
                        "description": "分类：fact / preference / plan / habit / goal",
                    },
                    "importance": {
                        "type": "integer",
                        "description": "重要程度 1-5，默认 4",
                    },
                },
                "required": ["content"],
            },
            handler=handle_save_memory,
        )
    )

    # 4. 记忆面包·回忆 (search_memory)
    async def handle_search_memory(args: dict[str, Any]) -> dict[str, Any]:
        query = str(args.get("query", "")).strip()
        memories = store.search_memories(query=query, limit=6)
        if not memories:
            return {"ok": True, "result": "翻了翻记忆面包，暂时没有找到相关的记录。"}
        lines = [f"- [{m['category']}] {m['content']}" for m in memories]
        return {
            "ok": True,
            "result": "找到了这些相关记忆：\n" + "\n".join(lines),
        }

    registry.register(
        Gadget(
            name="search_memory",
            display_name="记忆面包·回忆",
            icon="🔍",
            description="从长期记忆中检索与关键词相关的历史事实、偏好或计划。",
            sample_prompt="你还记得我喜欢吃什么吗？",
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "检索关键词",
                    },
                },
                "required": ["query"],
            },
            handler=handle_search_memory,
        )
    )

    # 5. 任意门 (open_anywhere_door)
    async def handle_open_anywhere_door(args: dict[str, Any]) -> dict[str, Any]:
        url = str(args.get("url", "")).strip()
        label = str(args.get("label", "")).strip() or "传送目的地"
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            return {
                "ok": False,
                "result": "任意门只允许前往安全的 http:// 或 https:// 网址哦。",
            }

        return {
            "ok": True,
            "result": f"咚咚咚！任意门已打开，点击卡片即可前往「{label}」。",
            "ui_card": {
                "kind": "link",
                "label": label,
                "url": url,
            },
        }

    registry.register(
        Gadget(
            name="open_anywhere_door",
            display_name="任意门",
            icon="🚪",
            description="生成一张可点击的网页传送卡片（仅支持安全的 http/https 链接），帮用户直达学习资料、网站、音乐或工具页面。",
            sample_prompt="给我打开任意门去 B站 搜索铜锣烧做法",
            parameters={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "目标网址，必须以 http:// 或 https:// 开头",
                    },
                    "label": {
                        "type": "string",
                        "description": "卡片上显示的简短目的地名称",
                    },
                },
                "required": ["url", "label"],
            },
            handler=handle_open_anywhere_door,
        )
    )

    return registry
