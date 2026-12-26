"""FastAPI 主入口：REST 管理接口、WebSocket 实时流式对话、主动关怀与定时铃铛调度器、MCP 挂载。"""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.brain.agent import DoraemonAgent
from backend.brain.llm import UnifiedLLMClient
from backend.brain.proactive import ProactiveCareManager
from backend.config import (
    BASE_DIR,
    DB_PATH,
    Settings,
    get_safe_status,
    load_settings,
    update_runtime_config,
)
from backend.hardware.protocol import DeviceRegistry, emotion_to_hardware_action
from backend.memory.extractor import MemoryExtractor
from backend.memory.store import MemoryStore
from backend.pocket.gadgets import create_default_pocket
from backend.pocket.mcp_client import MCPManager
from backend.pocket.registry import PocketRegistry
from backend.voice.asr import BaseASRProvider, create_asr_provider
from backend.voice.wake import WakeWordEngine

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

FRONTEND_DIR = BASE_DIR / "frontend"


class MemoryCreateRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=500)
    category: str = Field(default="fact", max_length=32)
    importance: int = Field(default=3, ge=1, le=5)


class DiaryGenerateRequest(BaseModel):
    date: str | None = None


class TTSTestRequest(BaseModel):
    text: str = Field(
        default="你好呀！我是来自 22 世纪的哆啦A梦，随时准备掏出秘密道具帮你忙。",
        max_length=200,
    )


class ConfigUpdateRequest(BaseModel):
    default_provider: str | None = None
    deepseek_api_key: str | None = None
    deepseek_base_url: str | None = None
    deepseek_model: str | None = None
    gemini_api_key: str | None = None
    gemini_base_url: str | None = None
    gemini_model: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    custom_api_key: str | None = None
    custom_base_url: str | None = None
    custom_model: str | None = None
    custom_supports_vision: bool | None = None
    tts_provider: str | None = None
    edge_tts_voice: str | None = None
    edge_tts_rate: str | None = None
    edge_tts_pitch: str | None = None
    cosyvoice_url: str | None = None
    cosyvoice_mode: str | None = None
    cosyvoice_prompt_audio: str | None = None
    cosyvoice_prompt_text: str | None = None
    cosyvoice_stream: bool | None = None
    gptsovits_url: str | None = None
    gptsovits_ref_audio: str | None = None
    gptsovits_prompt_text: str | None = None
    gptsovits_prompt_lang: str | None = None
    gptsovits_text_lang: str | None = None
    asr_provider: str | None = None
    sensevoice_model: str | None = None
    sensevoice_device: str | None = None
    vad_enabled: bool | None = None
    vad_threshold: float | None = None
    vad_silence_ms: int | None = None
    wake_word_enabled: bool | None = None
    wake_word_engine: str | None = None
    wake_word_phrases: str | None = None
    wake_word_model_path: str | None = None
    wake_word_threshold: float | None = None
    mcp_config_path: str | None = None
    memory_backend: str | None = None
    proactive_care_enabled: bool | None = None
    proactive_cooldown_minutes: int | None = None
    dnd_start: str | None = None
    dnd_end: str | None = None
    avatar_mode: str | None = None
    avatar_model_url: str | None = None
    device_auth_token: str | None = None
    user_nickname: str | None = None
    persist_env: bool = True


def _is_token_authorized(
    settings: Settings, query_token: str | None, auth_header: str | None
) -> bool:
    expected = settings.device_auth_token.strip()
    if not expected:
        return True
    if query_token and query_token.strip() == expected:
        return True
    if auth_header:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip() == expected:
            return True
    return False


class AppState:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        pocket: PocketRegistry,
        mcp_manager: MCPManager,
        llm_client: UnifiedLLMClient,
        agent: DoraemonAgent,
        proactive: ProactiveCareManager,
        asr_provider: BaseASRProvider,
        wake_engine: WakeWordEngine,
        device_registry: DeviceRegistry,
    ) -> None:
        self.settings = settings
        self.store = store
        self.pocket = pocket
        self.mcp_manager = mcp_manager
        self.llm_client = llm_client
        self.agent = agent
        self.proactive = proactive
        self.asr_provider = asr_provider
        self.wake_engine = wake_engine
        self.device_registry = device_registry
        self.clients: set[WebSocket] = set()
        self.client_locks: dict[WebSocket, asyncio.Lock] = {}

    async def send_json(self, ws: WebSocket, payload: dict[str, Any]) -> None:
        lock = self.client_locks.setdefault(ws, asyncio.Lock())
        async with lock:
            await ws.send_json(payload)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await self.send_json(ws, payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)
            self.client_locks.pop(ws, None)


def _resolve_mcp_path(raw_path: str) -> Path:
    p = Path(raw_path or "mcp_servers.json")
    return p if p.is_absolute() else (BASE_DIR / p)


def create_app(
    *,
    settings: Settings | None = None,
    db_path: Path | None = None,
    llm_client: UnifiedLLMClient | None = None,
    enable_reminder_loop: bool = True,
    mcp_config_path: Path | None = None,
) -> FastAPI:
    cfg = settings or load_settings()
    store = MemoryStore(db_path or DB_PATH)
    pocket = create_default_pocket(store)
    mcp_path = mcp_config_path or _resolve_mcp_path(cfg.mcp_config_path)
    mcp_manager = MCPManager(config_path=mcp_path, pocket=pocket)
    llm = llm_client or UnifiedLLMClient(cfg)
    extractor = MemoryExtractor(cfg, store, llm)
    agent = DoraemonAgent(
        settings=cfg,
        store=store,
        pocket=pocket,
        llm_client=llm,
        memory_extractor=extractor,
    )
    proactive = ProactiveCareManager(cfg, store, llm)
    asr: BaseASRProvider = create_asr_provider(cfg)
    wake_engine = WakeWordEngine(cfg)
    device_registry = DeviceRegistry()

    runtime = AppState(
        settings=cfg,
        store=store,
        pocket=pocket,
        mcp_manager=mcp_manager,
        llm_client=llm,
        agent=agent,
        proactive=proactive,
        asr_provider=asr,
        wake_engine=wake_engine,
        device_registry=device_registry,
    )

    async def scheduler_loop() -> None:
        ticks = 0
        while True:
            try:
                await asyncio.sleep(5)
                ticks += 1

                # 1. 每 5 秒检查定时铃铛到期提醒
                due = runtime.store.pop_due_reminders()
                for rem in due:
                    text = f"叮铃铃！定时铃铛响啦：{rem['content']}"
                    runtime.store.add_message("assistant", text, emotion="pocket")
                    audio_bytes, mime = await runtime.agent.tts_provider.synthesize(text)
                    payload: dict[str, Any] = {
                        "type": "proactive",
                        "kind": "reminder",
                        "emotion": "pocket",
                        "text": text,
                        "reminder": rem,
                        "mime": mime,
                        "hardware_action": emotion_to_hardware_action("pocket", "reminder"),
                    }
                    if audio_bytes:
                        payload["audio_base64"] = base64.b64encode(audio_bytes).decode("ascii")
                    await runtime.broadcast(payload)

                # 2. 每 60 秒检查一次主动关怀（有活跃客户端时）
                if ticks % 12 == 0 and runtime.clients:
                    care = runtime.proactive.check_and_build_care()
                    if care is not None:
                        runtime.store.add_message(
                            "assistant", care["text"], emotion=care["emotion"]
                        )
                        audio_bytes, mime = await runtime.agent.tts_provider.synthesize(
                            care["text"]
                        )
                        payload = {
                            "type": "proactive",
                            "kind": care["kind"],
                            "emotion": care["emotion"],
                            "text": care["text"],
                            "mime": mime,
                            "hardware_action": emotion_to_hardware_action(
                                care["emotion"], care["kind"]
                            ),
                        }
                        if audio_bytes:
                            payload["audio_base64"] = base64.b64encode(audio_bytes).decode("ascii")
                        await runtime.broadcast(payload)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("后台调度器检查异常: %s", exc)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            await runtime.mcp_manager.connect_all()
        except Exception as exc:
            logger.warning("启动时挂载 MCP 跳过: %s", exc)

        task: asyncio.Task[None] | None = None
        if enable_reminder_loop:
            task = asyncio.create_task(scheduler_loop())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await runtime.mcp_manager.close_all()

    app = FastAPI(title="哆啦A梦 AI 伴侣", version="1.0.0", lifespan=lifespan)
    app.state.runtime = runtime

    # ---------- REST API ----------

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": "1.0.0",
            "devices_online": runtime.device_registry.online_count(),
            "clients_online": len(runtime.clients),
        }

    @app.get("/api/devices")
    async def api_devices() -> dict[str, Any]:
        return {
            "devices": runtime.device_registry.list_devices(),
            "online_count": runtime.device_registry.online_count(),
            "auth_enabled": bool(runtime.settings.device_auth_token.strip()),
        }

    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        return {
            **get_safe_status(runtime.settings),
            "state": runtime.store.get_state(),
            "gadgets": runtime.pocket.list_gadgets(),
            "mcp_servers": runtime.mcp_manager.list_servers(),
            "reminder_count": len(runtime.store.list_reminders()),
            "memory_count": len(runtime.store.list_memories(limit=200)),
            "diary_count": len(runtime.store.list_diaries(limit=60)),
            "sensevoice_available": runtime.asr_provider.is_available(),
            "wake_status": runtime.wake_engine.status(),
            "devices_online": runtime.device_registry.online_count(),
        }

    @app.post("/api/config")
    async def api_update_config(body: ConfigUpdateRequest) -> dict[str, Any]:
        updates = body.model_dump(exclude_none=True)
        persist = updates.pop("persist_env", True)
        try:
            safe_cfg = update_runtime_config(
                runtime.settings, updates, persist_env=bool(persist)
            )
            runtime.agent.reload_tts()
            runtime.asr_provider = create_asr_provider(runtime.settings)
            if "mcp_config_path" in updates:
                runtime.mcp_manager.config_path = _resolve_mcp_path(
                    runtime.settings.mcp_config_path
                )
            return {
                "ok": True,
                **safe_cfg,
                "state": runtime.store.get_state(),
                "sensevoice_available": runtime.asr_provider.is_available(),
                "wake_status": runtime.wake_engine.status(),
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # --- TTS 健康检查与试听 (#2) ---

    @app.get("/api/tts/health")
    async def api_tts_health() -> dict[str, Any]:
        return await runtime.agent.tts_provider.health_check()

    @app.post("/api/tts/test")
    async def api_tts_test(body: TTSTestRequest) -> dict[str, Any]:
        text = body.text.strip()
        audio_bytes, mime = await runtime.agent.tts_provider.synthesize(text)
        if not audio_bytes:
            return {
                "ok": False,
                "provider": runtime.agent.tts_provider.provider_name,
                "message": "当前 TTS 未生成音频（可能是静音模式、网络受限或本地服务未启动）",
                "audio_base64": "",
                "mime": mime,
            }
        return {
            "ok": True,
            "provider": runtime.agent.tts_provider.provider_name,
            "mime": mime,
            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
            "message": "试听生成成功",
        }

    # --- 唤醒词状态 (#8) ---

    @app.get("/api/wake/status")
    async def api_wake_status() -> dict[str, Any]:
        return runtime.wake_engine.status()

    # --- MCP 服务器管理 (#3) ---

    @app.get("/api/mcp/servers")
    async def api_mcp_servers() -> dict[str, Any]:
        return {
            "config_path": str(runtime.mcp_manager.config_path),
            "config_exists": runtime.mcp_manager.config_path.exists(),
            "servers": runtime.mcp_manager.list_servers(),
        }

    @app.post("/api/mcp/reload")
    async def api_mcp_reload() -> dict[str, Any]:
        servers = await runtime.mcp_manager.reload()
        return {
            "ok": True,
            "servers": servers,
            "gadgets": runtime.pocket.list_gadgets(),
        }

    # --- 长期记忆 (#4) ---

    @app.get("/api/memories")
    async def api_list_memories(q: str = "", limit: int = 50) -> dict[str, Any]:
        items = (
            runtime.store.search_memories(q, limit=limit)
            if q.strip()
            else runtime.store.list_memories(limit=limit)
        )
        return {"memories": items}

    @app.post("/api/memories")
    async def api_create_memory(body: MemoryCreateRequest) -> dict[str, Any]:
        item = runtime.store.add_memory(
            content=body.content,
            category=body.category,
            importance=body.importance,
        )
        return {"ok": True, "memory": item}

    @app.delete("/api/memories/{memory_id}")
    async def api_delete_memory(memory_id: int) -> dict[str, Any]:
        deleted = runtime.store.delete_memory(memory_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="记忆不存在")
        return {"ok": True}

    # --- 每日观察日记 (#4) ---

    @app.get("/api/diaries")
    async def api_list_diaries(limit: int = 30) -> dict[str, Any]:
        return {"diaries": runtime.store.list_diaries(limit=limit)}

    @app.post("/api/diaries/generate")
    async def api_generate_diary(body: DiaryGenerateRequest | None = None) -> dict[str, Any]:
        date_str = body.date if body else None
        diary = await runtime.proactive.generate_daily_diary(date_str=date_str)
        return {"ok": True, "diary": diary}

    @app.delete("/api/diaries/{diary_id}")
    async def api_delete_diary(diary_id: int) -> dict[str, Any]:
        deleted = runtime.store.delete_diary(diary_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="日记不存在")
        return {"ok": True}

    # --- 提醒与历史 ---

    @app.get("/api/reminders")
    async def api_list_reminders(include_triggered: bool = False) -> dict[str, Any]:
        return {
            "reminders": runtime.store.list_reminders(
                include_triggered=include_triggered
            )
        }

    @app.delete("/api/reminders/{reminder_id}")
    async def api_delete_reminder(reminder_id: int) -> dict[str, Any]:
        deleted = runtime.store.delete_reminder(reminder_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="提醒不存在")
        return {"ok": True}

    @app.get("/api/history")
    async def api_history(limit: int = 40) -> dict[str, Any]:
        return {"messages": runtime.store.get_recent_messages(limit=limit)}

    @app.delete("/api/history")
    async def api_clear_history() -> dict[str, Any]:
        runtime.store.clear_messages()
        return {"ok": True}

    # --- 本地 SenseVoice ASR (#1) ---

    @app.post("/api/asr")
    async def api_asr(request: Request, file: UploadFile | None = None):
        raw_bytes = await file.read() if file is not None else await request.body()
        content_type = (
            file.content_type if file is not None else request.headers.get("content-type", "")
        ) or "audio/webm"
        try:
            result = await runtime.asr_provider.transcribe(
                raw_bytes, content_type=content_type
            )
            return {"ok": True, **result}
        except NotImplementedError as exc:
            return JSONResponse(status_code=501, content={"ok": False, "detail": str(exc)})

    # ---------- WebSocket 实时对话 ----------

    @app.websocket("/ws/chat")
    async def ws_chat(ws: WebSocket) -> None:
        token = ws.query_params.get("token")
        auth_header = ws.headers.get("authorization")
        if not _is_token_authorized(runtime.settings, token, auth_header):
            await ws.close(code=4401, reason="Unauthorized")
            return
        await ws.accept()
        runtime.clients.add(ws)
        runtime.client_locks[ws] = asyncio.Lock()

        current_task: asyncio.Task[None] | None = None
        turn_counter = 0
        pending_confirms: dict[str, asyncio.Future[bool]] = {}

        async def emit(payload: dict[str, Any]) -> None:
            await runtime.send_json(ws, payload)

        def cancel_pending_confirms() -> None:
            for cid, fut in list(pending_confirms.items()):
                if not fut.done():
                    fut.set_result(False)
                pending_confirms.pop(cid, None)

        async def cancel_current() -> None:
            nonlocal current_task
            cancel_pending_confirms()
            if current_task is not None and not current_task.done():
                current_task.cancel()
                try:
                    await current_task
                except (asyncio.CancelledError, Exception):
                    pass
            current_task = None

        async def confirm_tool(req_info: dict[str, Any]) -> bool:
            cid = uuid.uuid4().hex[:12]
            loop = asyncio.get_running_loop()
            fut: asyncio.Future[bool] = loop.create_future()
            pending_confirms[cid] = fut
            await emit(
                {
                    "type": "tool_confirm_request",
                    "confirm_id": cid,
                    "turn_id": turn_counter,
                    **req_info,
                }
            )
            try:
                return await asyncio.wait_for(fut, timeout=120.0)
            except asyncio.TimeoutError:
                return False
            finally:
                pending_confirms.pop(cid, None)

        try:
            await emit(
                {
                    "type": "welcome",
                    "state": runtime.store.get_state(),
                    "config": get_safe_status(runtime.settings),
                    "wake_status": runtime.wake_engine.status(),
                }
            )
            while True:
                data = await ws.receive_json()
                msg_type = str(data.get("type", "")).strip().lower()

                if msg_type == "tool_confirm_response":
                    cid = str(data.get("confirm_id", "")).strip()
                    approved = bool(data.get("approved", False))
                    fut = pending_confirms.get(cid)
                    if fut is not None and not fut.done():
                        fut.set_result(approved)
                    continue

                if msg_type == "interrupt":
                    await cancel_current()
                    await emit({"type": "interrupted", "turn_id": turn_counter})
                    continue

                if msg_type == "ping":
                    await emit({"type": "pong"})
                    continue

                if msg_type == "feed_dorayaki":
                    await cancel_current()
                    turn_counter += 1
                    tid = turn_counter
                    current_task = asyncio.create_task(
                        runtime.agent.handle_feed_dorayaki(emit=emit, turn_id=tid)
                    )
                    continue

                if msg_type == "chat":
                    await cancel_current()
                    turn_counter += 1
                    tid = turn_counter
                    text = str(data.get("text", "")).strip()
                    image_base64 = data.get("image_base64") or None
                    provider = data.get("provider") or None
                    model = data.get("model") or None
                    user_emotion = data.get("user_emotion") or None
                    current_task = asyncio.create_task(
                        runtime.agent.handle_turn(
                            text=text,
                            emit=emit,
                            turn_id=tid,
                            image_base64=image_base64,
                            provider=provider,
                            model=model,
                            user_emotion=user_emotion,
                            confirm_tool=confirm_tool,
                        )
                    )
                    continue

        except WebSocketDisconnect:
            await cancel_current()
        except Exception as exc:
            logger.debug("WebSocket 连接关闭: %s", exc)
            await cancel_current()
        finally:
            cancel_pending_confirms()
            runtime.clients.discard(ws)
            runtime.client_locks.pop(ws, None)

    # ---------- WebSocket 硬件设备终端 (#7) ----------

    @app.websocket("/ws/device")
    async def ws_device(ws: WebSocket) -> None:
        token = ws.query_params.get("token")
        auth_header = ws.headers.get("authorization")
        if not _is_token_authorized(runtime.settings, token, auth_header):
            await ws.close(code=4401, reason="Unauthorized")
            return

        await ws.accept()
        runtime.clients.add(ws)
        runtime.client_locks[ws] = asyncio.Lock()

        device_id = f"dev_{uuid.uuid4().hex[:8]}"
        registered = False
        current_task: asyncio.Task[None] | None = None
        turn_counter = 0

        async def emit(payload: dict[str, Any]) -> None:
            await runtime.send_json(ws, payload)
            ptype = payload.get("type")
            if ptype == "emotion":
                await runtime.send_json(
                    ws,
                    emotion_to_hardware_action(
                        str(payload.get("emotion", "neutral")),
                        action=str(payload.get("emotion", "neutral")),
                    ),
                )
            elif ptype == "gadget":
                await runtime.send_json(
                    ws, emotion_to_hardware_action("pocket", action="gadget")
                )

        async def cancel_current() -> None:
            nonlocal current_task
            if current_task is not None and not current_task.done():
                current_task.cancel()
                try:
                    await current_task
                except (asyncio.CancelledError, Exception):
                    pass
            current_task = None

        try:
            await runtime.send_json(
                ws,
                {
                    "type": "welcome",
                    "protocol": "doraemon-device-v1",
                    "assigned_device_id": device_id,
                    "state": runtime.store.get_state(),
                },
            )
            while True:
                data = await ws.receive_json()
                msg_type = str(data.get("type", "")).strip().lower()

                if msg_type == "register":
                    req_id = str(data.get("device_id") or device_id).strip()
                    if registered and req_id != device_id:
                        runtime.device_registry.unregister(device_id)
                    device_id = req_id
                    info = runtime.device_registry.register(
                        device_id=device_id,
                        device_type=str(data.get("device_type", "hardware")),
                        name=str(data.get("name", device_id)),
                        capabilities=list(data.get("capabilities") or []),
                    )
                    registered = True
                    await runtime.send_json(
                        ws, {"type": "registered", "device": info}
                    )
                    continue

                if not registered:
                    runtime.device_registry.register(
                        device_id=device_id,
                        device_type="hardware",
                        name=device_id,
                        capabilities=[],
                    )
                    registered = True

                if msg_type in ("heartbeat", "ping"):
                    runtime.device_registry.heartbeat(device_id)
                    await runtime.send_json(
                        ws, {"type": "heartbeat_ack", "device_id": device_id}
                    )
                    continue

                if msg_type == "interrupt":
                    await cancel_current()
                    await emit({"type": "interrupted", "turn_id": turn_counter})
                    continue

                if msg_type == "feed_dorayaki":
                    await cancel_current()
                    turn_counter += 1
                    tid = turn_counter
                    current_task = asyncio.create_task(
                        runtime.agent.handle_feed_dorayaki(emit=emit, turn_id=tid)
                    )
                    continue

                if msg_type == "chat":
                    await cancel_current()
                    turn_counter += 1
                    tid = turn_counter
                    text = str(data.get("text", "")).strip()
                    image_base64 = data.get("image_base64") or None
                    user_emotion = data.get("user_emotion") or None
                    current_task = asyncio.create_task(
                        runtime.agent.handle_turn(
                            text=text,
                            emit=emit,
                            turn_id=tid,
                            image_base64=image_base64,
                            user_emotion=user_emotion,
                        )
                    )
                    continue

        except WebSocketDisconnect:
            await cancel_current()
        except Exception as exc:
            logger.debug("硬件 WebSocket 连接关闭: %s", exc)
            await cancel_current()
        finally:
            if registered:
                runtime.device_registry.unregister(device_id)
            runtime.clients.discard(ws)
            runtime.client_locks.pop(ws, None)

    # ---------- 静态前端 ----------

    if FRONTEND_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

    @app.get("/")
    async def serve_index():
        index_path = FRONTEND_DIR / "index.html"
        if not index_path.exists():
            return JSONResponse({"message": "frontend/index.html 尚未创建"}, status_code=404)
        return FileResponse(str(index_path))

    return app


app = create_app()
