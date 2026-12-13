# 本地多模态 RAG 知识库

一个完全在本机运行的知识库问答系统。把 PDF 教材放进 `docs/`，导入后就能在浏览器里提问；回答会结合教材原文生成，并在下方列出引用的原文段落，原文里的图片、公式和表格都能正常显示。

当前导入的语料是《计算机网络》教材的第 1 至第 4 章。

## 功能

- **混合检索**：BM25 关键词检索（jieba 分词）和 bge-m3 向量检索按 3:7 加权融合。
- **父子块**：用 200 字的小块做检索，命中后取回所在的 1000 字大块交给模型，检索更准，上下文也更完整。
- **自动判断要不要查资料**：提问前先让模型判断问题是否属于知识库范围；寒暄和无关问题直接回答，不检索。
- **引用来源**：每条回答下方可以展开查看引用了哪几段原文，标注文件名和段号。
- **多模态渲染**：支持图片、LaTeX 公式（KaTeX）和 MinerU 生成的 HTML 表格（含合并单元格）。
- **对话操作**：流式输出，支持停止生成（也可以按 Esc）、复制和重新生成。
- **增量导入**：按文件 MD5 记录处理进度，只处理新增或修改过的文档。

## 环境要求

- Python 3.10 或更高版本
- [Ollama](https://ollama.com)，并拉取两个模型：

  ```
  ollama pull bge-m3
  ollama pull qwen3.5:9b
  ```

- [MinerU](https://github.com/opendatalab/MinerU)：用于把 PDF 解析成 Markdown。只在导入 PDF 时需要，安装方式请按其官方文档。

## 快速开始

```
pip install -r requirements.txt

# 1. 把 PDF 或 TXT 放进 docs/，然后导入
python ingest.py

# 2. 启动 Web 服务
python app.py
```

浏览器打开 http://127.0.0.1:8000 即可提问。页面右上角显示“已就绪”后，索引就加载完成了。

公式渲染库 KaTeX 默认从网上加载。如果要在断网环境使用，先运行一次：

```
python tools/fetch_katex.py
```

## 处理流程

```mermaid
graph TD
    A[PDF / TXT 源文件] -->|MinerU 解析| B(多模态 Markdown)
    B -->|Base64 剥离 & 正则清洗| C(纯净本地图文)

    C -->|Recursive 切分| D{父子文档构建}
    D -->|子块 200字| E[(ChromaDB 向量库)]
    D -->|父块 1000字| F[(parent_store 本地存储)]

    G[用户提问] --> R{路由判断}
    R -->|CHAT 寒暄/无关| K
    R -->|RAG 知识库问题| H{混合检索 Hybrid}
    E -->|Vector 语义| H
    E -->|BM25 关键词| H

    H -->|RRF 融合| I[Top-K 子块]
    I -->|parent_id 回捞| F
    F -->|完整父块上下文| J[Prompt 组装]

    J --> K[Ollama 本地大模型]
    K -->|SSE 流式输出| L[Web 前端界面]
    L -->|图片 / KaTeX 公式 / HTML 表格| M[图文渲染 + 引用来源]
```

## 目录结构

| 路径 | 说明 |
|---|---|
| `app.py` | Web 服务入口（FastAPI），提供页面和问答接口 |
| `rag_service.py` | 路由、检索和生成逻辑，以及三份提示词 |
| `config.py` | 所有可调参数 |
| `static/` | 前端页面：`index.html`、`app.js`、`markdown.js`（Markdown/公式/表格渲染）、`style.css` |
| `ingest.py` | 导入流水线：扫描、清洗、切块、写库 |
| `scanner.py` | 扫描 `docs/`，按 MD5 找出待处理文件 |
| `cleaner.py` | 调用 MinerU 解析 PDF，把内嵌的 base64 图片存为文件 |
| `init_db.py` | 初始化空数据库（可选，`ingest.py` 会自动建库） |
| `eval.py` | 检索召回率评测，用本地模型判定是否命中，输出 Hit@1/3/5 |
| `test_retrieval.py` | 命令行交互式测试向量检索 |
| `viewer.py` | 按 ID 查看某个父块的内容：`python viewer.py <parent_id>` |
| `tools/fetch_katex.py` | 下载 KaTeX 到本地，用于离线渲染公式 |
| `docs/` | 原始文档（PDF/TXT） |
| `md/` | 解析后的 Markdown、图片，以及评测题 `simple-question.json`、`hard-question.json` |
| `database/` | Chroma 向量库和父块存储 |
| `processed_files.json` | 已导入文件的 MD5 记录 |

## 配置

参数都在 `config.py` 里，修改后重启 `app.py` 生效。

| 参数 | 默认值 | 说明 |
|---|---|---|
| `LLM_MODEL` | `qwen3.5:9b` | 生成回答和路由判断用的模型 |
| `EMBED_MODEL` | `bge-m3` | 向量模型，更换后需要重新导入 |
| `LLM_TEMPERATURE` | `0.3` | 回答的随机程度 |
| `LLM_NUM_CTX` | `8192` | 上下文窗口。太小会截断资料导致回答变短；显存不够可降到 6144 |
| `LLM_MAX_TOKENS` | `2048` | 单次回答的最大长度 |
| `RETRIEVE_K` | `5` | BM25 和向量检索各召回几个子块 |
| `BM25_WEIGHT` | `0.3` | BM25 权重，向量权重为 1 减去它 |
| `MAX_PARENTS` | `3` | 最多把几段父块交给模型 |
| `KB_DESCRIPTION` | 计算机网络教材… | 知识库简介，路由判断靠它决定要不要查资料。导入新资料后补充一句 |
| `SERVER_HOST` / `SERVER_PORT` | `127.0.0.1` / `8000` | 服务地址。要让局域网访问，把 HOST 改成 `0.0.0.0` |

## 常见问题

**页面提示连不上 Ollama**：确认 Ollama 已启动（`ollama serve`），并且已经拉取了上面两个模型。

**页面提示知识库为空**：先把文档放进 `docs/`，再运行 `python ingest.py`。

**回答忽长忽短**：看运行 `app.py` 的终端，每次回答后会打印一行 `[生成] 提示词 X / 窗口 8192 token…`。如果提示词接近窗口大小，说明资料被截断了，调大 `LLM_NUM_CTX`。

**问题被当成闲聊、没有查资料**：终端里会打印 `[路由] CHAT …`。把 `config.py` 里的 `KB_DESCRIPTION` 写得更具体，或者调整 `rag_service.py` 里的 `PROMPT_ROUTER`。

**想重新导入某个文档**：在 `processed_files.json` 里删掉对应记录，再运行 `python ingest.py`。注意这样不会删除这个文档旧的数据块；要彻底重建，删掉 `database/` 和 `processed_files.json` 后重新导入全部文档。

**评测检索效果**：`python eval.py` 默认使用 `md/hard-question.json`，可以在 `config.py` 的 `EVAL_DATASET_PATH` 里切换。注意 `eval.py` 里的检索参数是单独写死的，修改 `config.py` 不会影响它。
