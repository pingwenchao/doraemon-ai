# 实体哆啦A梦硬件对接与物料清单 (Milestone 4 / Issue `#7`)

> **灵魂与躯体解耦**：所有硬件终端均通过统一的 WebSocket 协议 **`/ws/device`** 连接同一个 FastAPI 后端大脑，与桌面悬浮窗 / 网页端**共享同一份 SQLite 长期记忆、伴侣状态与定时铃铛提醒**。

---

## 一、跨端协议 `/ws/device` 规范

- **连接地址**：`ws://<后端主机IP>:8765/ws/device?token=<DEVICE_AUTH_TOKEN>`
  - 若后端 `.env` 中 `DEVICE_AUTH_TOKEN` 留空，则免鉴权；局域网/公网部署时强烈建议设置强随机 Token。
  - 也支持 HTTP 请求头 `Authorization: Bearer <token>`。
- **鉴权失败**：服务端立即关闭连接，返回状态码 `4401 (Unauthorized)`。
- **核心消息帧**：
  - 设备 → 后端：`register`（上报 `device_id`、`device_type`、`name`、`capabilities`）、`heartbeat`、`chat`、`feed_dorayaki`、`interrupt`
  - 后端 → 设备：`welcome`、`registered`、`heartbeat_ack`、`emotion`、`text_delta`、`audio_chunk`、`proactive`、`hardware_action`（含 `servo` 角度、`led_rgb` 与 `face_id`）

---

## 二、方案 A：ESP32-S3 轻量版物料清单（预算约 ¥120～¥180）

| 器件 | 推荐型号 | 数量 | 参考单价 | 作用 |
| :--- | :--- | :---: | :---: | :--- |
| 主控板 | ESP32-S3-DevKitC / N16R8 | 1 | ¥35 | Wi-Fi + WebSocket + I2S 音频 |
| 麦克风 | INMP441 I2S 数字麦 | 1 | ¥10 | 拾音 |
| 功放 + 喇叭 | MAX98357A + 4Ω 3W 小喇叭 | 1 | ¥18 | 播放回复与铃铛声 |
| 表情屏 | 0.96" / 1.3" OLED (SSD1306 I2C) | 1 | ¥15 | 显示 9 种眼睛表情 |
| 舵机（可选） | SG90 9g 微型舵机 | 1 | ¥8 | 摇头/点头 |
| 外壳 | 哆啦A梦大号空心存钱罐改造 | 1 | ¥30 | 低成本外观 |

固件模板见：[esp32_s3/doraemon_esp32s3.ino](esp32_s3/doraemon_esp32s3.ino)。

---

## 三、方案 B：树莓派 4/5 完整版物料清单（预算约 ¥550～¥800）

| 器件 | 推荐型号 | 数量 | 参考单价 | 作用 |
| :--- | :--- | :---: | :---: | :--- |
| 主控板 | Raspberry Pi 4B (4GB) 或 Pi 5 | 1 | ¥420 | 完整 Linux / 视觉 / 多舵机 |
| 摄像头 | CSI / USB 广角摄像头 | 1 | ¥60 | 视觉识别桌前物品与表情 |
| 麦克风扬声器 | USB 会议全向麦喇叭一体机 | 1 | ¥120 | 自带回声消除（强烈推荐） |
| 舵机 × 4 | MG90S 金属齿轮舵机 | 4 | ¥60 | 头部 yaw/pitch + 双手挥舞 |
| 供电 | 5V 3A/5A Type-C 电源 + 舵机独立供电 | 1 | ¥50 | 防止舵机电流拉低重启 |

### 树莓派 GPIO 默认映射
- `GPIO 17`：头部水平旋转 (`head_yaw`)
- `GPIO 27`：头部俯仰 (`head_pitch`)
- `GPIO 22`：左手挥动 (`left_arm`)
- `GPIO 23`：右手掏口袋/挥动 (`right_arm`)

### 在 PC 上先用模拟模式联调树莓派客户端

```powershell
python hardware/raspberry_pi/client.py --url ws://127.0.0.1:8765/ws/device --simulate
```

若设置了 `DEVICE_AUTH_TOKEN`，追加 `--token 你的Token`。
