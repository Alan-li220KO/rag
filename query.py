import pickle
import jieba
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from langchain_ollama import ChatOllama
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import EnsembleRetriever
from langchain_core.documents import Document
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough

from config import DB_DIR, EMBED_MODEL

def get_rag_chain():
    # 1. 初始化模型
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    llm = ChatOllama(model="qwen3.5:9b", temperature=0.3,reasoning=False) # 建议用 7B 或 14B 模型生成
    
    vectorstore = Chroma(
        collection_name="rag",
        embedding_function=embeddings,
        persist_directory=str(DB_DIR / "chroma"),
    )
    
    # 2. 重建混合检索器
    stored = vectorstore.get(include=["documents", "metadatas"])
    bm25_docs = [Document(page_content=t, metadata=m) for t, m in zip(stored["documents"], stored["metadatas"])]
    
    bm25_retriever = BM25Retriever.from_documents(
        bm25_docs, k=5, 
        preprocess_func=lambda text: list(jieba.cut_for_search(text))
    )
    hybrid_retriever = EnsembleRetriever(
        retrievers=[bm25_retriever, vectorstore.as_retriever(search_kwargs={"k": 5})],
        weights=[0.3, 0.7], # 明天就用你测出的最优比例
    )

    # 3. 核心逻辑：子块检索 -> 父块去重回捞 -> 绝对路径处理
    def get_parent_context(query):
        results = hybrid_retriever.invoke(query)
        
        # 提取 parent_id 去重
        pids = list(dict.fromkeys([
            doc.metadata.get("parent_id") for doc in results 
            if doc.metadata.get("parent_id")]))[:3] # 只取前 3 个父块，防止上下文爆炸
        
        contexts = []
        for pid in pids:
            with open(DB_DIR / "parent_store" / f"{pid}.pkl", "rb") as f:
                parent_doc = pickle.load(f)
                # 【关键】把 Markdown 里的 images/xxx.png 替换为真实存在的绝对路径，防止前端图片裂开
                # 假设图片存在 md/images 下
                text = parent_doc.page_content
                contexts.append(text)
                
        return "\n\n---\n\n".join(contexts)

    
        # 5. 核心修改：静默过滤，直接输出最终结果
    prompt = PromptTemplate.from_template("""
你是一个极其专业的技术问答助手。请严格遵循以下指令：

【内部处理规则】（绝对禁止在回答中输出这些思考过程）：
1. 在内部评估提供的【参考资料】，如果资料排版错乱、内容残缺、自相矛盾或与问题无关，请在脑海中直接抛弃它。
2. 如果资料不可用，请立刻调用你的通用知识给出最准确的答案。

【输出规则】（必须严格遵守）：
1. **绝对禁止**输出“根据提供的资料”、“虽然资料中...”、“结合通用知识补充”等解释性废话。
2. **直接给出最终答案**，就像你本来就知道一样。不要暴露你的判断过程。
3. 如果答案中包含层级、步骤，请直接用 Markdown 列表（1. 2. 3.）输出。
4. 如果参考了资料中的图片路径（images/xxx.png），请直接在对应位置输出 `![图片](images/xxx.png)`。

【参考资料】：
{context}

【用户问题】：
{question}
""")

    rag_chain = (
        {"context": lambda x: get_parent_context(x), "question": RunnablePassthrough()}
        | prompt
        | llm
        | StrOutputParser()
    )
    
    return rag_chain