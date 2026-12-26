"""四次元口袋道具单元测试：Tool Schema 导出与 5 件内置道具校验。"""

from pathlib import Path

import pytest

from backend.memory.store import MemoryStore
from backend.pocket.gadgets import create_default_pocket


@pytest.mark.asyncio
async def test_pocket_schema_and_gadgets(tmp_path: Path):
    store = MemoryStore(tmp_path / "test.db")
    pocket = create_default_pocket(store)

    tools = pocket.to_openai_tools()
    tool_names = {t["function"]["name"] for t in tools}
    assert tool_names == {
        "get_current_time",
        "set_reminder",
        "save_memory",
        "search_memory",
        "open_anywhere_door",
    }

    # 1. 时光日历
    time_res = await pocket.execute("get_current_time", {})
    assert time_res["ok"] is True
    assert time_res["gadget_name"] == "时光日历"

    # 2. 定时铃铛
    rem_res = await pocket.execute("set_reminder", {"content": "伸个懒腰", "delay_seconds": 30})
    assert rem_res["ok"] is True
    assert rem_res["ui_card"]["kind"] == "reminder"
    assert len(store.list_reminders()) == 1

    # 3. 记忆面包·写入 & 回忆
    save_res = await pocket.execute(
        "save_memory", {"content": "讨厌吃香菜", "category": "preference", "importance": 5}
    )
    assert save_res["ok"] is True
    search_res = await pocket.execute("search_memory", {"query": "香菜"})
    assert search_res["ok"] is True
    assert "香菜" in search_res["result"]

    # 4. 任意门 URL 安全校验
    ok_door = await pocket.execute(
        "open_anywhere_door", {"url": "https://example.com", "label": "示例站点"}
    )
    assert ok_door["ok"] is True
    assert ok_door["ui_card"] == {
        "kind": "link",
        "label": "示例站点",
        "url": "https://example.com",
    }

    bad_door = await pocket.execute(
        "open_anywhere_door", {"url": "javascript:alert(1)", "label": "危险链接"}
    )
    assert bad_door["ok"] is False
    assert "ui_card" not in bad_door
