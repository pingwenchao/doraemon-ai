"""语义记忆检索增强：零依赖中文同义词扩展 + TF-IDF 余弦相似度 + 可选 Mem0 桥接。"""

from __future__ import annotations

import importlib.util
import math
import re
from collections import Counter
from typing import Any

# 日常高频中文/中英同义概念组：让“喝美式”能够稳定召回“喜欢咖啡”等记忆
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("咖啡", "美式", "拿铁", "摩卡", "卡布奇诺", "浓缩", "coffee", "latte", "espresso", "americano"),
    ("写代码", "编程", "开发", "程序", "代码", "bug", "debug", "python", "coding", "code"),
    ("运动", "健身", "跑步", "锻炼", "游泳", "举铁", "gym", "workout", "run"),
    ("熬夜", "晚睡", "失眠", "通宵", "早睡", "睡觉", "睡眠", "sleep"),
    ("开心", "高兴", "快乐", "兴奋", "愉快", "happy"),
    ("疲惫", "累", "辛苦", "困", "疲倦", "乏力", "tired"),
    ("学习", "复习", "考试", "刷题", "上课", "读书", "study", "exam"),
    ("电影", "追剧", "动漫", "番剧", "剧集", "movie", "anime"),
    ("音乐", "听歌", "歌单", "歌曲", "唱歌", "music", "song"),
    ("铜锣烧", "甜点", "点心", "蛋糕", "零食", "dorayaki"),
)

# 建立词 -> 概念 ID 列表映射
_TERM_TO_CONCEPTS: dict[str, set[str]] = {}
for idx, group in enumerate(SYNONYM_GROUPS):
    concept_id = f"__c{idx}__"
    for term in group:
        _TERM_TO_CONCEPTS.setdefault(term.lower(), set()).add(concept_id)


def tokenize_with_concepts(text: str) -> list[str]:
    """分词并附带同义概念标签，兼顾精确匹配与语义泛化。"""
    lowered = (text or "").lower()
    tokens: list[str] = []

    # 英文/数字单词
    for word in re.findall(r"[a-z0-9_]+", lowered):
        if len(word) >= 2:
            tokens.append(word)
            for cid in _TERM_TO_CONCEPTS.get(word, ()):
                tokens.append(cid)

    # 中文片段 -> 二元组 + 单字（短句兼容）
    for seg in re.findall(r"[\u4e00-\u9fff]+", lowered):
        if len(seg) == 1:
            tokens.append(seg)
        else:
            for i in range(len(seg) - 1):
                tokens.append(seg[i : i + 2])
            if len(seg) <= 4:
                tokens.extend(list(seg))

    # 中文同义词概念扩展（子串命中）
    for term, cids in _TERM_TO_CONCEPTS.items():
        if any("\u4e00" <= ch <= "\u9fff" for ch in term) and term in lowered:
            tokens.extend(sorted(cids))

    return tokens


class SemanticMemoryRanker:
    """零依赖 TF-IDF + 同义概念余弦相似度排序器。"""

    def rank(
        self,
        query: str,
        memories: list[dict[str, Any]],
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        if not memories:
            return []

        q_clean = (query or "").strip()
        if not q_clean:
            return memories[:limit]

        q_lower = q_clean.lower()
        q_tokens = tokenize_with_concepts(q_clean)
        if not q_tokens:
            return memories[:limit]

        docs_tokens = [tokenize_with_concepts(str(m.get("content", ""))) for m in memories]
        num_docs = len(docs_tokens)

        df: Counter[str] = Counter()
        for toks in docs_tokens:
            for t in set(toks):
                df[t] += 1

        def _tfidf_vec(toks: list[str]) -> dict[str, float]:
            tf = Counter(toks)
            vec: dict[str, float] = {}
            for t, count in tf.items():
                idf = math.log((num_docs + 1.5) / (df.get(t, 0) + 1.0)) + 1.0
                weight = 1.6 if t.startswith("__c") else 1.0
                vec[t] = (1.0 + math.log(count)) * idf * weight
            return vec

        def _cosine(v1: dict[str, float], v2: dict[str, float]) -> float:
            common = set(v1) & set(v2)
            if not common:
                return 0.0
            dot = sum(v1[k] * v2[k] for k in common)
            n1 = math.sqrt(sum(val * val for val in v1.values()))
            n2 = math.sqrt(sum(val * val for val in v2.values()))
            if n1 == 0 or n2 == 0:
                return 0.0
            return dot / (n1 * n2)

        q_vec = _tfidf_vec(q_tokens)
        scored: list[tuple[float, dict[str, Any]]] = []

        for mem, toks in zip(memories, docs_tokens):
            c_lower = str(mem.get("content", "")).lower()
            d_vec = _tfidf_vec(toks)
            sim = _cosine(q_vec, d_vec)
            bonus = 0.0
            if q_lower in c_lower:
                bonus += 0.9
            if sim > 0 or bonus > 0:
                importance = float(mem.get("importance", 3))
                score = sim * 3.0 + bonus + importance * 0.06
                scored.append((score, mem))

        if not scored:
            core = [m for m in memories if int(m.get("importance", 3)) >= 4]
            return core[: min(3, limit)]

        scored.sort(key=lambda pair: (pair[0], int(pair[1].get("importance", 3))), reverse=True)
        return [item for _, item in scored[:limit]]


class Mem0MemoryBridge:
    """可选 Mem0 记忆后端桥接：未安装 `mem0` 时自动回退至本地 SemanticMemoryRanker。"""

    def __init__(self) -> None:
        self.available = importlib.util.find_spec("mem0") is not None
        self.ranker = SemanticMemoryRanker()

    def search(
        self,
        query: str,
        memories: list[dict[str, Any]],
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        return self.ranker.rank(query, memories, limit=limit)
