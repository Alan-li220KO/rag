from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings
from config import DB_DIR, EMBED_MODEL

def manual_test():
    print("🔌 正在连接向量数据库...")
    embeddings = OllamaEmbeddings(model=EMBED_MODEL)
    vectorstore = Chroma(
        collection_name="rag",
        embedding_function=embeddings,
        persist_directory=str(DB_DIR / "chroma"),
    )
    print("✅ 连接成功！输入问题开始检索（输入 'q' 退出）\n")
    
    while True:
        try:
            query = input("🔍 请输入问题: ").strip()
            if not query:
                continue
            if query.lower() in ['q', 'quit', 'exit']:
                print("👋 退出测试。")
                break
                
            # 执行 Top-5 检索
            results = vectorstore.similarity_search_with_score(query, k=5)
            
            if not results:
                print("⚠️ 没有找到任何结果。")
                continue
                
            print("\n" + "="*60)
            print(f"🎯 检索结果 (Top 5) | 提问: {query}")
            print("="*60)
            
            for rank, (doc, score) in enumerate(results):
                # 注意：Chroma 的 score 默认是 距离（L2），越小越相似；
                # 如果是 cosine 距离，也是越小越相似。
                meta = doc.metadata
                source = meta.get("source", "未知文件")
                chunk_idx = meta.get("chunk_index", "?")
                parent_id = meta.get("parent_id", "无")[:] + "..."
                
                print(f"\n🏆 【第 {rank+1} 名】 (距离分数: {score:.4f})")
                print(f"📁 来源: {source} | 大块序号: {chunk_idx} | 父块ID: {parent_id}")
                print("-" * 60)
                
                # 打印文本内容（如果太长可以截断，这里保留完整以便查看）
                content = doc.page_content
                print(content)
                print("-" * 60)
                
        except KeyboardInterrupt:
            print("\n👋 强制退出测试。")
            break
        except Exception as e:
            print(f"\n❌ 发生错误: {e}\n")

if __name__ == "__main__":
    manual_test()