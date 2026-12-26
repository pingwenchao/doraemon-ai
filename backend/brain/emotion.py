"""流式情绪标签解析器 & 低延迟分句切分器。

约定 LLM 可以在输出中插入 [happy]、[sigh]、[panic]、[pocket]、[dorayaki]、
[thinking]、[shy]、[proud]、[neutral] 等标签。
解析器负责：
1. 跨任意 token 边界安全识别标签，绝不泄露半截 `[ha` 碎片；
2. 剥离已知情绪标签并独立发出 `emotion` 事件（不送给 TTS 朗读）；
3. 未知的 `[xxx]` 文本原样保留；
4. 按标点及时切分完整短句，供 TTS 流式并行合成播报。
"""

from __future__ import annotations

from typing import Any

VALID_EMOTIONS: frozenset[str] = frozenset(
    {
        "happy",
        "sigh",
        "panic",
        "pocket",
        "dorayaki",
        "thinking",
        "shy",
        "proud",
        "neutral",
    }
)

MAX_TAG_LEN = 16
STRONG_PUNCT = frozenset("。！？!?\n")
SOFT_PUNCT = frozenset("，,；;")
SOFT_SPLIT_MIN_CHARS = 14


class StreamParser:
    def __init__(self) -> None:
        self._tag_buf: str = ""
        self._in_tag: bool = False
        self._sentence_buf: str = ""

    def _emit_clean_text(self, text: str, events: list[dict[str, Any]]) -> None:
        if not text:
            return
        events.append({"type": "text_delta", "text": text})
        for ch in text:
            self._sentence_buf += ch
            should_split = False
            if ch in STRONG_PUNCT:
                should_split = True
            elif ch in SOFT_PUNCT and len(self._sentence_buf.strip()) >= SOFT_SPLIT_MIN_CHARS:
                should_split = True

            if should_split:
                sentence = self._sentence_buf.strip()
                self._sentence_buf = ""
                if sentence and any(c.isalnum() or "\u4e00" <= c <= "\u9fff" for c in sentence):
                    events.append({"type": "sentence", "text": sentence})

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        if not chunk:
            return events

        plain_parts: list[str] = []

        def flush_plain() -> None:
            if plain_parts:
                self._emit_clean_text("".join(plain_parts), events)
                plain_parts.clear()

        for ch in chunk:
            if self._in_tag:
                if ch == "]":
                    tag_content = self._tag_buf.strip().lower()
                    self._in_tag = False
                    self._tag_buf = ""
                    if tag_content in VALID_EMOTIONS:
                        flush_plain()
                        events.append({"type": "emotion", "emotion": tag_content})
                    else:
                        plain_parts.append(f"[{tag_content}]")
                elif ch == "[":
                    # 连续左括号，前一段不是有效标签
                    plain_parts.append("[" + self._tag_buf)
                    self._tag_buf = ""
                elif len(self._tag_buf) >= MAX_TAG_LEN or ch == "\n":
                    # 超过合理标签长度或换行，退回普通文本
                    plain_parts.append("[" + self._tag_buf + ch)
                    self._in_tag = False
                    self._tag_buf = ""
                else:
                    self._tag_buf += ch
            else:
                if ch == "[":
                    self._in_tag = True
                    self._tag_buf = ""
                else:
                    plain_parts.append(ch)

        flush_plain()
        return events

    def flush(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        if self._in_tag:
            leftover = "[" + self._tag_buf
            self._in_tag = False
            self._tag_buf = ""
            self._emit_clean_text(leftover, events)

        tail = self._sentence_buf.strip()
        self._sentence_buf = ""
        if tail and any(c.isalnum() or "\u4e00" <= c <= "\u9fff" for c in tail):
            events.append({"type": "sentence", "text": tail})
        return events
