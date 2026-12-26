"""跨端硬件设备协议：情绪 -> 舵机/LED/OLED 表情映射与在线设备注册表。"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


# 覆盖 backend.brain.emotion.VALID_EMOTIONS 全部 9 种情绪的实体硬件动作映射
# 舵机角度单位为度（中位 0；左/右/上/下相对偏移）；led_rgb 为 [R, G, B]
EMOTION_TO_SERVO: dict[str, dict[str, Any]] = {
    "neutral": {
        "head_yaw": 0,
        "head_pitch": 0,
        "left_arm": 0,
        "right_arm": 0,
        "led_rgb": [0, 150, 230],
        "face_id": "normal",
    },
    "happy": {
        "head_yaw": 10,
        "head_pitch": 8,
        "left_arm": 45,
        "right_arm": 45,
        "led_rgb": [255, 210, 63],
        "face_id": "happy",
    },
    "sigh": {
        "head_yaw": -8,
        "head_pitch": -12,
        "left_arm": -15,
        "right_arm": -15,
        "led_rgb": [100, 149, 237],
        "face_id": "sigh",
    },
    "panic": {
        "head_yaw": 25,
        "head_pitch": -5,
        "left_arm": 70,
        "right_arm": 70,
        "led_rgb": [230, 57, 70],
        "face_id": "panic",
    },
    "pocket": {
        "head_yaw": 0,
        "head_pitch": 5,
        "left_arm": 10,
        "right_arm": 55,
        "led_rgb": [255, 224, 102],
        "face_id": "pocket",
    },
    "dorayaki": {
        "head_yaw": 12,
        "head_pitch": 10,
        "left_arm": 60,
        "right_arm": 60,
        "led_rgb": [255, 165, 0],
        "face_id": "star",
    },
    "thinking": {
        "head_yaw": -12,
        "head_pitch": 10,
        "left_arm": 0,
        "right_arm": 25,
        "led_rgb": [56, 189, 248],
        "face_id": "thinking",
    },
    "shy": {
        "head_yaw": 15,
        "head_pitch": -6,
        "left_arm": 20,
        "right_arm": 20,
        "led_rgb": [255, 143, 163],
        "face_id": "shy",
    },
    "proud": {
        "head_yaw": 0,
        "head_pitch": 12,
        "left_arm": 30,
        "right_arm": 50,
        "led_rgb": [34, 197, 94],
        "face_id": "proud",
    },
}


def emotion_to_hardware_action(
    emotion: str, action: str | None = None
) -> dict[str, Any]:
    key = (emotion or "neutral").strip().lower()
    spec = EMOTION_TO_SERVO.get(key, EMOTION_TO_SERVO["neutral"])
    return {
        "type": "hardware_action",
        "emotion": key if key in EMOTION_TO_SERVO else "neutral",
        "action": action or key,
        "servo": {
            "head_yaw": spec["head_yaw"],
            "head_pitch": spec["head_pitch"],
            "left_arm": spec["left_arm"],
            "right_arm": spec["right_arm"],
        },
        "led_rgb": list(spec["led_rgb"]),
        "face_id": spec["face_id"],
    }


class DeviceRegistry:
    """管理当前连接的桌面端 / 树莓派 / ESP32 实体机器人设备。"""

    def __init__(self) -> None:
        self._devices: dict[str, dict[str, Any]] = {}

    def register(
        self,
        device_id: str,
        device_type: str = "unknown",
        name: str = "未命名设备",
        capabilities: list[str] | None = None,
    ) -> dict[str, Any]:
        did = device_id.strip()
        now = _now_iso()
        info = {
            "device_id": did,
            "device_type": (device_type or "unknown").strip(),
            "name": (name or did).strip(),
            "capabilities": list(capabilities or []),
            "connected_at": now,
            "last_heartbeat": now,
            "online": True,
        }
        self._devices[did] = info
        return dict(info)

    def heartbeat(self, device_id: str) -> dict[str, Any] | None:
        entry = self._devices.get(device_id)
        if entry is None:
            return None
        entry["last_heartbeat"] = _now_iso()
        entry["online"] = True
        return dict(entry)

    def unregister(self, device_id: str) -> bool:
        return self._devices.pop(device_id, None) is not None

    def list_devices(self) -> list[dict[str, Any]]:
        return [dict(v) for v in self._devices.values()]

    def online_count(self) -> int:
        return sum(1 for v in self._devices.values() if v.get("online"))
