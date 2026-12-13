"""把 KaTeX 下载到 static/vendor/katex，之后公式渲染不再依赖外网。

用法：python tools/fetch_katex.py
"""
import io
import tarfile
import urllib.request
from pathlib import Path

VERSION = "0.16.11"
URL = f"https://registry.npmjs.org/katex/-/katex-{VERSION}.tgz"
DEST = Path(__file__).resolve().parent.parent / "static" / "vendor" / "katex"


def main() -> None:
    print(f"下载 {URL} ...")
    data = urllib.request.urlopen(URL, timeout=60).read()
    DEST.mkdir(parents=True, exist_ok=True)
    n = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile() or not m.name.startswith("package/dist/"):
                continue
            rel = m.name[len("package/dist/"):]
            if rel in ("katex.min.js", "katex.min.css") or rel.startswith("fonts/"):
                out = DEST / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(tar.extractfile(m).read())
                n += 1
    print(f"✅ 已写入 {n} 个文件到 {DEST}")


if __name__ == "__main__":
    main()
