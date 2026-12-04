"""轻量 RAG 检索模块：语料索引 → 词袋 TF 向量 → 余弦相似度召回。

设计边界（与仓库整体口径一致）：
- 零外部依赖：不接 embedding 模型、不接向量数据库；纯标准库实现，离线可跑、结果确定。
- 预留替换接口：`_tf_vector` / `search` 可替换为真实 embedding + 向量库实现。
- 语料分三类：设备说明、场景规则、用户偏好；召回结果带来源片段与相似度得分。
- 本模块只负责"检索相关上下文"，不直接生成计划；计划仍由 planner 产出。

典型用法：
    from .retrieval import Retriever
    r = Retriever()
    hits = r.search("观影模式灯光怎么调", top_k=3)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# 内置语料：category -> 文档列表（id, title, text, tags）
DEFAULT_DOCS: List[Dict[str, object]] = [
    {
        "id": "doc-light-01",
        "category": "device",
        "title": "灯光域说明",
        "text": "灯光 Worker 负责客厅、卧室、玄关等区域的开关、亮度与色温；亮度参数 brightness 取值 0-100。",
        "tags": ["light", "brightness", "zone"],
    },
    {
        "id": "doc-hvac-01",
        "category": "device",
        "title": "暖通域说明",
        "text": "暖通 Worker 负责空调温度、模式与睡眠曲线；温度参数 temp 单位摄氏度，模式含 auto / quiet / sleep。",
        "tags": ["hvac", "temperature", "mode"],
    },
    {
        "id": "doc-av-01",
        "category": "device",
        "title": "影音域说明",
        "text": "影音 Worker 负责电视开关机与信源切换；先开机再切信源，两个动作存在先后依赖。",
        "tags": ["av", "tv", "source"],
    },
    {
        "id": "doc-security-01",
        "category": "device",
        "title": "安防域说明（高危）",
        "text": "安防 Worker 处理门锁开锁、撤防、布防；开锁与撤防属于高危动作，必须经编排层安全确认，不能由工具调用直接放行。",
        "tags": ["security", "unlock", "disarm", "high-risk"],
    },
    {
        "id": "doc-curtain-01",
        "category": "device",
        "title": "窗帘域说明",
        "text": "窗帘 Worker 负责开合；观影场景通常关闭窗帘，起床场景通常打开卧室窗帘。",
        "tags": ["curtain", "open", "close"],
    },
    {
        "id": "doc-scene-movie",
        "category": "scene",
        "title": "观影场景规则",
        "text": "观影模式：灯光调暗、窗帘关闭、电视开机并切换到 HDMI1、空调切安静模式；适合看电影或剧集。",
        "tags": ["movie", "scene", "light", "curtain", "av"],
    },
    {
        "id": "doc-scene-sleep",
        "category": "scene",
        "title": "睡眠场景规则",
        "text": "睡眠模式：全屋灯光关闭、卧室窗帘关闭、空调进入睡眠曲线、安防切居家布防。",
        "tags": ["sleep", "scene", "security"],
    },
    {
        "id": "doc-pref-01",
        "category": "preference",
        "title": "用户偏好上下文",
        "text": "用户显式表达的偏好（如空调 24 度、灯光亮度 40）由记忆模块存储；检索时作为个性化上下文补充，不覆盖安全规则。",
        "tags": ["preference", "memory", "personalization"],
    },
]

_TOKEN_RE = re.compile(r"[一-龥a-zA-Z0-9]+")


def _tokenize(text: str) -> List[str]:
    """英文/数字按词切分；中文按单字切分（无分词库依赖，保证离线可跑）。"""
    tokens: List[str] = []
    for chunk in _TOKEN_RE.findall(text or ""):
        if re.fullmatch(r"[一-龥]+", chunk):
            tokens.extend(list(chunk))
        else:
            tokens.append(chunk.lower())
    return tokens


@dataclass
class RetrievalHit:
    doc_id: str
    category: str
    title: str
    text: str
    score: float
    tags: List[str] = field(default_factory=list)


class Retriever:
    """词袋 TF 检索器：内置语料 + 可选外部文档注入。

    替换为真实 RAG 时：把 `_tf_vector` 换成 embedding 向量，`search` 换成向量距离，
    语料来源可改为向量库查询；对外 `search` 签名保持不变。
    """

    def __init__(self, docs: Optional[List[Dict[str, object]]] = None):
        self._docs: List[Dict[str, object]] = list(docs or DEFAULT_DOCS)
        self._vocab: List[str] = []
        self._doc_vectors: List[Dict[str, float]] = []
        self._index()

    def _index(self) -> None:
        vocab_set: set[str] = set()
        for doc in self._docs:
            vocab_set.update(
                _tokenize(str(doc["text"]))
                + _tokenize(" ".join(str(t) for t in doc.get("tags", [])))
            )
        self._vocab = sorted(vocab_set)
        self._doc_vectors = [self._tf_vector(self._doc_tokens(doc)) for doc in self._docs]

    @staticmethod
    def _doc_tokens(doc: Dict[str, object]) -> List[str]:
        return _tokenize(str(doc["text"])) + _tokenize(
            " ".join(str(t) for t in doc.get("tags", []))
        )

    @staticmethod
    def _tf_vector(tokens: List[str]) -> Dict[str, float]:
        tf: Dict[str, float] = {}
        for tok in tokens:
            tf[tok] = tf.get(tok, 0.0) + 1.0
        return tf

    @staticmethod
    def _cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
        if not a or not b:
            return 0.0
        common = set(a) & set(b)
        dot = sum(a[k] * b[k] for k in common)
        norm_a = math.sqrt(sum(v * v for v in a.values()))
        norm_b = math.sqrt(sum(v * v for v in b.values()))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    def add_doc(self, doc: Dict[str, object]) -> None:
        """追加外部文档（如设备手册、FAQ），随后重建索引。"""
        self._docs.append(doc)
        self._index()

    def _scored(self, q_vec: Dict[str, float]) -> List[tuple[float, Dict[str, object]]]:
        scored: List[tuple[float, Dict[str, object]]] = []
        for doc, vec in zip(self._docs, self._doc_vectors):
            scored.append((self._cosine(q_vec, vec), doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored

    def search(self, query: str, top_k: int = 3, category: Optional[str] = None) -> List[RetrievalHit]:
        q_vec = self._tf_vector(_tokenize(query))
        hits: List[RetrievalHit] = []
        for score, doc in self._scored(q_vec):
            if category and doc.get("category") != category:
                continue
            if score <= 0:
                continue
            hits.append(RetrievalHit(
                doc_id=str(doc["id"]),
                category=str(doc["category"]),
                title=str(doc["title"]),
                text=str(doc["text"]),
                score=round(score, 4),
                tags=[str(t) for t in doc.get("tags", [])],
            ))
            if len(hits) >= top_k:
                break
        return hits

    def context_block(self, query: str, top_k: int = 3) -> str:
        """拼成可注入规划上下文的纯文本块（带来源标题与得分）。"""
        hits = self.search(query, top_k=top_k)
        if not hits:
            return ""
        lines = ["[检索上下文]"]
        for h in hits:
            lines.append(f"- {h.title}（{h.category}，score={h.score}）：{h.text}")
        return "\n".join(lines)
