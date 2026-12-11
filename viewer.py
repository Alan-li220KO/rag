import sys
import pickle
import json
from pathlib import Path

from config import DB_DIR

def view_parent_chunk(file_identifier: str):
    """
    读取并打印指定的父块内容。
    :param file_identifier: 可以是带 .pkl 后缀的文件名，也可以是纯 UUID
    """
    # 补全后缀
    if not file_identifier.endswith(".pkl"):
        file_identifier += ".pkl"
        
    parent_store_dir = DB_DIR / "parent_store"
    file_path = parent_store_dir / file_identifier

    if not file_path.exists():
        print(f"❌ 找不到指定的父块文件: {file_path}")
        print("请检查输入的 ID 是否正确。")
        return

    try:
        with open(file_path, "rb") as pf:
            # 反序列化，还原成 Document 对象
            doc = pickle.load(pf)
            
        print("\n" + "="*50)
        print(f"📄 父块 ID: {file_identifier.replace('.pkl', '')}")
        print("="*50)
        
        # 打印元数据 (用 JSON 格式化，方便阅读)
        print("📌 元数据 (Metadata):")
        print(json.dumps(doc.metadata, indent=2, ensure_ascii=False))
        
        # 打印文本内容
        print("-" * 50)
        print("📝 文本内容 (Page Content):")
        print(doc.page_content)
        print("="*50 + "\n")
        
        # 检查是否有图片路径残留
        if "images/" in doc.page_content:
            print("💡 提示: 该父块包含图片引用路径，你可以去 md/images 目录下查看对应的图片。")

    except Exception as e:
        print(f"❌ 读取失败: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python viewer.py <parent_id_or_filename>")
        print("示例: python viewer.py 4a2b3c-1234-5678-90ab-cdef12345678")
        print("提示: 你可以去 database/parent_store 目录下复制那个乱码文件名。")
        sys.exit(1)

    target_id = sys.argv[1]
    view_parent_chunk(target_id)