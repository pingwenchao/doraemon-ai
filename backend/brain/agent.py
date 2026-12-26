"""哆啦A梦核心 Agent 编排器：流式对话 + 工具调用 + 高风险二次确认 + 情绪标签 + 并行句级 TTS。"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any, Awaitable, Callable

from backend.brain.emotion import StreamParser
from backend.brain.llm import UnifiedLLMClient, resolve_provider_for_turn
from backend.brain.persona import build_system_prompt
from backend.config import Settings
from backend.memory.extractor import MemoryExtractor
from backend.memory.store import MemoryStore
from backend.pocket.gadgets import format_current_time
from backend.pocket.registry import PocketRegistry
from backend.voice.tts import BaseTTSProvider, create_tts_provider

logger = logging.getLogger(__name__)

EmitFn = Callable[[dict[str, Any]], Awaitable[None]]
ConfirmFn = Callable[[dict[str, Any]], Awaitable[bool]]

MAX_TOOL_ROUNDS = 3


def _build_user_content(text: str, image_base64: str | None) -> Any:
    if not image_base64:
        return text
    data_url = image_base64
    if not data_url.startswith("data:"):
        data_url = f"data:image/png;base64,{data_url}"
    return [
        {"type": "text", "text": text or "请帮我看看这张图是什么"},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]


class _SentenceTTSDispatcher:
    """保持句序地并行合成 TTS，每合成好一句立刻推给前端播报。"""

    def __init__(
        self,
        tts_provider: BaseTTSProvider,
        emit: EmitFn,
        turn_id: int,
    ) -> None:
        self.tts_provider = tts_provider
        self.emit = emit
        self.turn_id = turn_id
        self._queue: asyncio.Queue[tuple[int, str, asyncio.Task[tuple[bytes, str]]] | None] = (
            asyncio.Queue()
        )
        self._seq = 0
        self._closed = False
        self._sender_task = asyncio.create_task(self._sender_loop())

    def submit(self, sentence: str) -> None:
        if self._closed or not sentence.strip():
            return
        seq = self._seq
        self._seq += 1
        synth_task = asyncio.create_task(self.tts_provider.synthesize(sentence))
        self._queue.put_nowait((seq, sentence, synth_task))

    async def _sender_loop(self) -> None:
        while True:
            item = await self._queue.get()
            if item is None:
                break
            seq, sentence, synth_task = item
            try:
                audio_bytes, mime = await synth_task
                if audio_bytes:
                    await self.emit(
                        {
                            "type": "audio_chunk",
                            "turn_id": self.turn_id,
                            "seq": seq,
                            "text": sentence,
                            "mime": mime,
                            "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    )
            except asyncio.CancelledError:
                synth_task.cancel()
                raise
            except Exception as exc:
                logger.debug("TTS 句级发送跳过: %s", exc)

    async def finish(self) -> None:
        self._closed = True
        await self._queue.put(None)
        await self._sender_task

    def cancel(self) -> None:
        self._closed = True
        while not self._queue.empty():
            try:
                item = self._queue.get_nowait()
                if item is not None:
                    item[2].cancel()
            except asyncio.QueueEmpty:
                break
        self._sender_task.cancel()


class DoraemonAgent:
    def __init__(
        self,
        settings: Settings,
        store: MemoryStore,
        pocket: PocketRegistry,
        llm_client: UnifiedLLMClient,
        memory_extractor: MemoryExtractor,
        tts_provider: BaseTTSProvider | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.pocket = pocket
        self.llm_client = llm_client
        self.memory_extractor = memory_extractor
        self._tts_provider = tts_provider or create_tts_provider(settings)

    def reload_tts(self) -> None:
        self._tts_provider = create_tts_provider(self.settings)

    @property
    def tts_provider(self) -> BaseTTSProvider:
        return self._tts_provider

    async def handle_turn(
        self,
        text: str,
        emit: EmitFn,
        turn_id: int,
        image_base64: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        user_emotion: str | None = None,
        confirm_tool: ConfirmFn | None = None,
    ) -> None:
        clean_text = (text or "").strip()
        if not clean_text and not image_base64:
            return

        effective_provider, routing_note = resolve_provider_for_turn(
            requested_provider=provider,
            has_image=bool(image_base64),
            settings=self.settings,
        )

        # 老鼠彩蛋：立刻触发恐慌表情并小幅降低心情
        lowered = clean_text.lower()
        current_emotion = "neutral"
        if "老鼠" in clean_text or "mouse" in lowered:
            current_emotion = "panic"
            self.store.update_state(mood_delta=-6)
            await emit({"type": "emotion", "turn_id": turn_id, "emotion": "panic"})
        elif "铜锣烧" in clean_text:
            current_emotion = "dorayaki"
            self.store.update_state(mood_delta=4)
            await emit({"type": "emotion", "turn_id": turn_id, "emotion": "dorayaki"})

        if routing_note:
            await emit({"type": "notice", "turn_id": turn_id, "text": routing_note})

        state = self.store.get_state()
        recalled_memories = self.store.search_memories(clean_text, limit=6)
        history = self.store.get_recent_messages(limit=12)
        latest_diary = self.store.get_latest_diary()

        system_prompt = build_system_prompt(
            user_nickname=self.settings.user_nickname,
            state=state,
            memories=recalled_memories,
            current_time_str=format_current_time(),
            latest_diary=latest_diary,
            user_emotion=user_emotion,
        )

        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for item in history:
            role = item["role"]
            if role in ("user", "assistant"):
                messages.append({"role": role, "content": item["content"]})

        messages.append(
            {"role": "user", "content": _build_user_content(clean_text, image_base64)}
        )

        saved_user_text = clean_text if not image_base64 else f"[发送了屏幕/图片] {clean_text}"
        self.store.add_message("user", saved_user_text, emotion=user_emotion or "neutral")

        tools = self.pocket.to_openai_tools()
        full_reply_parts: list[str] = []
        tts_dispatcher = _SentenceTTSDispatcher(self._tts_provider, emit, turn_id)

        try:
            await emit(
                {
                    "type": "turn_start",
                    "turn_id": turn_id,
                    "provider": effective_provider,
                }
            )

            for _round in range(MAX_TOOL_ROUNDS):
                parser = StreamParser()
                pending_tool_calls: list[dict[str, Any]] = []
                round_text_parts: list[str] = []

                async for event in self.llm_client.stream_chat(
                    provider=effective_provider,
                    messages=messages,
                    tools=tools,
                    model_override=model,
                ):
                    if event["type"] == "text_delta":
                        for pe in parser.feed(event["text"]):
                            if pe["type"] == "emotion":
                                current_emotion = pe["emotion"]
                                await emit(
                                    {
                                        "type": "emotion",
                                        "turn_id": turn_id,
                                        "emotion": pe["emotion"],
                                    }
                                )
                            elif pe["type"] == "text_delta":
                                round_text_parts.append(pe["text"])
                                full_reply_parts.append(pe["text"])
                                await emit(
                                    {
                                        "type": "text_delta",
                                        "turn_id": turn_id,
                                        "text": pe["text"],
                                    }
                                )
                            elif pe["type"] == "sentence":
                                tts_dispatcher.submit(pe["text"])
                    elif event["type"] == "tool_calls":
                        pending_tool_calls = event["tool_calls"]

                for pe in parser.flush():
                    if pe["type"] == "text_delta":
                        round_text_parts.append(pe["text"])
                        full_reply_parts.append(pe["text"])
                        await emit(
                            {
                                "type": "text_delta",
                                "turn_id": turn_id,
                                "text": pe["text"],
                            }
                        )
                    elif pe["type"] == "sentence":
                        tts_dispatcher.submit(pe["text"])

                if not pending_tool_calls:
                    break

                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(round_text_parts) or None,
                        "tool_calls": pending_tool_calls,
                    }
                )

                current_emotion = "pocket"
                await emit({"type": "emotion", "turn_id": turn_id, "emotion": "pocket"})

                for tc in pending_tool_calls:
                    fn = tc.get("function") or {}
                    fn_name = str(fn.get("name", ""))
                    raw_args = fn.get("arguments") or "{}"
                    try:
                        parsed_args = (
                            json.loads(raw_args)
                            if isinstance(raw_args, str)
                            else dict(raw_args)
                        )
                    except json.JSONDecodeError:
                        parsed_args = {}

                    gadget_meta = self.pocket.get(fn_name)
                    if gadget_meta is not None and gadget_meta.requires_confirmation:
                        approved = False
                        if confirm_tool is not None:
                            approved = await confirm_tool(
                                {
                                    "tool": fn_name,
                                    "gadget_name": gadget_meta.display_name,
                                    "icon": gadget_meta.icon,
                                    "source": gadget_meta.source,
                                    "arguments": parsed_args,
                                }
                            )
                        if not approved:
                            denied_res = {
                                "gadget_name": gadget_meta.display_name,
                                "icon": gadget_meta.icon,
                                "tool": fn_name,
                                "source": gadget_meta.source,
                                "ok": False,
                                "result": f"用户拒绝了高风险操作「{gadget_meta.display_name}」。",
                            }
                            await emit({"type": "gadget", "turn_id": turn_id, **denied_res})
                            messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tc.get("id", "call_0"),
                                    "content": denied_res["result"],
                                }
                            )
                            continue

                    gadget_res = await self.pocket.execute(fn_name, parsed_args)
                    await emit({"type": "gadget", "turn_id": turn_id, **gadget_res})
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.get("id", "call_0"),
                            "content": gadget_res["result"],
                        }
                    )

            assistant_text = "".join(full_reply_parts).strip()
            if assistant_text:
                self.store.add_message("assistant", assistant_text, emotion=current_emotion)
                self.memory_extractor.extract_async(
                    user_text=clean_text,
                    assistant_text=assistant_text,
                    provider=effective_provider,
                )

            updated_state = self.store.update_state(intimacy_delta=1, energy_delta=-1)
            await tts_dispatcher.finish()
            await emit(
                {
                    "type": "turn_end",
                    "turn_id": turn_id,
                    "emotion": current_emotion,
                    "state": updated_state,
                    "full_text": assistant_text,
                }
            )

        except asyncio.CancelledError:
            tts_dispatcher.cancel()
            await emit({"type": "interrupted", "turn_id": turn_id})
            raise
        except Exception as exc:
            tts_dispatcher.cancel()
            logger.exception("处理对话轮次失败")
            await emit({"type": "error", "turn_id": turn_id, "message": str(exc)})
            await emit(
                {
                    "type": "turn_end",
                    "turn_id": turn_id,
                    "emotion": "sigh",
                    "state": self.store.get_state(),
                    "full_text": "".join(full_reply_parts).strip(),
                }
            )

    async def handle_feed_dorayaki(self, emit: EmitFn, turn_id: int) -> None:
        updated_state = self.store.update_state(
            energy_delta=25, mood_delta=15, intimacy_delta=2, dorayaki_delta=1
        )
        count = updated_state["dorayaki_count"]
        line = f"哇——是香喷喷的铜锣烧！这已经是第 {count} 个啦，嚼嚼嚼……太幸福了，能量瞬间满格！"
        self.store.add_message("assistant", line, emotion="dorayaki")

        await emit({"type": "turn_start", "turn_id": turn_id, "provider": "local"})
        await emit({"type": "emotion", "turn_id": turn_id, "emotion": "dorayaki"})
        await emit({"type": "text_delta", "turn_id": turn_id, "text": line})

        audio_bytes, mime = await self._tts_provider.synthesize(line)
        if audio_bytes:
            await emit(
                {
                    "type": "audio_chunk",
                    "turn_id": turn_id,
                    "seq": 0,
                    "text": line,
                    "mime": mime,
                    "audio_base64": base64.b64encode(audio_bytes).decode("ascii"),
                }
            )

        await emit(
            {
                "type": "turn_end",
                "turn_id": turn_id,
                "emotion": "dorayaki",
                "state": updated_state,
                "full_text": line,
            }
        )
