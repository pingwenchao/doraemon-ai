"""MemoryStore 单元测试：状态边界、铜锣烧投喂、记忆去重/检索、提醒弹出。"""

from datetime import datetime, timedelta
from pathlib import Path

from backend.memory.store import MemoryStore


def test_state_clamping_and_dorayaki(tmp_path: Path):
    store = MemoryStore(tmp_path / "test.db")
    init_state = store.get_state()
    assert init_state["mood"] == 80
    assert init_state["energy"] == 85
    assert init_state["dorayaki_count"] == 0

    up = store.update_state(mood_delta=50, energy_delta=50, intimacy_delta=2, dorayaki_delta=1)
    assert up["mood"] == 100
    assert up["energy"] == 100
    assert up["intimacy"] == 12
    assert up["dorayaki_count"] == 1

    down = store.update_state(mood_delta=-200, energy_delta=-200, intimacy_delta=-99)
    assert down["mood"] == 0
    assert down["energy"] == 0
    assert down["intimacy"] == 0


def test_memory_add_dedup_search_delete(tmp_path: Path):
    store = MemoryStore(tmp_path / "test.db")
    m1 = store.add_memory("用户最喜欢吃冰镇西瓜", category="preference", importance=4)
    assert m1["deduplicated"] is False

    m2 = store.add_memory("喜欢吃冰镇西瓜", category="preference", importance=5)
    assert m2["deduplicated"] is True
    assert m2["id"] == m1["id"]
    assert m2["importance"] == 5

    store.add_memory("用户正在用 Python 开发哆啦A梦桌宠", category="project", importance=4)

    hits = store.search_memories("西瓜")
    assert len(hits) >= 1
    assert "西瓜" in hits[0]["content"]

    hits_py = store.search_memories("Python")
    assert len(hits_py) >= 1
    assert "Python" in hits_py[0]["content"]

    assert store.delete_memory(m1["id"]) is True
    assert store.delete_memory(m1["id"]) is False


def test_reminders_pop_due_atomically(tmp_path: Path):
    store = MemoryStore(tmp_path / "test.db")
    now = datetime.now().astimezone()
    past = (now - timedelta(seconds=10)).isoformat(timespec="seconds")
    future = (now + timedelta(minutes=10)).isoformat(timespec="seconds")

    r_due = store.add_reminder("喝水休息", past)
    r_later = store.add_reminder("开会", future)

    assert len(store.list_reminders()) == 2
    popped = store.pop_due_reminders(now.isoformat(timespec="seconds"))
    assert [r["id"] for r in popped] == [r_due["id"]]

    # 再次 pop 不会重复触发
    assert store.pop_due_reminders(now.isoformat(timespec="seconds")) == []
    remaining = store.list_reminders()
    assert [r["id"] for r in remaining] == [r_later["id"]]
