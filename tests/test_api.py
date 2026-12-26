"""FastAPI REST & WebSocket 集成测试（Mock LLM 流式输出 + 工具调用）。"""

from pathlib import Path
from typing import Any, AsyncIterator

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app


class FakeLLMClient:
    """模拟两轮流式输出：第一轮触发 set_reminder 工具调用，第二轮输出带情绪标签的回复。"""

    def __init__(self) -> None:
        self.calls = 0

    async def stream_chat(
        self,
        provider: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model_override: str | None = None,
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict[str, Any]]:
        self.calls += 1
        # 如果是在工具调用结果之后（或者提取记忆），直接返回最终文本
        if any(m.get("role") == "tool" for m in messages):
            yield {"type": "text_delta", "text": "[ha"}
            yield {"type": "text_delta", "text": "ppy]已经帮你定好喝水提醒啦！"}
            return
        if not tools:
            yield {"type": "text_delta", "text": "[]"}
            return
        # 第一轮请求掏出定时铃铛
        yield {
            "type": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_test_1",
                    "type": "function",
                    "function": {
                        "name": "set_reminder",
                        "arguments": '{"content": "喝温水", "delay_seconds": 60}',
                    },
                }
            ],
        }


def _make_test_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        default_provider="ollama",
        tts_provider="none",
        user_nickname="测试大雄",
    )
    fake_llm = FakeLLMClient()
    return create_app(
        settings=settings,
        db_path=tmp_path / "api_test.db",
        llm_client=fake_llm,  # type: ignore[arg-type]
        enable_reminder_loop=False,
    )


def test_rest_endpoints(tmp_path: Path):
    app = _make_test_app(tmp_path)
    with TestClient(app) as client:
        r_index = client.get("/")
        assert r_index.status_code == 200
        assert "哆啦A梦" in r_index.text

        r_status = client.get("/api/status")
        assert r_status.status_code == 200
        data = r_status.json()
        assert data["default_provider"] == "ollama"
        assert data["user_nickname"] == "测试大雄"
        assert len(data["gadgets"]) == 5
        assert "deepseek_api_key" not in data

        # 记忆 CRUD
        r_add = client.post(
            "/api/memories",
            json={"content": "喜欢在晚上写代码", "category": "habit", "importance": 4},
        )
        assert r_add.status_code == 200
        mem_id = r_add.json()["memory"]["id"]

        r_list = client.get("/api/memories")
        assert r_list.status_code == 200
        assert any(m["id"] == mem_id for m in r_list.json()["memories"])

        r_del = client.delete(f"/api/memories/{mem_id}")
        assert r_del.status_code == 200

        # ASR 预留接口返回 501
        r_asr = client.post("/api/asr", content=b"fakeaudio")
        assert r_asr.status_code == 501


def test_websocket_chat_with_tool_call_and_emotion(tmp_path: Path):
    app = _make_test_app(tmp_path)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/chat") as ws:
            welcome = ws.receive_json()
            assert welcome["type"] == "welcome"

            ws.send_json({"type": "chat", "text": "提醒我1分钟后喝温水"})

            events = []
            while True:
                evt = ws.receive_json()
                events.append(evt)
                if evt["type"] == "turn_end":
                    break

            event_types = [e["type"] for e in events]
            assert "turn_start" in event_types
            assert "emotion" in event_types
            assert "gadget" in event_types
            assert "text_delta" in event_types
            assert "turn_end" in event_types

            emotions = [e["emotion"] for e in events if e["type"] == "emotion"]
            assert "pocket" in emotions
            assert "happy" in emotions

            full_text = "".join(e["text"] for e in events if e["type"] == "text_delta")
            assert full_text == "已经帮你定好喝水提醒啦！"

        # 验证提醒已写入 SQLite
        r_rem = client.get("/api/reminders")
        assert r_rem.status_code == 200
        reminders = r_rem.json()["reminders"]
        assert len(reminders) == 1
        assert reminders[0]["content"] == "喝温水"
