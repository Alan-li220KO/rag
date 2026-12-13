"""本地 RAG 知识库 Web 服务（FastAPI + 原生前端）。

启动：python app.py        然后浏览器打开 http://127.0.0.1:8000
或：  uvicorn app:app --reload

接口：
  GET  /                  前端页面
  GET  /api/health        服务/索引状态
  GET  /api/suggestions   示例问题
  POST /api/chat          {"question": "..."} -> SSE 流
        event: sources  data: {items: [{id, source, chunk_index, content}], relevant}
                        relevant=false 表示路由判断不需要查知识库
        event: token    data: {"t": "..."}
        event: error    data: {"message": "..."}
        event: done     data: {prompt_tokens, output_tokens, done_reason, num_ctx, truncated, ...}
  GET  /images/<name>     知识库图片
"""
from __future__ import annotations

import json
import random
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from config import BASE_DIR, IMAGES_DIR, LLM_MODEL, MD_DIR, SERVER_HOST, SERVER_PORT
from rag_service import rag_service

STATIC_DIR = BASE_DIR / "static"


def _warm_up_quietly() -> None:
    try:
        rag_service.warm_up()
        print("✅ 检索索引已就绪")
    except Exception as e:
        print(f"⚠️ 检索索引初始化失败：{e}")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # 后台预热：页面可以先打开，索引在后台构建
    threading.Thread(target=_warm_up_quietly, daemon=True).start()
    yield


app = FastAPI(title="本地 RAG 知识库", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)


def sse(event: str, data) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def friendly_error(e: Exception) -> str:
    msg = str(e)
    low = msg.lower()
    if "connect" in low or "connection refused" in low or "11434" in low:
        return "连接不上 Ollama。请确认 Ollama 已启动（ollama serve），然后重试。"
    if "not found" in low and "model" in low:
        return f"Ollama 中找不到模型。请先运行 ollama pull {LLM_MODEL}。"
    return msg or e.__class__.__name__


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    return {"ready": rag_service.ready, "error": rag_service.error, "model": LLM_MODEL}


@app.get("/api/suggestions")
async def suggestions(n: int = 4):
    path = MD_DIR / "simple-question.json"
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
        qs = [it["question"] for it in items if it.get("question")]
    except Exception:
        qs = []
    return {"questions": random.sample(qs, min(n, len(qs)))}


@app.post("/api/chat")
async def chat(req: ChatRequest, request: Request):
    question = req.question.strip()
    if not question:
        raise HTTPException(400, "问题不能为空")

    async def stream():
        try:
            r = await run_in_threadpool(rag_service.retrieve, question)
        except Exception as e:
            yield sse("error", {"message": f"检索失败：{friendly_error(e)}"})
            return
        sources = r.sources
        yield sse("sources", {
            "items": [s.to_dict() for s in sources],
            "relevant": r.relevant,
        })

        stats: dict = {}
        try:
            async for token in rag_service.astream_answer(question, sources, stats):
                if await request.is_disconnected():  # 前端点了“停止”
                    return
                yield sse("token", {"t": token})
        except Exception as e:
            yield sse("error", {"message": f"生成失败：{friendly_error(e)}"})
            return
        yield sse("done", stats)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    print(f"🚀 打开 http://{SERVER_HOST}:{SERVER_PORT}")
    uvicorn.run(app, host=SERVER_HOST, port=SERVER_PORT)
