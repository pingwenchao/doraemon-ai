"""语义记忆召回、每日观察日记与主动关怀免打扰测试 (#4)。"""

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.brain.llm import UnifiedLLMClient
from backend.brain.proactive import ProactiveCareManager, is_in_dnd
from backend.config import Settings
from backend.main import create_app
from backend.memory.store import MemoryStore


def test_semantic_synonym_memory_recall(tmp_path: Path):
    store = MemoryStore(tmp_path / "sem.db")
    store.add_memory("每天早上喜欢喝冰咖啡", category="preference", importance=4)
    store.add_memory("周末经常去打羽毛球", category="habit", importance=3)
    store.add_memory("最近正在学 Python 异步编程", category="goal", importance=4)

    # 同义词查询：“美式” -> “咖啡”
    coffee_hits = store.search_memories("美式", limit=3)
    assert len(coffee_hits) >= 1
    assert "咖啡" in coffee_hits[0]["content"]

    # 同义词查询：“写代码” -> “编程”
    code_hits = store.search_memories("写代码", limit=3)
    assert len(code_hits) >= 1
    assert "编程" in code_hits[0]["content"]


def test_dnd_overnight_and_same_day():
    # 跨午夜免打扰 23:30 - 08:00
    assert is_in_dnd(datetime(2026, 12, 26, 23, 45), "23:30", "08:00") is True
    assert is_in_dnd(datetime(2026, 12, 26, 2, 10), "23:30", "08:00") is True
    assert is_in_dnd(datetime(2026, 12, 26, 8, 0), "23:30", "08:00") is False
    assert is_in_dnd(datetime(2026, 12, 26, 15, 0), "23:30", "08:00") is False

    # 同日区间 13:00 - 14:30
    assert is_in_dnd(datetime(2026, 12, 26, 13, 30), "13:00", "14:30") is True
    assert is_in_dnd(datetime(2026, 12, 26, 15, 0), "13:00", "14:30") is False


@pytest.mark.asyncio
async def test_proactive_care_cooldown_dnd_and_diary(tmp_path: Path):
    store = MemoryStore(tmp_path / "care.db")
    settings = Settings(
        _env_file=None,
        default_provider="deepseek",  # 无 API key，测试离线规则日记生成
        deepseek_api_key="",
        proactive_care_enabled=True,
        proactive_cooldown_minutes=30,
        dnd_start="23:30",
        dnd_end="08:00",
        user_nickname="小明",
    )
    mgr = ProactiveCareManager(settings, store, UnifiedLLMClient(settings))

    # 降低体力触发想吃铜锣烧
    store.update_state(energy_delta=-70)

    # 免打扰时段内不打扰
    assert mgr.check_and_build_care(datetime(2026, 12, 26, 23, 40)) is None

    # 白天触发低体力关怀
    t1 = datetime(2026, 12, 26, 14, 0)
    c1 = mgr.check_and_build_care(t1)
    assert c1 is not None
    assert c1["kind"] == "low_energy"
    assert c1["emotion"] == "dorayaki"

    # 冷却期内不重复触发
    assert mgr.check_and_build_care(t1 + timedelta(minutes=10)) is None

    # 超过冷却期可再次触发
    c2 = mgr.check_and_build_care(t1 + timedelta(minutes=35))
    assert c2 is not None

    # 写入今日对话并离线生成观察日记
    today = datetime.now().astimezone().strftime("%Y-%m-%d")
    store.add_message("user", "今天写了好多 Python 代码")
    store.add_message("assistant", "辛苦啦！记得喝口温水哦")
    diary = await mgr.generate_daily_diary(today)
    assert diary["diary_date"] == today
    assert diary["message_count"] == 2
    assert "小明" in diary["summary"]

    assert store.get_latest_diary()["id"] == diary["id"]
    assert store.delete_diary(diary["id"]) is True


def test_diaries_and_mcp_endpoints(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        default_provider="deepseek",
        deepseek_api_key="",
        tts_provider="none",
    )
    app = create_app(
        settings=settings,
        db_path=tmp_path / "dm.db",
        enable_reminder_loop=False,
        mcp_config_path=tmp_path / "nonexistent_mcp.json",
    )
    with TestClient(app) as client:
        r_gen = client.post("/api/diaries/generate", json={})
        assert r_gen.status_code == 200
        did = r_gen.json()["diary"]["id"]

        r_list = client.get("/api/diaries")
        assert r_list.status_code == 200
        assert len(r_list.json()["diaries"]) == 1

        r_del = client.delete(f"/api/diaries/{did}")
        assert r_del.status_code == 200

        r_mcp = client.get("/api/mcp/servers")
        assert r_mcp.status_code == 200
        assert r_mcp.json()["config_exists"] is False
