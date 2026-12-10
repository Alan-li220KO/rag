"""初始化空的向量数据库。"""
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from langchain_classic.storage import LocalFileStore, create_kv_docstore
from config import DB_DIR, EMBED_MODEL

def init():
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)

    # 1. 向量库：使用 collection_configuration 设置 HNSW 距离度量为 cosine
    Chroma(
        collection_name="rag",
        embedding_function=embeddings,
        persist_directory=str(DB_DIR / "chroma"),
        collection_configuration={
            "hnsw": {
                "space": "cosine"
            }
        },
    )
    print("✅ Chroma 向量库初始化完成 (使用 collection_configuration)")

    # 2. 父文档库保持不变
    fs = LocalFileStore(str(DB_DIR / "parent_store"))
    create_kv_docstore(fs)
    print("✅ 父文档存储初始化完成")

if __name__ == "__main__":
    init()