"""FastAPI 主入口：REST 管理接口、WebSocket 实时流式对话、主动定时铃铛调度器。"""

from __future__ import annotations

import asyncio
import base64
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.brain.agent import DoraemonAgent
from backend.brain.llm import UnifiedLLMClient
from backend.config import (
    BASE_DIR,
    DB_PATH,
    Settings,
    get_safe_status,
    load_settings,
    update_runtime_config,
)
from backend.memory.extractor import MemoryExtractor
from backend.memory.store import MemoryStore
from backend.pocket.gadgets import create_default_pocket
from backend.pocket.registry import PocketRegistry
from backend.voice.asr import BaseASRProvider, SenseVoicePlaceholderProvider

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
    gptsovits_url: str | None = None
    user_nickname: str | None = None
    persist_env: bool = True


class AppState:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        pocket: PocketRegistry,
        llm_client: UnifiedLLMClient,
        agent: DoraemonAgent,
        asr_provider: BaseASRProvider,
    ) -> None:
        self.settings = settings
        self.store = store
        self.pocket = pocket
        self.llm_client = llm_client
        self.agent = agent
        self.asr_provider = asr_provider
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


def create_app(
    *,
    settings: Settings | None = None,
    db_path: Path | None = None,
    llm_client: UnifiedLLMClient | None = None,
    enable_reminder_loop: bool = True,
) -> FastAPI:
    cfg = settings or load_settings()
    store = MemoryStore(db_path or DB_PATH)
    pocket = create_default_pocket(store)
    llm = llm_client or UnifiedLLMClient(cfg)
    extractor = MemoryExtractor(cfg, store, llm)
    agent = DoraemonAgent(
        settings=cfg,
        store=store,
        pocket=pocket,
        llm_client=llm,
        memory_extractor=extractor,
    )
    asr: BaseASRProvider = SenseVoicePlaceholderProvider()
    runtime = AppState(
        settings=cfg,
        store=store,
        pocket=pocket,
        llm_client=llm,
        agent=agent,
        asr_provider=asr,
    )

    async def reminder_loop() -> None:
        while True:
            try:
                await asyncio.sleep(5)
                due = runtime.store.pop_due_reminders()
                for rem in due:
                    text = f"叮铃铃！定时铃铛响啦：{rem['content']}"
                    runtime.store.add_message("assistant", text, emotion="pocket")
                    audio_bytes, mime = await runtime.agent.tts_provider.synthesize(text)
                    payload: dict[str, Any] = {
                        "type": "proactive",
                        "emotion": "pocket",
                        "text": text,
                        "reminder": rem,
                        "mime": mime,
                    }
                    if audio_bytes:
                        payload["audio_base64"] = base64.b64encode(audio_bytes).decode("ascii")
                    await runtime.broadcast(payload)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("定时铃铛检查异常: %s", exc)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        task: asyncio.Task[None] | None = None
        if enable_reminder_loop:
            task = asyncio.create_task(reminder_loop())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="哆啦A梦 AI 伴侣", version="0.1.0", lifespan=lifespan)
    app.state.runtime = runtime

    # ---------- REST API ----------

    @app.get("/api/status")
    async def api_status() -> dict[str, Any]:
        return {
            **get_safe_status(runtime.settings),
            "state": runtime.store.get_state(),
            "gadgets": runtime.pocket.list_gadgets(),
            "reminder_count": len(runtime.store.list_reminders()),
            "memory_count": len(runtime.store.list_memories(limit=200)),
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
            return {
                "ok": True,
                **safe_cfg,
                "state": runtime.store.get_state(),
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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

    @app.post("/api/asr")
    async def api_asr(request: Request, file: UploadFile | None = None):
        raw_bytes = await file.read() if file is not None else await request.body()
        content_type = (
            file.content_type if file is not None else request.headers.get("content-type", "")
        ) or "audio/webm"
        try:
            result = await runtime.asr_provider.transcribe(raw_bytes, content_type=content_type)
            return result
        except NotImplementedError as exc:
            return JSONResponse(status_code=501, content={"ok": False, "detail": str(exc)})

    # ---------- WebSocket 实时对话 ----------

    @app.websocket("/ws/chat")
    async def ws_chat(ws: WebSocket) -> None:
        await ws.accept()
        runtime.clients.add(ws)
        runtime.client_locks[ws] = asyncio.Lock()

        current_task: asyncio.Task[None] | None = None
        turn_counter = 0

        async def emit(payload: dict[str, Any]) -> None:
            await runtime.send_json(ws, payload)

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
            await emit(
                {
                    "type": "welcome",
                    "state": runtime.store.get_state(),
                    "config": get_safe_status(runtime.settings),
                }
            )
            while True:
                data = await ws.receive_json()
                msg_type = str(data.get("type", "")).strip().lower()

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
                    current_task = asyncio.create_task(
                        runtime.agent.handle_turn(
                            text=text,
                            emit=emit,
                            turn_id=tid,
                            image_base64=image_base64,
                            provider=provider,
                            model=model,
                        )
                    )
                    continue

        except WebSocketDisconnect:
            await cancel_current()
        except Exception as exc:
            logger.debug("WebSocket 连接关闭: %s", exc)
            await cancel_current()
        finally:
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
