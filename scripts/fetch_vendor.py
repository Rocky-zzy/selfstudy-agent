# -*- coding: utf-8 -*-
"""把公式依赖下载到本地（离线可用）。

背景：cdn.jsdelivr.net / unpkg / bootcdn 在这台机器上不可达；已验证可达的是
registry.npmmirror.com、fastly.jsdelivr.net、cdnjs.cloudflare.com。
所以不引 CDN，改为把包下载并解到 platform/static/vendor/。

用法：
    python scripts/fetch_vendor.py           # 缺什么补什么
    python scripts/fetch_vendor.py --force   # 全部重下
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "platform" / "static" / "vendor"

KATEX = {"name": "katex", "version": "0.16.11",
         "tar": "https://registry.npmmirror.com/katex/-/katex-{v}.tgz",
         "files": ["dist/katex.min.css", "dist/katex.min.js"],
         "dirs": ["dist/fonts", "dist/contrib"]}

MATHLIVE = {"name": "mathlive", "version": "0.111.1",
            "tar": "https://registry.npmmirror.com/mathlive/-/mathlive-{v}.tgz",
            "files": ["mathlive.min.js", "mathlive-fonts.css"],
            "dirs": ["fonts"]}


def fetch(url: str, dst: Path) -> None:
    print("  GET", url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, dst.open("wb") as f:
        shutil.copyfileobj(r, f)


def install(pkg: dict, force: bool) -> bool:
    out = VENDOR / pkg["name"]
    marker = out / Path(pkg["files"][0]).name
    if marker.exists() and not force:
        print(pkg["name"], "已存在，跳过")
        return True
    print(pkg["name"], pkg["version"])
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tgz = Path(td) / "pkg.tgz"
        try:
            fetch(pkg["tar"].format(v=pkg["version"]), tgz)
        except Exception as e:
            print("  下载失败：", type(e).__name__, e)
            return False
        with tarfile.open(tgz) as tf:
            tf.extractall(td)
        src = Path(td) / "package"
        for rel in pkg["files"]:
            s = src / rel
            if s.exists():
                shutil.copy2(s, out / Path(rel).name)
        for rel in pkg["dirs"]:
            s = src / rel
            if s.is_dir():
                d = out / Path(rel).name
                if d.exists():
                    shutil.rmtree(d)
                shutil.copytree(s, d)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print("  ->", out, "%.1f MB" % (size / 1e6))
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    VENDOR.mkdir(parents=True, exist_ok=True)
    ok = install(KATEX, a.force) and install(MATHLIVE, a.force)
    print("完成" if ok else "有不完整项")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
