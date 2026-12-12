import json
import sys
import pickle
import jieba
from langchain_chroma import Chroma
from langchain_classic.retrievers import BM25Retriever, EnsembleRetriever
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings, OllamaLLM

from config import DB_DIR, EMBED_MODEL, EVAL_DATASET_PATH

judge_llm = OllamaLLM(model="qwen3.5:9b", temperature=0.1)
def chinese_preprocess(text):
        # cut_for_search 模式会把长词再次切分，提高召回率
        return list(jieba.cut_for_search(text))


def llm_judge(chunk_text: str, exact_text: str) -> bool:
    """
    纯本地大模型裁判：
    判断检索到的块是否包含标准答案的语义。
    """
    chunk_snippet = chunk_text[:1200]
    
    prompt = f"""你是一个严格的信息检索评估员。
                请判断【检索文本】中，是否包含了【标准原文】的核心语义或对应答案。
                如果包含，请只回复：YES
                如果不包含，请只回复：NO

                【标准原文】：{exact_text}
                【检索文本】：{chunk_snippet}
                请严格按照要求回复 YES 或 NO，不要添加任何其他内容。"""
    try:
        response = judge_llm.invoke(prompt).strip().upper()
        return "YES" in response
    except Exception as e:
        print(f"      ⚠️ 裁判模型调用失败: {e}")
        return False


def check_hit(retrieved_docs, expected_source, exact_text, top_k=5):
    """
    纯模型判定函数：
    遍历前 top_k 个结果，调用模型判断是否命中。命中则返回排名，否则返回 0。
    """
    seen_pids = set()
    for rank, doc in enumerate(retrieved_docs[:top_k]):
        # 1. 先看文件名对不对 (这一步是极快的字符串比对，必须保留，防止跨文档串味)
        doc_source = doc.metadata.get("source", "")
        if expected_source not in doc_source:
            continue
        # 打上过程日志，让你知道它没死，只是在干活
        pid = doc.metadata.get("parent_id")
        if not pid or pid in seen_pids:
            continue
        seen_pids.add(pid)
        print(f"      [🤖 正在呼叫裁判判定 Top-{rank+1}...]", end="", flush=True)    
        # 2. 交给本地大模型判断语义
        with open(DB_DIR / "parent_store" / f"{pid}.pkl", "rb") as f:
            parent_text = pickle.load(f).page_content
        if llm_judge(parent_text, exact_text):
            return rank + 1  # 命中，返回排名
            
    return 0  # 未命中


def run_evaluation():
    if not EVAL_DATASET_PATH.exists():
        print(f"❌ 找不到测试集文件: {EVAL_DATASET_PATH}")
        sys.exit(1)
        
    with open(EVAL_DATASET_PATH, "r", encoding="utf-8") as f:
        dataset = json.load(f)
        
    total_questions = len(dataset)
    hit_1_count, hit_3_count, hit_5_count = 0, 0, 0
    
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    vectorstore = Chroma(
        collection_name="rag",
        embedding_function=embeddings,
        persist_directory=str(DB_DIR / "chroma"),
    )
    stored = vectorstore.get(include=["documents", "metadatas"])
    documents = stored.get("documents") or []
    metadatas = stored.get("metadatas") or []
    if not documents:
        print("❌ Chroma 向量库为空，无法构建 BM25 索引。")
        sys.exit(1)

    bm25_docs = [
        Document(page_content=text, metadata=metadata or {})
        for text, metadata in zip(documents, metadatas)
    ]
    hybrid_retriever = EnsembleRetriever(
        retrievers=[
            BM25Retriever.from_documents(bm25_docs, k=5, preprocess_func=chinese_preprocess),
            vectorstore.as_retriever(search_kwargs={"k": 5}),
        ],
        weights=[0.3, 0.7],
    )
    print(f"🚀 开始纯模型裁判测试，共 {total_questions} 道题...")
    print("⚠️ 提示：纯大模型判定速度较慢，请耐心等待...\n")
    
    for i, item in enumerate(dataset):
        q = item["question"]
        expected_source = item["context_quote"]["source"]
        exact_text = item["context_quote"]["exact_text"]
        
        results = hybrid_retriever.invoke(q)
        
        # 接收返回的排名
        hit_rank = check_hit(results, expected_source, exact_text, top_k=5)
        
        if hit_rank == 1:
            hit_1_count += 1
            hit_3_count += 1
            hit_5_count += 1
            print(f"✅ [{i+1}/{total_questions}] Top-1 | {q}")
        elif hit_rank in (2, 3):
            hit_3_count += 1
            hit_5_count += 1
            print(f"🟡 [{i+1}/{total_questions}] Top-{hit_rank} | {q}")
        elif hit_rank in (4, 5):
            hit_5_count += 1
            print(f"🟠 [{i+1}/{total_questions}] Top-{hit_rank} | {q}")
        else:
            print(f"❌ [{i+1}/{total_questions}] MISS! | {q}")

    print("\n" + "="*50)
    print("📊 RAG 召回率测试报告 (纯大模型裁判版)")
    print("="*50)
    print(f"测试样本总数: {total_questions}")
    print("-" * 50)
    if total_questions > 0:
        print(f"🎯 Hit Rate @ 1: {(hit_1_count / total_questions) * 100:.2f}%")
        print(f"🎯 Hit Rate @ 3: {(hit_3_count / total_questions) * 100:.2f}%")
        print(f"🎯 Hit Rate @ 5: {(hit_5_count / total_questions) * 100:.2f}%")
    print("="*50)

if __name__ == "__main__":
    run_evaluation()