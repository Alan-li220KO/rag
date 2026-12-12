"""全局配置。"""
from pathlib import Path

BASE_DIR = Path(__file__).parent
DOCS_DIR = BASE_DIR / "docs"
MD_DIR = BASE_DIR / "md"
IMAGES_DIR = MD_DIR / "images"
DB_DIR = BASE_DIR / "database"
RECORD_FILE = BASE_DIR / "processed_files.json"
EVAL_DATASET_PATH= MD_DIR / "hard-question.json"

# 确保目录存在
for d in [DOCS_DIR, MD_DIR, IMAGES_DIR, DB_DIR]:
    d.mkdir(parents=True, exist_ok=True)

EMBED_MODEL = "bge-m3"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
