# 哆啦A梦 AI 伴侣 (doraemon-ai)

[![CI](https://github.com/pingwenchao/doraemon-ai/actions/workflows/ci.yml/badge.svg)](https://github.com/pingwenchao/doraemon-ai/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/pingwenchao/doraemon-ai?color=0096E6)](https://github.com/pingwenchao/doraemon-ai/releases)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-FFD23F)

从零自研的专属 **AI 哆啦A梦伴侣**——有性格、有记忆、会看屏幕、能掏出「四次元口袋」里的秘密道具帮你解决日常问题。

---

## 一、项目愿景

> **先造“灵魂”，再造“身体”。**

很多 DIY 机器人项目容易在早期陷入机械结构和接线调试中，很久听不到伙伴开口说一句话。本项目采用**前后端与硬件完全解耦**的架构设计：

1. 先用软件跑通 **大脑 + 长期记忆 + 语音互动 + 秘密道具工具链**（灵魂）；
2. 再升级 **桌面透明悬浮窗 + 3D / Live2D 形象 + 本地拟真语音**（虚拟躯体）；
3. 未来可将 **树莓派 / ESP32 实体机器猫** 作为新的终端接入同一个后端 WebSocket，实现 100% 灵魂无缝迁移。

---

## 二、核心特性 (v0.1 / Milestone 1)

- **多模型流式大脑 + 视觉自动路由**：统一兼容 **DeepSeek / Google Gemini / 本地 Ollama / 自定义 OpenAI 兼容接口**；支持在网页右侧设置面板热更新并安全写入 `.env`（接口绝不回传原始 API Key）。发送屏幕截图时，若当前模型不支持视觉（如 DeepSeek），会自动路由至已配置的 **Gemini** 视觉模型。
- **跨分片情绪解析 + 低延迟句级并行 TTS**：流式识别 `[happy]`、`[sigh]`、`[panic]`、`[pocket]`、`[dorayaki]`、`[thinking]`、`[shy]`、`[proud]` 等表情标签（绝不泄露半截 `[ha` 碎片，也不送进语音朗读），按中文标点及时切句并并行合成音频，实现“边生成边开口说话”与**随时打断**。
- **SQLite 长期记忆与伴侣状态机**：持久化心情、体力、亲密度、铜锣烧计数、对话历史、长期记忆（自动去重 + 中英文二元组零依赖检索）以及定时提醒；每轮对话后后台异步提炼值得长期记住的用户信息。
- **四次元口袋（5 件内置秘密道具）与主动提醒**：将 LLM Function Calling 包装成哆啦A梦风格道具；后台每 5 秒检查「定时铃铛」到点提醒，主动推送弹窗与铃声语音。
- **动态 SVG 哆啦A梦与透视眼镜**：鼠标瞳孔跟随、自然眨眼、8 种表情动画、Web Audio `AnalyserNode` 驱动嘴型随音量实时开合、无外部音频依赖合成「叮铃铃」铃铛声与咀嚼音效；支持浏览器原生语音输入（`zh-CN`）与一键屏幕截图（`getDisplayMedia`）。

---

## 三、系统架构

```mermaid
flowchart TB
    subgraph Client["表现层 (frontend/)"]
        UI["SVG 动态哆啦A梦\n瞳孔跟随 / 眨眼 / 8 种表情 / 口型同步"]
        AUDIO["Web Audio API\n流式播放 / 叮铃铃与咀嚼合成音效"]
        VISION["透视眼镜 (截屏/上传)\n& 浏览器语音输入 (Web Speech)"]
    end

    subgraph Server["服务层 (backend/main.py)"]
        API["REST API (/api/*)\n配置 / 记忆 / 提醒 / 历史 / ASR 预留"]
        WS["WebSocket (/ws/chat)\n双向实时流与任务打断控制"]
        SCHED["主动调度器\n每 5s 检查定时铃铛到期提醒"]
    end

    subgraph Brain["大脑编排层 (backend/brain/)"]
        AGENT["DoraemonAgent\n流式对话 + 工具调用循环 + 老鼠/铜锣烧彩蛋"]
        PERSONA["Persona Prompt\n性格 / 状态机 / 记忆上下文注入"]
        PARSER["StreamParser\n跨 chunk 情绪标签剥离 & 标点切句"]
        LLM["UnifiedLLMClient\nDeepSeek / Gemini / Ollama / Custom"]
    end

    subgraph Memory["长期记忆层 (backend/memory/)"]
        STORE["MemoryStore (SQLite WAL)\n状态 / 历史 / 记忆 / 提醒"]
        EXTRACTOR["MemoryExtractor\n异步提炼偏好 / 事实 / 计划"]
    end

    subgraph Pocket["四次元口袋 (backend/pocket/)"]
        REG["PocketRegistry\n标准 OpenAI Tool Schema"]
        GADGETS["时光日历 / 定时铃铛\n记忆面包(读写) / 任意门"]
    end

    subgraph Voice["语音层 (backend/voice/)"]
        TTS["可插拔 TTS\nEdge-TTS / CosyVoice / GPT-SoVITS / 静音"]
        ASR["ASR 预留接口 (/api/asr)\nSenseVoiceSmall 升级桩"]
    end

    UI <--> WS
    AUDIO <--> WS
    VISION --> WS
    Client <--> API
    SCHED --> STORE
    SCHED --> WS
    WS --> AGENT
    AGENT --> PERSONA
    AGENT --> LLM
    LLM --> PARSER
    PARSER --> WS
    PARSER --> TTS
    TTS --> WS
    AGENT --> REG
    REG --> GADGETS
    GADGETS --> STORE
    AGENT --> STORE
    AGENT --> EXTRACTOR
    EXTRACTOR --> STORE
    API --> ASR
```

---

## 四、项目目录结构

```text
doraemon-ai/
├── backend/
│   ├── main.py              # FastAPI 入口、REST/WebSocket 与主动提醒调度器
│   ├── config.py            # .env 配置管理与脱敏状态输出
│   ├── brain/
│   │   ├── persona.py       # 哆啦A梦人设、状态与记忆 Prompt 构建
│   │   ├── emotion.py       # 流式情绪标签解析与低延迟分句器
│   │   ├── llm.py           # 统一 OpenAI 兼容流式客户端与视觉自动路由
│   │   └── agent.py         # 核心 Agent 编排与句级并行 TTS 派发
│   ├── memory/
│   │   ├── store.py         # SQLite 状态、对话、记忆与提醒存储
│   │   └── extractor.py     # 后台异步记忆提炼器
│   ├── pocket/
│   │   ├── registry.py      # 四次元口袋工具注册表
│   │   └── gadgets.py       # 内置 5 件秘密道具实现
│   ├── voice/
│   │   ├── tts.py           # Edge-TTS / CosyVoice / GPT-SoVITS / 静音适配器
│   │   ├── asr.py           # 本地 SenseVoice (FunASR) 解析与推理适配器
│   │   ├── vad.py           # EnergyVAD / Silero VAD 端点检测
│   │   └── wake.py          # 唤醒词短语匹配 / openWakeWord 接口
│   └── hardware/
│       └── protocol.py      # 情绪->舵机/LED/表情映射与在线设备注册表
├── frontend/
│   ├── index.html           # 主界面、SVG 哆啦A梦与桌宠模式
│   ├── styles.css           # 蓝色主题、表情动画与透明桌宠样式
│   ├── avatar.js            # AvatarAdapter 引擎 (SVG / 3D / Live2D)
│   └── app.js               # WebSocket 客户端、口型同步、音效与控制台交互
├── desktop/                 # Electron 透明无边框桌面悬浮窗客户端 (#5)
├── hardware/                # 树莓派 Python 客户端、ESP32-S3 固件与 BOM (#7)
├── scripts/                 # RTX 4060 可选本地语音依赖安装脚本
├── tests/                   # 单元与集成测试套件
├── .github/
│   ├── ISSUE_TEMPLATE/      # Bug 与新秘密道具建议模板
│   └── workflows/ci.yml     # GitHub Actions CI（pytest + 冒烟 + JS/JSON 检查）
├── .env.example             # 环境变量配置模板
├── mcp_servers.example.json # 外部 MCP Server 配置模板
├── pyproject.toml           # 项目元数据与 pytest 配置
├── requirements.txt         # Python 依赖清单
├── start.ps1                # Windows 网页版一键启动脚本
├── start-desktop.ps1        # Windows 桌面悬浮窗启动脚本
├── LICENSE                  # MIT 开源协议
└── README.md
```

---

## 五、3 步快速启动

### 环境要求
- Windows 10/11（macOS / Linux 可直接用 `uvicorn` 启动）
- **Python 3.11 ~ 3.13**（推荐 3.12）
- Chrome 或 Edge 浏览器（用于原生 `zh-CN` 语音输入与屏幕共享截图）

### 步骤 1：安装依赖并启动

**Windows PowerShell 一键启动**（若已创建 `.venv`）：
```powershell
.\start.ps1
```

**首次拉取仓库的完整步骤**：
```powershell
git clone https://github.com/pingwenchao/doraemon-ai.git
cd doraemon-ai
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env
.\start.ps1
```
> 若本机同时装有多个 Python 版本，请明确使用 Python 3.12（例如 `py -3.12 -m venv .venv`）。

### 步骤 2：打开浏览器
访问：`http://127.0.0.1:8765`

### 步骤 3：配置大脑模型 API Key
- 点击页面右侧 **「大脑与声音」** 标签页；
- 填入 **DeepSeek** 或 **Gemini** API Key，或选择本地 **Ollama**；
- 点击 **「保存并写入 .env」** 即可立刻开聊！
- **小技巧**：如果平时用 DeepSeek 聊天、同时填入了 Gemini API Key，点击「透视眼镜」发截图时会自动切换到 Gemini 视觉模型看图，聊完再回到 DeepSeek。

---

## 六、内置秘密道具与隐藏彩蛋

| 道具图标与名称 | 工具 ID | 功能说明 | 示例说法 |
| :--- | :--- | :--- | :--- |
| 📅 **时光日历** | `get_current_time` | 查询当前日期、星期、时刻与时段 | “现在几点啦？” |
| ⏰ **定时铃铛** | `set_reminder` | 设定倒计时提醒，到点主动铃响 + 语音/弹窗提示 | “定一个 1 分钟后的提醒，叫我喝水” |
| 🍞 **记忆面包·写入** | `save_memory` | 显式将事实/喜好/计划写入 SQLite 长期记忆 | “帮我记住我不喜欢吃香菜” |
| 🔍 **记忆面包·回忆** | `search_memory` | 按关键词检索长期记忆（支持中英文混合召回） | “你还记得我喜欢吃什么吗？” |
| 🚪 **任意门** | `open_anywhere_door` | 生成可点击的安全 `http/https` 传送卡片 | “打开任意门去 GitHub” |

**隐藏互动彩蛋**：
- 点击 **「喂铜锣烧」** 或聊到“铜锣烧”：触发星星眼、开心弹跳、咀嚼音效，并恢复体力与心情；
- 输入 **“老鼠”** 或 `"mouse"`：立刻触发经典恐慌发抖 + 汗滴反应；
- 随时点击 **「打断」**：立即取消当前大模型流式生成与音频播放队列。

---

## 七、开发路线图 (Roadmap)

| 里程碑 | 目标与任务 | 状态 | 关联 Issue / Commit |
| :--- | :--- | :--- | :--- |
| **Milestone 1** | 软件版核心闭环（流式大脑 + 情绪标签 + 并行 TTS + SQLite 记忆 + 5 件道具 + SVG 动态前端） | ✅ 已完成 (v0.1) | [80ce72a](https://github.com/pingwenchao/doraemon-ai/commit/80ce72a) (Initial Commit) |
| **Milestone 2** | 接入本地 SenseVoice (FunASR) 语音识别与 Silero VAD 端点检测 | ✅ 已完成 (v0.2) | [#1](https://github.com/pingwenchao/doraemon-ai/issues/1) |
| **Milestone 2** | 接入本地 CosyVoice / GPT-SoVITS 低延迟流式语音合成 | ✅ 已完成 (v0.2) | [#2](https://github.com/pingwenchao/doraemon-ai/issues/2) |
| **Milestone 2** | 引入自定义离线语音唤醒词（openWakeWord：哆啦A梦） | ✅ 已完成 (v0.2) | [#8](https://github.com/pingwenchao/doraemon-ai/issues/8) |
| **Milestone 2** | 四次元口袋接入标准 MCP (Model Context Protocol) 生态 | ✅ 已完成 (v0.2) | [#3](https://github.com/pingwenchao/doraemon-ai/issues/3) |
| **Milestone 2** | 长期记忆升级：语义向量检索 / Mem0 与每日「观察日记」主动关怀 | ✅ 已完成 (v0.2) | [#4](https://github.com/pingwenchao/doraemon-ai/issues/4) |
| **Milestone 3** | 使用 Tauri / Electron 打包透明无边框桌面悬浮窗桌宠 | ✅ 已完成 (v1.0) | [#5](https://github.com/pingwenchao/doraemon-ai/issues/5) |
| **Milestone 3** | 形象引擎升级：支持 3D (Three.js/VRM/GLB) 与 Live2D 模型切换 | ✅ 已完成 (v1.0) | [#6](https://github.com/pingwenchao/doraemon-ai/issues/6) |
| **Milestone 4** | 树莓派 / ESP32 实体机器猫硬件客户端对接方案 | ✅ 已完成 (v1.0) | [#7](https://github.com/pingwenchao/doraemon-ai/issues/7) |

---

## 八、RTX 4060 (8GB) 本地进阶部署建议

在 8GB 显存的 RTX 4060 上，最稳妥且体验最好的组合是 **「云端强脑 + 本地低延迟语音」**：

| 方案 | 推荐组件 | 预计显存占用 | 说明 |
| :--- | :--- | :--- | :--- |
| **云端脑 + 本地语音（推荐）** | DeepSeek/Gemini + `SenseVoiceSmall` + `CosyVoice` / `GPT-SoVITS` | ~5～6 GB | 对话聪明、工具调用稳，同时语音延迟极低 |
| **全本地轻量脑** | Ollama `qwen2.5:7b`（`ollama pull qwen2.5:7b`）+ Edge-TTS | ~5 GB | 完全离线可聊，适合隐私场景或断网体验 |

- **本地 TTS 接入方式**：在 `http://127.0.0.1:9880` 启动 CosyVoice 或 GPT-SoVITS HTTP 服务后，在网页右侧「大脑与声音」切换对应引擎并填入参考音频/文本，点击 **「🩺 连通性检测」** 或 **「🔊 测试试听」** 即可验证。
- **本地 ASR / 唤醒词可选依赖安装**：运行 `.\scripts\install_gpu_voice.ps1`（将下载 PyTorch CUDA、FunASR `SenseVoiceSmall` 与 `openWakeWord`，约 3~5 GB）；未安装时默认自动使用浏览器原生语音识别与零依赖能量 VAD。
- **四次元口袋 MCP 扩展**：复制 [mcp_servers.example.json](mcp_servers.example.json) 为 `mcp_servers.json`，将所需服务 `enabled` 设为 `true`，点击右侧「四次元口袋」→「重新加载 MCP」即可自动挂载工具（含高风险操作弹窗二次确认保护）。
- **观察日记与主动关怀**：可在「状态与记忆」面板使用语义搜索回忆记忆、点击「生成今日日记」；在「大脑与声音」配置免打扰时段（默认 `23:30`~`08:00`）与冷却时间。
- **桌面透明悬浮窗（Electron）**：在 `desktop/` 目录运行 `npm install` 后执行根目录 `.\start-desktop.ps1`，即可启动右下角透明置顶、点击穿透、带系统托盘和 `Ctrl+Shift+D` 快捷键的桌面哆啦A梦，详情见 [desktop/README.md](desktop/README.md)。
- **形象引擎切换（SVG / 3D / Live2D）**：舞台右上角一键切换；`3D` 模式支持 Three.js 实时球体哆啦A梦、外部 `.glb`/`.vrm` 模型 URL，并在离线环境自动使用零依赖 2.5D 球体着色 Canvas 渲染；`Live2D` 模式预留 `model3.json` 入口并平滑回退 SVG。
- **实体机器猫对接（树莓派 / ESP32-S3）**：统一通过 `/ws/device` 接入并共享同一份记忆与提醒（支持可选 `DEVICE_AUTH_TOKEN` 鉴权）；可在 PC 先跑 `python hardware/raspberry_pi/client.py --simulate` 体验舵机/LED 动作帧，完整 BOM 与接线见 [hardware/README.md](hardware/README.md)。

---

## 九、开发、测试与 WebSocket 协议

### 运行自动化测试
```powershell
.\.venv\Scripts\pytest.exe -v
```
当前测试覆盖：跨分片情绪标签解析与切句、SenseVoice 富文本情绪解析、EnergyVAD/Silero 端点检测、唤醒词短语匹配、CosyVoice/GPT-SoVITS 流式适配与健康检查、MCP `stdio` 子进程端到端注册与高风险工具二次确认流、语义同义词记忆召回、观察日记与免打扰时段逻辑、跨端硬件协议鉴权/舵机映射/树莓派模拟客户端、REST 接口以及 WebSocket 流式工具调用全链路（**29/29 通过**）。

### WebSocket `/ws/chat` 事件协议简表

| 方向 | `type` | 说明 |
| :--- | :--- | :--- |
| Client → Server | `chat` | 发送文本（及可选 `image_base64`、`provider`、`model`） |
| Client → Server | `interrupt` | 立即打断当前生成与 TTS 合成任务 |
| Client → Server | `feed_dorayaki` | 投喂铜锣烧触发状态更新与专属语音 |
| Server → Client | `turn_start` / `turn_end` | 标记轮次开始与结束（含最新状态 `state`） |
| Server → Client | `emotion` | 情绪变化事件（驱动 SVG 表情与铃铛动画） |
| Server → Client | `text_delta` | 已剥离标签的流式文本增量 |
| Server → Client | `gadget` | 秘密道具调用结果（含可选 `ui_card`） |
| Server → Client | `audio_chunk` | 句级 TTS 音频（Base64 + `mime` + `seq`） |
| Server → Client | `proactive` | 定时铃铛到期主动推送提醒 |

---

## 十、开源借鉴与致谢

本项目在架构与设计思路上借鉴了以下优秀开源社区项目：

- [Open-LLM-VTuber](https://github.com/Open-LLM-VTuber/Open-LLM-VTuber) — 情绪标签驱动表情、随时打断交互与桌宠理念
- [Project AIRI](https://github.com/moeru-ai/airi) — Live2D / 3D VRM 虚拟伴侣与跨端桌面壳思路
- [Pipecat](https://github.com/pipecat-ai/pipecat) — 实时流式语音管线框架设计
- [Mem0](https://github.com/mem0ai/mem0) / [Letta](https://github.com/letta-ai/letta) — 长期记忆提炼与分层存储理念
- [SenseVoice (FunASR)](https://github.com/FunAudioLLM/SenseVoice) — 多语言极速语音理解与情绪识别
- [CosyVoice](https://github.com/FunAudioLLM/CosyVoice) / [GPT-SoVITS](https://github.com/RVC-Boss/GPT-SoVITS) — 中文低延迟语音合成与音色定制

---

## 十一、免责声明与开源协议

- 本项目为非官方的开源粉丝学习项目，与哆啦A梦官方版权方（藤子・F・不二雄制作公司、小学馆等）无任何隶属或授权关系。
- 如使用角色配音样本进行个人语音合成微调，请严格仅限个人私下娱乐与技术学习使用，切勿公开分发或用于任何商业用途。
- 代码基于 [MIT License](LICENSE) 开源。
