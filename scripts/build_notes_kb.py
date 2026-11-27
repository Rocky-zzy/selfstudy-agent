# -*- coding: utf-8 -*-
"""从 "Math for ai/" 的手写课件 PDF 提取内容，建可追溯知识库。

背景：这些 PDF 每页是一整张手写扫描图（无文本层、无嵌入字体），
PyMuPDF 取不到任何字符，只能渲染后做视觉转写。做法沿用
_archive/legacy_scripts/transcribe_pages.py（DeepSeek 视觉接口逐页转写），
差别是输入换成了新的手写笔记、输出换到 data/kb_mathforai/。

用法：
    python scripts/build_notes_kb.py                # 渲染 + 转写（可断点续跑）
    python scripts/build_notes_kb.py --transcribe   # 只转写已有图片
    python scripts/build_notes_kb.py --build        # 只汇总 chunks/raw/manifest
    python scripts/build_notes_kb.py l04 l05        # 只跑指定讲

产物（都在 data/kb_mathforai/）：
    pages/<key>-pNN.png          渲染图（中间产物）
    transcripts/<key>-pNN.md     逐页转写（中间产物，可复用）
    chunks.jsonl                 一行 = 课件一页（主产物）
    raw/<pdf名>.md               逐文件逐页纯文本（便于人工查阅）
    manifest.json                清单：页数、字符数、失败页
"""
from __future__ import annotations

import base64
import json
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import fitz
from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "Math for ai"
OUT = ROOT / "data" / "kb_mathforai"
PNG_DIR = OUT / "pages"
TR_DIR = OUT / "transcripts"
RAW_DIR = OUT / "raw"

DPI = 150
WORKERS = 4
MAX_ATTEMPTS = 3
MAX_TOKENS = 16384
MODEL = "deepseek-flash"
# 这个模型默认带 thinking；在密集手写页上 reasoning 会吃满 max_tokens，
# content 变成空串（finish_reason=length）。转写不需要思考，显式关掉。
THINK_OFF = {"thinking": {"type": "disabled"}}

# PDF 文件名 -> (chunk 前缀, 讲次, 讲标题)
FILES = {
    "Note 01 AIAA2711 Affine Space and its Generation.pdf": (
        "l01", "L01", "Affine Space and its Generation"),
    "Note 02 AIAA2711 Analytic Geometry 1.pdf": (
        "l02", "L02", "Analytic Geometry 1: Norm, Inner Product and Positive Definite"),
    "Note 03 AIAA2711 Analytic Geometry 3.pdf": (
        "l03", "L03", "Analytic Geometry 3: Projection of Vector"),
    "Note 04 AIAA2711 Matrix Decomposition 1.pdf": (
        "l04", "L04", "Matrix Decomposition 1: Eigen-decomposition and SVD"),
    "Note 04 AIAA2711 Supplemental Material Full rank and defective.pdf": (
        "l04s1", "L04", "Supp. Material: Full rank and defective"),
    "Note 04 Supplemental Material AIAA2711 Matrix approximation and cholesky approximation.pdf": (
        "l04s2", "L04", "Supp. Material: Matrix approximation and Cholesky approximation"),
    "Note 05 AIAA2711 Differential and Gradient.pdf": (
        "l05", "L05", "Differential and Gradient"),
    "Note 06 Backpropagation and Automatic Differentiation.pdf": (
        "l06", "L06", "Backpropagation and Automatic Differentiation"),
    "Note 07 Optimization.pdf": (
        "l07", "L07", "Optimization"),
    "Note 08 Probability and Distribution.pdf": (
        "l08", "L08", "Probability and Distribution"),
    "Note 09 Information Theory.pdf": (
        "l09", "L09", "Information Theory"),
}

PROMPT = r"""You are transcribing ONE page of handwritten lecture notes for the course "AIAA 2711 - Mathematics for AI" (linear algebra, vector calculus, optimization, backpropagation, probability, information theory).

Transcribe ALL handwriting faithfully in natural reading order, as markdown:
- Use LaTeX for mathematics. Use $...$ for inline math and $$...$$ for display math; do not use \( \) or \[ \].
- Write LaTeX with a single backslash as in a .tex file (\vec, \frac, \begin{bmatrix}); use \\ only as the matrix row break. Do not double backslashes.
- Keep matrices, subscripts, superscripts, fractions and summation indices exact.
- Keep numbering, bullet hierarchy, labels (Def./Thm./Remark/Example/Exercise), and arrows or derivations in their original place.
- If text is crossed out or overwritten, transcribe only the final corrected reading.
- Annotations written in another ink colour (marginal notes, Chinese explanations, "exercise 5 min" marks) are part of the content: keep them where they appear, wrapping Chinese annotations as (注: ...).
- Keep diagram placeholders minimal, e.g. [diagram: ...] only when a figure carries information that cannot be written as text.
- Do NOT translate, summarize, explain, or invent content. Do not add headings that are not on the page.
- Write [unreadable] for genuinely illegible words.
- Plain markdown only, no code fences around the whole answer."""

_lock = threading.Lock()


def load_key() -> str:
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("DEEPSEEK_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("DEEPSEEK_API_KEY not found in .env")


def targets() -> list[tuple[str, str, str, Path, int]]:
    out = []
    for fname, (key, lec, title) in FILES.items():
        path = SRC / fname
        if not path.exists():
            raise FileNotFoundError(path)
        doc = fitz.open(path)
        for pno in range(doc.page_count):
            out.append((key, lec, title, path, pno + 1))
        doc.close()
    return out


def render(pdf: Path, pno: int, out_png: Path) -> None:
    doc = fitz.open(pdf)
    pix = doc.load_page(pno - 1).get_pixmap(dpi=DPI)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    pix.save(str(out_png))
    doc.close()


def transcribe(client: OpenAI, png: Path) -> str:
    b64 = base64.b64encode(png.read_bytes()).decode()
    last = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            r = client.chat.completions.create(
                model=MODEL, max_tokens=MAX_TOKENS, extra_body=THINK_OFF,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url",
                     "image_url": {"url": "data:image/png;base64," + b64}},
                ]}],
            )
            txt = (r.choices[0].message.content or "").strip()
            if txt and r.choices[0].finish_reason != "length":
                return txt
            last = f"empty/truncated response (finish={r.choices[0].finish_reason})"
        except Exception as e:  # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, str(e)[:200])
        if attempt < MAX_ATTEMPTS:
            time.sleep(3 * attempt)
    raise RuntimeError(last)


def clean(t: str) -> str:
    t = t.replace("\u00a0", " ")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def do_transcribe(only: set[str] | None) -> None:
    todo = []
    for key, lec, title, pdf, pno in targets():
        if only and key not in only:
            continue
        png = PNG_DIR / f"{key}-p{pno:02d}.png"
        md = TR_DIR / f"{key}-p{pno:02d}.md"
        if md.exists() and md.stat().st_size > 20:
            continue
        todo.append((key, lec, title, pdf, pno, png, md))
    print(f"todo={len(todo)} workers={WORKERS}", flush=True)
    if not todo:
        return

    client = OpenAI(api_key=load_key(), base_url="https://api.deepseek.com", timeout=240.0)
    failures = []

    def work(item):
        key, lec, title, pdf, pno, png, md = item
        if not png.exists():
            render(pdf, pno, png)
        try:
            txt = clean(transcribe(client, png))
        except Exception as e:  # noqa: BLE001
            with _lock:
                failures.append(f"{key}-p{pno:02d}: {str(e)[:160]}")
            print("FAIL", key, pno, str(e)[:120], flush=True)
            return
        TR_DIR.mkdir(parents=True, exist_ok=True)
        md.write_text(
            f"<!-- source: {pdf.name} | page {pno} | vision transcription -->\n\n{txt}\n",
            encoding="utf-8")
        with _lock:
            print("ok", key, pno, len(txt), flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futs = [pool.submit(work, it) for it in todo]
        for f in as_completed(futs):
            f.result()
    if failures:
        print("FAILURES:", json.dumps(failures, ensure_ascii=False, indent=1), flush=True)
        raise SystemExit(1)


def do_build() -> None:
    chunks = []
    manifest = {"course": "AIAA 2711", "source_dir": str(SRC), "chunking": "one chunk per PDF page",
                "extraction": {"vision": "PDF page -> PNG 150dpi -> DeepSeek vision transcription"},
                "files": [], "total_pages": 0, "total_chunks": 0, "total_chars": 0,
                "short_pages": [], "missing": []}
    for fname, (key, lec, title) in FILES.items():
        pdf = SRC / fname
        doc = fitz.open(pdf)
        pages = doc.page_count
        doc.close()
        raw_pages = []
        n = 0
        for pno in range(1, pages + 1):
            cid = f"{key}-p{pno:02d}"
            md = TR_DIR / f"{cid}.md"
            txt = ""
            if md.exists():
                body = md.read_text(encoding="utf-8")
                body = re.sub(r"^<!--.*?-->\s*", "", body, flags=re.S)
                txt = clean(body)
            if not txt:
                manifest["missing"].append(cid)
                raw_pages.append(f"## page {pno}\n\n[missing transcript]\n")
                continue
            if len(txt) < 150:
                manifest["short_pages"].append(cid)
            chunks.append({
                "chunk_id": cid, "source_file": fname, "lecture": lec,
                "lecture_title": title, "page": pno, "text": txt,
                "char_count": len(txt), "extraction": "vision",
            })
            raw_pages.append(f"## page {pno}\n\n{txt}\n")
            n += 1
        manifest["files"].append({"file": fname, "lecture": lec, "title": title,
                                  "pages": pages, "chunks": n})
        manifest["total_pages"] += pages
        RAW_DIR.mkdir(parents=True, exist_ok=True)
        (RAW_DIR / (Path(fname).stem + ".md")).write_text(
            f"# {fname}\n\n" + "\n---\n\n".join(raw_pages), encoding="utf-8")
    manifest["total_chunks"] = len(chunks)
    manifest["total_chars"] = sum(c["char_count"] for c in chunks)
    with (OUT / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in
                      ("total_pages", "total_chunks", "total_chars", "short_pages", "missing")},
                     ensure_ascii=False, indent=1), flush=True)


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    only = {a.lower() for a in args} or None
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass
    if "--build" in flags:
        do_build()
        return
    do_transcribe(only)
    do_build()


if __name__ == "__main__":
    main()
