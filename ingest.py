"""串联扫描、清洗、切片和入库流程。"""
import uuid
import pickle
from pathlib import Path

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from config import DB_DIR, EMBED_MODEL
from scanner import scan, mark
from cleaner import clean_file


def ingest():
    # 1. 扫描新增文件
    new_files = scan()
    if not new_files:
        print("✅ 没有发现新文件，无需入库。")
        return

    print(f"📦 发现 {len(new_files)} 个待处理文件，开始执行流水线...\n")

    # 2. 初始化核心组件（放在循环外，避免重复加载模型）
    parent_store_dir = DB_DIR / "parent_store"
    parent_store_dir.mkdir(parents=True, exist_ok=True)

    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    vectorstore = Chroma(
        collection_name="rag",
        embedding_function=embeddings,
        persist_directory=str(DB_DIR / "chroma"),
        collection_metadata={"hnsw:space": "cosine"},
    )

    parent_splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
    child_splitter = RecursiveCharacterTextSplitter(chunk_size=200, chunk_overlap=30)

    # 3. 逐文件处理
    for f in new_files:
        print(f"🔍 正在处理: {f.name}")
        
        # 3.1 清洗文件，获取生成的 MD 路径并读取内容
        md_path = clean_file(f)
        text = md_path.read_text(encoding="utf-8")
        
        # 3.2 切分并建立父子映射
        parent_chunks = parent_splitter.split_text(text)
        
        child_docs_to_embed = []
        child_metas = []
        
        for idx, parent_text in enumerate(parent_chunks):
            # 跳过空块
            if not parent_text.strip():
                continue
                
            pid = str(uuid.uuid4())
            
            # 构建父块并序列化落盘
            parent_meta = {
                "source": f.name,
                "file_path": str(f.absolute()),
                "parent_id": pid,
                "chunk_index": idx
            }
            parent_doc = Document(page_content=parent_text, metadata=parent_meta)
            
            with open(parent_store_dir / f"{pid}.pkl", "wb") as pf:
                pickle.dump(parent_doc, pf)
                
            # 切分子块并打上标签
            children = child_splitter.split_text(parent_text)
            for child_idx, child_text in enumerate(children):
                if not child_text.strip():
                    continue
                    
                child_docs_to_embed.append(child_text)
                child_metas.append({
                    "source": f.name,
                    "file_path": str(f.absolute()),
                    "parent_id": pid,
                    "chunk_index": idx,
                    "sub_chunk": child_idx
                })

        # 3.3 分批写入 Chroma 数据库（防 Ollama 并发崩溃）
        batch_size = 64
        total = len(child_docs_to_embed)
        
        if total > 0:
            for i in range(0, total, batch_size):
                batch_texts = child_docs_to_embed[i:i+batch_size]
                batch_metas = child_metas[i:i+batch_size]
                vectorstore.add_texts(texts=batch_texts, metadatas=batch_metas)
        
        # 3.4 标记完成（如果中途崩溃，此步不会执行，保证下次重试）
        mark([f])
        print(f"✅ {f.name} 入库成功！(共生成 {total} 个子块)\n")

    print("🎉 所有新增文件处理完毕！")


if __name__ == "__main__":
    ingest()