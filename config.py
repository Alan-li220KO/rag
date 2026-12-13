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
LLM_MODEL = "qwen3.5:9b"
LLM_TEMPERATURE = 0.3
LLM_NUM_CTX = 8192        # 上下文窗口（token）。显存不够可降到 6144
LLM_MAX_TOKENS = 2048     # 单次回答最多生成多少 token

# 检索参数（Web 前端使用）
RETRIEVE_K = 5            # BM25 / 向量各自召回的子块数
BM25_WEIGHT = 0.3         # 混合检索中 BM25 权重，向量权重 = 1 - BM25_WEIGHT
MAX_PARENTS = 3           # 送入大模型的父块上限
# 知识库简介：写进路由提示词，模型据此判断一个问题要不要查知识库。
# 以后导入了别的资料，在这里补充一句即可。
KB_DESCRIPTION = "《计算机网络》教材，涵盖概述、物理层、数据链路层、网络层等章节的概念、协议、公式与图表"

# Web 服务
SERVER_HOST = "127.0.0.1"
SERVER_PORT = 8000
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
