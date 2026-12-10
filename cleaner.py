"""清洗原始文档并保存 Markdown 和解析出的图片。"""
import re
import base64
import hashlib
import sys
from pathlib import Path

from config import MD_DIR, IMAGES_DIR


def _parse_pdf(pdf_path: Path, ocr_mode: str = "txt") -> str:
    """调用 MinerU 解析 PDF (按需导入，避免纯 TXT 清洗时加载重模型)"""
    from mineru.parser import parse
    result = parse(
        str(pdf_path),
        tier="standard",
        image_analysis=False,
        ocr_mode=ocr_mode,
    )
    return result.markdown()


def _sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符"""
    return re.sub(r'[\\/*?:"<>|]', "_", name)


def _save_base64_images(md_text: str, stem: str) -> str:
    """剥离 Base64 图片存本地，保留原文图注，全局替换为本地路径"""
    # 匹配：图注、后缀、乱码。\s 允许匹配跨行的乱码
    pattern = re.compile(r'!\[(.*?)\]\(data:image/(.*?);base64,([A-Za-z0-9+/=\s]+?)\)', re.IGNORECASE)
    
    # 循环查找并替换每一张图片
    while True:
        match = pattern.search(md_text)
        if not match:
            break  # 找不到了，说明处理完了
            
        alt_text = match.group(1)                       # 原图注
        ext = match.group(2)                            # 图片后缀
        b64_data = re.sub(r'\s+', '', match.group(3))   # 擦除换行和空格的纯乱码
        
        # 生成唯一文件名并保存到硬盘
        img_hash = hashlib.md5(b64_data.encode("utf-8")).hexdigest()[:12]
        img_name = f"{stem}_{img_hash}.{ext}"
        (IMAGES_DIR / img_name).write_bytes(base64.b64decode(b64_data))
        
        # 替换为标准的相对路径 Markdown 语法
        new_markdown = f"![{alt_text}](images/{img_name})"
        md_text = pattern.sub(new_markdown, md_text, count=1)
        
    # 兜底：直接删除所有漏网的、连续 200 字符以上的裸 Base64 乱码
    cleaned_text = re.sub(r'[A-Za-z0-9+/=]{200,}', '', md_text)
    
    return cleaned_text


def clean_file(source: Path) -> Path:
    """核心调度函数：接收原文件，返回生成的 md 文件路径"""
    # 确保目录存在
    MD_DIR.mkdir(parents=True, exist_ok=True)
    IMAGES_DIR.mkdir(parents=True, exist_ok=True)

    suffix = source.suffix.lower()
    stem = _sanitize_filename(source.stem)
    output_path = MD_DIR / f"{stem}.md"

    # 根据文件类型走不同分支
    if suffix == ".txt":
        md_text = source.read_text(encoding="utf-8")
    elif suffix == ".pdf":
        raw_md = _parse_pdf(source, ocr_mode="txt")
        md_text = _save_base64_images(raw_md, stem)
    else:
        raise ValueError(f"不支持的文件类型: {suffix}")

    # 将清洗后的内容写入 MD 文件
    output_path.write_text(md_text, encoding="utf-8")
    return output_path


# CLI 测试入口
if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python cleaner.py <path_to_pdf_or_txt>")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    if not input_path.exists():
        print(f"❌ 文件不存在: {input_path}")
        sys.exit(1)

    try:
        md_path = clean_file(input_path)
        print(f"✅ 清洗完成: {md_path}")
    except Exception as e:
        print(f"❌ 清洗失败: {e}")
        sys.exit(1)