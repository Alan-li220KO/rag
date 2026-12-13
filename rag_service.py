"""RAG 服务层：检索器只构建一次，检索与生成拆开，便于前端展示引用来源。

query.py 中的 get_rag_chain() 保持不变，供 eval.py 等脚本继续使用。
"""
from __future__ import annotations

import pickle
import threading
from dataclasses import dataclass, asdict
from typing import AsyncIterator

import jieba
from langchain_chroma import Chroma
from langchain_classic.retrievers import EnsembleRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_core.prompts import PromptTemplate
from langchain_ollama import ChatOllama, OllamaEmbeddings

from config import (
    BM25_WEIGHT, DB_DIR, EMBED_MODEL, KB_DESCRIPTION, LLM_MAX_TOKENS, LLM_MODEL,
    LLM_NUM_CTX, LLM_TEMPERATURE, MAX_PARENTS, RETRIEVE_K,
)

# 路由：让模型先判断这个问题需不需要查知识库
PROMPT_ROUTER = PromptTemplate.from_template("""
你负责判断用户的输入是否需要查询知识库。

【知识库内容】：{kb}

判断规则：
- 输入是在问知识库所覆盖领域的知识（概念、原理、协议、计算、图表等），回答 RAG。
- 输入是寒暄、闲聊、致谢、询问你是谁，或者问的是与知识库领域无关的事情，回答 CHAT。
- 拿不准时回答 RAG。

只输出 RAG 或 CHAT 这一个词，不要输出任何其他内容。

【用户输入】：
{question}
""")

# 不需要知识库时使用：不带参考资料，直接作答
PROMPT_GENERAL = PromptTemplate.from_template("""
你是一个专业、友好的助手。请直接回答用户的问题；如果是寒暄，就自然地简短回应。
如果答案中包含层级、步骤，请用 Markdown 列表输出；数学公式使用 LaTeX（行内 $...$，独立公式 $$...$$）。

【用户问题】：
{question}
""")

PROMPT = PromptTemplate.from_template("""
你是一位讲解《计算机网络》的老师，要用【参考资料】把用户的问题讲清楚、讲完整。

【内部处理规则】（不要在回答中输出这些思考过程）：
1. 先通读【参考资料】，找出所有与问题相关的内容：定义、原理、工作过程、公式、数值、例子、图片、与其他概念的区别和联系。
2. 资料中排版错乱、残缺或与问题无关的部分直接忽略；资料不足时用你的专业知识补全，但不要编造资料里的数值。

【回答结构】（每次都按这个结构，不要只回答一句话）：
1. 第一段：用一两句话直接回答问题的核心。
2. 展开讲解：把资料中与问题相关的内容都组织进来，包括原理或过程、关键公式及其中符号的含义、
   具体例子或数值、需要注意的条件和限制。有步骤或并列要点时用 Markdown 列表。
3. 相关知识：如果资料中提到了与问题紧密相关的概念、对比或易混点，简要补充说明它们之间的关系。
4. 资料中与问题相关的图片要放进回答，在对应位置输出 `![图片](images/xxx.png)`，路径保持和资料中完全一致。

【表达规则】：
1. 不要输出“根据提供的资料”“资料中提到”“结合通用知识补充”这类说明来源的话，像你本来就知道一样自然讲解。
2. 数学公式使用 LaTeX：行内公式写成 $...$，独立公式单独成行写成 $$...$$。
3. 只有当问题本身是简单的是非题或问一个具体数值时，才可以只用一两段回答；其他情况都要完整展开。

【参考资料】：
{context}

【用户问题】：
{question}
""")


@dataclass
class Source:
    id: str
    source: str
    chunk_index: int | None
    content: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Retrieval:
    sources: list[Source]
    relevant: bool           # 路由判断是否需要查知识库


class RAGService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._retriever: EnsembleRetriever | None = None
        self._llm: ChatOllama | None = None
        self._router: ChatOllama | None = None
        self.error: str | None = None

    # ---------- 生命周期 ----------
    @property
    def ready(self) -> bool:
        return self._retriever is not None

    def warm_up(self) -> None:
        """构建检索器（重建 BM25 较慢，所以只做一次）。线程安全，可重复调用。"""
        if self._retriever is not None:
            return
        with self._lock:
            if self._retriever is not None:
                return
            try:
                embeddings = OllamaEmbeddings(model=EMBED_MODEL)
                vectorstore = Chroma(
                    collection_name="rag",
                    embedding_function=embeddings,
                    persist_directory=str(DB_DIR / "chroma"),
                )
                stored = vectorstore.get(include=["documents", "metadatas"])
                if not stored["documents"]:
                    raise RuntimeError("知识库为空，请先运行 python ingest.py 导入文档")
                bm25_docs = [
                    Document(page_content=t, metadata=m)
                    for t, m in zip(stored["documents"], stored["metadatas"])
                ]
                bm25 = BM25Retriever.from_documents(
                    bm25_docs, k=RETRIEVE_K,
                    preprocess_func=lambda text: list(jieba.cut_for_search(text)),
                )
                self._retriever = EnsembleRetriever(
                    retrievers=[bm25, vectorstore.as_retriever(search_kwargs={"k": RETRIEVE_K})],
                    weights=[BM25_WEIGHT, 1 - BM25_WEIGHT],
                )
                # 显式设置上下文窗口：Ollama 默认只有 2048/4096，三段父块 + 提示词很容易超出，
                # 超出后会被静默截断，回答就会忽长忽短。路由和回答必须用同一个 num_ctx，
                # 否则 Ollama 每次切换都要重新加载模型。
                self._llm = ChatOllama(
                    model=LLM_MODEL, temperature=LLM_TEMPERATURE, reasoning=False,
                    num_ctx=LLM_NUM_CTX, num_predict=LLM_MAX_TOKENS,
                )
                # 路由用同一个模型，温度 0、最多输出几个 token，保证快且稳定
                self._router = ChatOllama(
                    model=LLM_MODEL, temperature=0, reasoning=False,
                    num_ctx=LLM_NUM_CTX, num_predict=8,
                )
                self.error = None
            except Exception as e:  # 记录下来给 /api/health 展示
                self.error = str(e)
                raise

    # ---------- 路由 ----------
    def needs_kb(self, question: str) -> bool:
        """用 PROMPT_ROUTER 让模型判断是否需要查知识库。输出无法识别时按需要处理。"""
        self.warm_up()
        reply = self._router.invoke(PROMPT_ROUTER.format(kb=KB_DESCRIPTION, question=question))
        answer = str(reply.content).strip().upper()
        return "CHAT" not in answer

    # ---------- 检索 ----------
    def retrieve(self, question: str) -> Retrieval:
        """先路由；需要知识库才做混合检索 -> parent_id 去重 -> 回捞父块。"""
        use_kb = self.needs_kb(question)
        print(f"[路由] {'RAG  查知识库' if use_kb else 'CHAT 直接回答'}：{question[:40]!r}")
        if not use_kb:
            return Retrieval(sources=[], relevant=False)
        return Retrieval(sources=self._fetch_parents(question), relevant=True)

    def _fetch_parents(self, question: str) -> list[Source]:
        results = self._retriever.invoke(question)
        pids = list(dict.fromkeys(
            d.metadata.get("parent_id") for d in results if d.metadata.get("parent_id")
        ))[:MAX_PARENTS]

        sources: list[Source] = []
        for pid in pids:
            path = DB_DIR / "parent_store" / f"{pid}.pkl"
            if not path.exists():
                continue
            with open(path, "rb") as f:
                doc: Document = pickle.load(f)
            sources.append(Source(
                id=pid,
                source=doc.metadata.get("source", "未知文档"),
                chunk_index=doc.metadata.get("chunk_index"),
                content=doc.page_content,
            ))
        return sources

    # ---------- 生成 ----------
    async def astream_answer(
        self, question: str, sources: list[Source], stats: dict | None = None,
    ) -> AsyncIterator[str]:
        """流式生成回答。结束后把 token 用量写进 stats（调用方传入的 dict），并在终端打印诊断信息。"""
        self.warm_up()
        if sources:
            context = "\n\n---\n\n".join(s.content for s in sources)
            prompt_text = PROMPT.format(context=context, question=question)
        else:
            prompt_text = PROMPT_GENERAL.format(question=question)

        meta: dict = {}
        out_chars = 0
        async for chunk in self._llm.astream(prompt_text):
            if chunk.content:
                out_chars += len(chunk.content)
                yield chunk.content
            # Ollama 在最后一个 chunk 里带上 prompt_eval_count / eval_count / done_reason
            info = getattr(chunk, "response_metadata", None) or {}
            if info.get("done") or "eval_count" in info:
                meta = info

        prompt_tokens = meta.get("prompt_eval_count")
        out_tokens = meta.get("eval_count")
        reason = meta.get("done_reason")
        if stats is not None:
            stats.update({
                "prompt_tokens": prompt_tokens, "output_tokens": out_tokens, "done_reason": reason,
                "num_ctx": LLM_NUM_CTX, "output_chars": out_chars,
                "truncated": reason == "length",
            })
        warn = ""
        if prompt_tokens and prompt_tokens >= LLM_NUM_CTX - 64:
            warn = "  ⚠️ 提示词占满上下文窗口，资料可能被截断，可调大 LLM_NUM_CTX"
        elif reason == "length":
            warn = "  ⚠️ 达到 LLM_MAX_TOKENS 上限被截断"
        print(f"[生成] 提示词 {prompt_tokens} / 窗口 {LLM_NUM_CTX} token，"
              f"输出 {out_tokens} token（{out_chars} 字），结束原因 {reason}{warn}")


rag_service = RAGService()
