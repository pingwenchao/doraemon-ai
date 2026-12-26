"""跨端硬件协议、鉴权、舵机动作映射、健康检查与形象配置测试 (#6, #7)。"""

import importlib.util
from pathlib import Path
from typing import Any, AsyncIterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.brain.emotion import VALID_EMOTIONS
from backend.config import Settings
from backend.hardware.protocol import (
    DeviceRegistry,
    EMOTION_TO_SERVO,
    emotion_to_hardware_action,
)
from backend.main import create_app


class FakeHardwareLLM:
    async def stream_chat(
        self,
        provider: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model_override: str | None = None,
        temperature: float = 0.8,
        max_tokens: int = 1024,
    ) -> AsyncIterator[dict[str, Any]]:
        if not tools:
            yield {"type": "text_delta", "text": "[]"}
            return
        yield {"type": "text_delta", "text": "[happy]你好呀，书桌上的大雄！"}


def test_emotion_to_servo_covers_all_emotions():
    assert set(EMOTION_TO_SERVO.keys()) == set(VALID_EMOTIONS)
    action = emotion_to_hardware_action("panic")
    assert action["type"] == "hardware_action"
    assert action["face_id"] == "panic"
    assert "head_yaw" in action["servo"]
    assert len(action["led_rgb"]) == 3


def test_device_registry_lifecycle():
    reg = DeviceRegistry()
    info = reg.register("pi_01", "raspberry_pi", "客厅机器猫", ["servo", "audio_out"])
    assert info["online"] is True
    assert reg.online_count() == 1
    assert reg.heartbeat("pi_01") is not None
    assert reg.heartbeat("missing") is None
    assert len(reg.list_devices()) == 1
    assert reg.unregister("pi_01") is True
    assert reg.online_count() == 0


def test_hardware_ws_auth_and_shared_memory(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        default_provider="ollama",
        tts_provider="none",
        device_auth_token="secret-dora-token",
    )
    app = create_app(
        settings=settings,
        db_path=tmp_path / "hw.db",
        llm_client=FakeHardwareLLM(),  # type: ignore[arg-type]
        enable_reminder_loop=False,
    )
    with TestClient(app) as client:
        # 健康检查
        r_health = client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["ok"] is True

        # 错误 Token 拒绝连接
        with pytest.raises(WebSocketDisconnect) as exc_info:
            with client.websocket_connect("/ws/device?token=wrong"):
                pass
        assert exc_info.value.code == 4401

        # 正确 Token 连接并交互
        with client.websocket_connect("/ws/device?token=secret-dora-token") as ws:
            welcome = ws.receive_json()
            assert welcome["protocol"] == "doraemon-device-v1"

            ws.send_json(
                {
                    "type": "register",
                    "device_id": "dora_pi_test",
                    "device_type": "raspberry_pi",
                    "name": "测试树莓派",
                    "capabilities": ["servo", "led_rgb"],
                }
            )
            reg_ack = ws.receive_json()
            assert reg_ack["type"] == "registered"

            r_devs = client.get("/api/devices")
            assert r_devs.status_code == 200
            assert r_devs.json()["online_count"] == 1
            assert r_devs.json()["auth_enabled"] is True

            ws.send_json({"type": "heartbeat"})
            hb = ws.receive_json()
            assert hb["type"] == "heartbeat_ack"

            ws.send_json({"type": "chat", "text": "打个招呼"})
            events = []
            while True:
                evt = ws.receive_json()
                events.append(evt)
                if evt["type"] == "turn_end":
                    break
            hw_events = [e for e in events if e["type"] == "hardware_action"]
            assert len(hw_events) >= 1
            assert hw_events[0]["emotion"] == "happy"

        # 断开后自动注销
        assert client.get("/api/devices").json()["online_count"] == 0


def test_avatar_config_and_secret_masking(tmp_path: Path):
    settings = Settings(_env_file=None, default_provider="ollama", tts_provider="none")
    app = create_app(
        settings=settings,
        db_path=tmp_path / "avatar_cfg.db",
        enable_reminder_loop=False,
    )
    with TestClient(app) as client:
        r_upd = client.post(
            "/api/config",
            json={
                "avatar_mode": "3d",
                "avatar_model_url": "https://example.com/dora.glb",
                "device_auth_token": "tok123",
                "persist_env": False,
            },
        )
        assert r_upd.status_code == 200
        body = r_upd.json()
        assert body["avatar"]["mode"] == "3d"
        assert body["avatar"]["model_url"] == "https://example.com/dora.glb"
        assert body["device_auth_enabled"] is True
        assert "device_auth_token" not in body


def test_pi_servo_controller_simulate():
    client_path = (
        Path(__file__).resolve().parent.parent
        / "hardware"
        / "raspberry_pi"
        / "client.py"
    )
    spec = importlib.util.spec_from_file_location("pi_client", client_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ctrl = mod.ServoController(simulate=True)
    res = ctrl.apply_action(emotion_to_hardware_action("dorayaki"))
    assert res["face_id"] == "star"
    assert res["emotion"] == "dorayaki"
