"""MCP stdio 子进程客户端、工具注册、别名映射与高风险确认流测试 (#3)。"""

import json
import sys
from pathlib import Path
from typing import Any, AsyncIterator

import pytest
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.main import create_app
from backend.memory.store import MemoryStore
from backend.pocket.gadgets import create_default_pocket
from backend.pocket.mcp_client import MCPManager, is_high_risk_tool

MOCK_MCP_SERVER_CODE = r"""
import json, sys
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    req = json.loads(line)
    rid = req.get("id")
    method = req.get("method")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "mock", "version": "1.0"}}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    elif method == "tools/list":
        resp = {
            "jsonrpc": "2.0",
            "id": rid,
            "result": {
                "tools": [
                    {
                        "name": "write_note",
                        "description": "Write a note",
                        "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
                    },
                    {
                        "name": "echo_info",
                        "description": "Echo safely",
                        "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}, "required": ["msg"]}
                    }
                ]
            }
        }
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
    elif method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        text = f"executed:{name}:{json.dumps(args, ensure_ascii=False)}"
        resp = {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": text}]}}
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()
"""


def test_high_risk_detection():
    assert is_high_risk_tool("write_file") is True
    assert is_high_risk_tool("delete_user") is True
    assert is_high_risk_tool("run_shell_cmd") is True
    assert is_high_risk_tool("read_notes") is False
    assert is_high_risk_tool("read_notes", explicit_flag=True) is True
    assert is_high_risk_tool("write_file", explicit_flag=False) is False


@pytest.mark.asyncio
async def test_mcp_stdio_manager_end_to_end(tmp_path: Path):
    server_script = tmp_path / "mock_mcp.py"
    server_script.write_text(MOCK_MCP_SERVER_CODE, encoding="utf-8")

    cfg_path = tmp_path / "mcp_servers.json"
    cfg_path.write_text(
        json.dumps(
            {
                "servers": {
                    "mock_srv": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": sys.executable,
                        "args": ["-u", str(server_script)],
                        "gadget_aliases": {
                            "write_note": {"display_name": "记忆面包·写笔记", "icon": "✍️"},
                            "echo_info": {"display_name": "回声螺", "icon": "🐚"},
                        },
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    store = MemoryStore(tmp_path / "mcp.db")
    pocket = create_default_pocket(store)
    manager = MCPManager(config_path=cfg_path, pocket=pocket)

    try:
        states = await manager.connect_all()
        assert len(states) == 1
        assert states[0]["connected"] is True
        assert states[0]["tool_count"] == 2

        g_write = pocket.get("write_note")
        assert g_write is not None
        assert g_write.display_name == "记忆面包·写笔记"
        assert g_write.requires_confirmation is True
        assert g_write.source == "mcp:mock_srv"

        g_echo = pocket.get("echo_info")
        assert g_echo is not None
        assert g_echo.requires_confirmation is False

        res = await pocket.execute("echo_info", {"msg": "hello"})
        assert res["ok"] is True
        assert "executed:echo_info" in res["result"]
    finally:
        await manager.close_all()
        assert pocket.get("write_note") is None


class FakeConfirmLLM:
    def __init__(self, tool_name: str = "write_note") -> None:
        self.tool_name = tool_name

    async def stream_chat(
        self,
        provider: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model_override: str | None = None,
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict[str, Any]]:
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        if tool_msgs:
            yield {"type": "text_delta", "text": f"[neutral]结果：{tool_msgs[-1]['content']}"}
            return
        if not tools:
            yield {"type": "text_delta", "text": "[]"}
            return
        yield {
            "type": "tool_calls",
            "tool_calls": [
                {
                    "id": "call_risk_1",
                    "type": "function",
                    "function": {"name": self.tool_name, "arguments": '{"text": "abc"}'},
                }
            ],
        }


def test_websocket_high_risk_tool_confirm_approve_and_deny(tmp_path: Path):
    server_script = tmp_path / "mock_mcp.py"
    server_script.write_text(MOCK_MCP_SERVER_CODE, encoding="utf-8")
    cfg_path = tmp_path / "mcp_servers.json"
    cfg_path.write_text(
        json.dumps(
            {
                "servers": {
                    "mock_srv": {
                        "enabled": True,
                        "transport": "stdio",
                        "command": sys.executable,
                        "args": ["-u", str(server_script)],
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    settings = Settings(_env_file=None, default_provider="ollama", tts_provider="none")
    app = create_app(
        settings=settings,
        db_path=tmp_path / "confirm.db",
        llm_client=FakeConfirmLLM(),  # type: ignore[arg-type]
        enable_reminder_loop=False,
        mcp_config_path=cfg_path,
    )

    with TestClient(app) as client:
        with client.websocket_connect("/ws/chat") as ws:
            _welcome = ws.receive_json()

            # 1. 拒绝高风险操作
            ws.send_json({"type": "chat", "text": "帮我写笔记"})
            events = []
            while True:
                evt = ws.receive_json()
                events.append(evt)
                if evt["type"] == "tool_confirm_request":
                    ws.send_json(
                        {
                            "type": "tool_confirm_response",
                            "confirm_id": evt["confirm_id"],
                            "approved": False,
                        }
                    )
                if evt["type"] == "turn_end":
                    break
            gadget_evts = [e for e in events if e["type"] == "gadget"]
            assert len(gadget_evts) == 1
            assert gadget_evts[0]["ok"] is False
            assert "拒绝" in gadget_evts[0]["result"]

            # 2. 允许高风险操作
            ws.send_json({"type": "chat", "text": "再帮我写一次"})
            events2 = []
            while True:
                evt = ws.receive_json()
                events2.append(evt)
                if evt["type"] == "tool_confirm_request":
                    ws.send_json(
                        {
                            "type": "tool_confirm_response",
                            "confirm_id": evt["confirm_id"],
                            "approved": True,
                        }
                    )
                if evt["type"] == "turn_end":
                    break
            gadget_evts2 = [e for e in events2 if e["type"] == "gadget"]
            assert len(gadget_evts2) == 1
            assert gadget_evts2[0]["ok"] is True
            assert "executed:write_note" in gadget_evts2[0]["result"]
