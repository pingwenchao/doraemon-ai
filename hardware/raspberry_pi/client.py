"""树莓派 / 任意电脑模拟端 哆啦A梦实体机器人 WebSocket 客户端 (#7)。

用法示例：
  python hardware/raspberry_pi/client.py --url ws://127.0.0.1:8765/ws/device --token YOUR_TOKEN --simulate
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any


class ServoController:
    """舵机与 LED 控制器：在树莓派上可选接入 gpiozero，在 PC 上自动打印模拟动作。"""

    def __init__(self, simulate: bool = True) -> None:
        self.simulate = simulate
        self._servos: dict[str, Any] = {}
        if not simulate:
            try:
                from gpiozero import AngularServo  # type: ignore[import-not-found]

                self._servos = {
                    "head_yaw": AngularServo(17, min_angle=-45, max_angle=45),
                    "head_pitch": AngularServo(27, min_angle=-30, max_angle=30),
                    "left_arm": AngularServo(22, min_angle=-45, max_angle=90),
                    "right_arm": AngularServo(23, min_angle=-45, max_angle=90),
                }
            except Exception as exc:
                print(f"[硬件] 未检测到 gpiozero 或树莓派 GPIO，自动切换模拟模式: {exc}")
                self.simulate = True

    def apply_action(self, action_msg: dict[str, Any]) -> dict[str, Any]:
        servo = action_msg.get("servo") or {}
        led = action_msg.get("led_rgb") or [0, 150, 230]
        face_id = action_msg.get("face_id", "normal")
        emotion = action_msg.get("emotion", "neutral")

        if self.simulate:
            print(
                f"[动作模拟] 表情={emotion}({face_id}) | "
                f"头(yaw={servo.get('head_yaw', 0)}°, pitch={servo.get('head_pitch', 0)}°) | "
                f"手(L={servo.get('left_arm', 0)}°, R={servo.get('right_arm', 0)}°) | "
                f"LED=RGB{tuple(led)}"
            )
        else:
            for key, s_obj in self._servos.items():
                if key in servo:
                    try:
                        s_obj.angle = max(s_obj.min_angle, min(s_obj.max_angle, float(servo[key])))
                    except Exception:
                        pass
        return {"emotion": emotion, "face_id": face_id, "servo": servo, "led_rgb": led}


def _play_audio_bytes(audio_b64: str, mime: str) -> None:
    if not audio_b64:
        return
    player = shutil.which("ffplay") or shutil.which("aplay")
    if not player:
        return
    suffix = ".mp3" if "mpeg" in mime else ".wav"
    try:
        raw = base64.b64decode(audio_b64)
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw)
            tmp_path = tmp.name
        if "ffplay" in player:
            subprocess.Popen(
                [player, "-nodisp", "-autoexit", "-loglevel", "quiet", tmp_path]
            )
        else:
            subprocess.Popen([player, "-q", tmp_path])
    except Exception:
        pass


async def run_client(
    ws_url: str,
    token: str,
    device_id: str,
    name: str,
    simulate: bool,
) -> None:
    import websockets  # type: ignore[import-not-found]

    full_url = f"{ws_url}?token={token}" if token else ws_url
    ctrl = ServoController(simulate=simulate)

    print(f"[连接] 正在连接哆啦A梦大脑: {ws_url}")
    async with websockets.connect(full_url) as ws:
        welcome = json.loads(await ws.recv())
        print(f"[连接成功] 协议={welcome.get('protocol')}")

        await ws.send(
            json.dumps(
                {
                    "type": "register",
                    "device_id": device_id,
                    "device_type": "raspberry_pi",
                    "name": name,
                    "capabilities": ["audio_out", "servo", "led_rgb", "oled_face"],
                },
                ensure_ascii=False,
            )
        )

        async def heartbeat_loop() -> None:
            while True:
                await asyncio.sleep(20)
                await ws.send(json.dumps({"type": "heartbeat"}))

        async def recv_loop() -> None:
            async for raw in ws:
                msg = json.loads(raw)
                mtype = msg.get("type")
                if mtype == "registered":
                    print(f"[已注册] {msg['device']['name']} ({msg['device']['device_id']})")
                elif mtype == "text_delta":
                    print(msg.get("text", ""), end="", flush=True)
                elif mtype == "turn_end":
                    print()
                elif mtype == "hardware_action":
                    ctrl.apply_action(msg)
                elif mtype == "audio_chunk":
                    _play_audio_bytes(msg.get("audio_base64", ""), msg.get("mime", "audio/mpeg"))
                elif mtype == "proactive":
                    print(f"\n[主动提醒] {msg.get('text')}")
                    if msg.get("hardware_action"):
                        ctrl.apply_action(msg["hardware_action"])

        async def input_loop() -> None:
            loop = asyncio.get_running_loop()
            print("输入消息按回车发送给哆啦A梦（输入 quit 退出，输入 dorayaki 喂铜锣烧）：")
            while True:
                text = await loop.run_in_executor(None, input, "> ")
                clean = text.strip()
                if not clean:
                    continue
                if clean.lower() == "quit":
                    await ws.close()
                    return
                if clean.lower() == "dorayaki":
                    await ws.send(json.dumps({"type": "feed_dorayaki"}))
                else:
                    await ws.send(json.dumps({"type": "chat", "text": clean}, ensure_ascii=False))

        hb_task = asyncio.create_task(heartbeat_loop())
        recv_task = asyncio.create_task(recv_loop())
        in_task = asyncio.create_task(input_loop())

        done, pending = await asyncio.wait(
            {hb_task, recv_task, in_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description="哆啦A梦树莓派实体客户端")
    parser.add_argument("--url", default="ws://127.0.0.1:8765/ws/device")
    parser.add_argument("--token", default="")
    parser.add_argument("--device-id", default="dora_pi_01")
    parser.add_argument("--name", default="书桌树莓派哆啦A梦")
    parser.add_argument("--simulate", action="store_true", help="使用模拟舵机模式")
    args = parser.parse_args()
    asyncio.run(
        run_client(
            ws_url=args.url,
            token=args.token,
            device_id=args.device_id,
            name=args.name,
            simulate=args.simulate,
        )
    )


if __name__ == "__main__":
    main()
