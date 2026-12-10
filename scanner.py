import json
import hashlib
import sys
from pathlib import Path
from config import DOCS_DIR, RECORD_FILE


def get_hash(file_path: Path) -> str:
    with open(file_path, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


def load_json() -> dict:
    if not RECORD_FILE.exists():
        RECORD_FILE.parent.mkdir(parents=True, exist_ok=True)
        RECORD_FILE.write_text("{}", encoding="utf-8")
        return {}
        
    try:
        return json.loads(RECORD_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print(f"\n❌ 历史记录文件已损坏: {RECORD_FILE}")
        print("为了保护数据，程序已安全终止。请修复或删除该文件。\n")
        sys.exit(1)


def scan() -> list[Path]:
    records = load_json()
    new_files = []
    
    for f in DOCS_DIR.rglob("*"):
        if f.is_file() and f.suffix.lower() in (".pdf", ".txt"):
            file_key = str(f.absolute())
            if file_key not in records or records[file_key] != get_hash(f):
                new_files.append(f)
                
    return new_files


def mark(file_paths: list[Path]):
    records = load_json()
    for f in file_paths:
        records[str(f.absolute())] = get_hash(f)
        
    RECORD_FILE.write_text(
        json.dumps(records, indent=2, ensure_ascii=False), 
        encoding="utf-8"
    )


if __name__ == "__main__":
    pending_files = scan()
    
    if not pending_files:
        print("✅ 没有发现新文件。")
    else:
        print(f"📦 发现 {len(pending_files)} 个待处理文件：")
        for file in pending_files:
            print(f"  - {file.name}")