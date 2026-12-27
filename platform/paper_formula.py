"""Read a small group of hand-written scalar assignments independently of page OCR.

This reader never downloads anything, never sees a key, and never replaces student
work. Only two or more indexed assignments in a row/column are considered. If
dependencies, weights, ink geometry or tokens are uncertain we abstain.
"""
from __future__ import annotations

import hashlib
from functools import lru_cache
import math
import os
from pathlib import Path
import re
from threading import Lock

MODEL = "pix2text-mfr-1.5"
REVISION = "1cef9f0bdcd6a4c63df7de1311fb0894593340cc"
FILES = {
    "tokenizer.json": (113168, "4ffbeb2143e6a38324bb6111b7a8109530d38a076a8439aa5777535f0a32758a"),
    "encoder_model.onnx": (87510770, "080a3f660f08bc9ebcacdd96e34be6b6400f8c7e62d7cd0dd8251badc37f610b"),
    "decoder_model.onnx": (32026253, "917deb98e91a0453c5f234f58a0f32f9fb037de8527c7eb4ed394daf9e692f2a"),
}
_LOCK = Lock()
_NAMES = {"λ": r"\lambda", "α": r"\alpha", "β": r"\beta", "μ": r"\mu", "−": "-", "–": "-"}
_INDEX = re.compile(r"(?<![A-Za-z])(?P<symbol>\\[A-Za-z]+|[A-Za-z])_(?:\{(?P<braced>\d{1,3})\}|(?P<index>\d))"
                    r"=(?P<value>[-+]?\d{1,4})(?=$|[,;，。)$\]}]|\\\\|\\end\b|\\(?:quad|qquad)\b)")


def cache_dir():
    return Path(os.getenv("MATH_FORMULA_DIR") or Path.home()/".cache"/"math-for-ai"/MODEL/REVISION)


def assignments(text):
    """Reject decimal prefixes, fractions, partial expressions and repeated indices."""
    for a, b in _NAMES.items():
        text = text.replace(a, b)
    text = re.sub(r"\\(?:,|;|!)|\\\s+|\s+", "", text)
    rows = [(m["symbol"], m["braced"] or m["index"], m["value"].lstrip("+")) for m in _INDEX.finditer(text)]
    if not 2 <= len(rows) <= 6 or len({x[0] for x in rows}) != 1 or len({x[1] for x in rows}) != len(rows):
        return ()
    if len(re.findall(r"(?:\\[A-Za-z]+|[A-Za-z])_\{?\d+\}?=", text)) != len(rows):
        return ()
    return tuple(rows)


def _candidates(gray, bounds, count):
    """Pair short horizontal strokes, then find aligned equal signs without using a key."""
    import cv2
    import numpy as np

    h, w = gray.shape
    x, y, r, b = [round(c * n) for c, n in zip(bounds, [w, h, w, h])]
    if r-x < w*.1 or b-y < h*.025:
        return
    _, _, stats, centers = cv2.connectedComponentsWithStats((gray[y:b, x:r] < 171).astype("uint8"), 8)
    idx = [i for i, (_, _, dx, dy, size) in enumerate(stats)
           if w*.004 < dx < w*.031 and dy <= .8*dx and size >= 8]
    if not 4 <= len(idx) <= 300:
        return
    signs = []
    for i in idx:
        width, height = stats[i, 2:4]
        for j in idx:
            if centers[j, 1] <= centers[i, 1]:
                continue
            u, v = stats[j, 2:4]
            dx, dy = centers[j] - centers[i]
            if (abs(dx) < max(width, u)*.62 and (height+v)*.34 < dy < max(width, u)*1.2
                    and .4 < width/u < 2.5):
                cx, cy = ((centers[i]+centers[j])*.5 + [x,y]) / np.array([w,h])
                if all(abs(cx-a) > .009 or abs(cy-b) > .006 for a,b in signs):
                    signs.append((float(cx), float(cy)))
    for cx, cy in signs:
        row = sorted((a,b) for a,b in signs if abs(b-cy) < .007 and a >= cx-.003)[:count]
        if len(row) == count and all(.047 < j[0]-i[0] < .17 for i,j in zip(row,row[1:])):
            yield (cx-.07, min(p[1] for p in row)-.017, row[-1][0]+.05, max(p[1] for p in row)+.017)
        col = sorted(b for a,b in signs if abs(a-cx) < .012 and b >= cy-.003)[:count]
        if len(col) >= max(2,count-1):
            dy = (col[-1]-col[0])/(len(col)-1)
            if .015 < dy < .045:
                yield (cx-.052, cy-.6*dy, cx+.056, cy+(count-.4)*dy)


@lru_cache(maxsize=1)
def _load(root):
    blobs = {}
    for name, (length, digest) in FILES.items():
        path = root / name
        if not path.is_file() or path.stat().st_size != length:
            return None
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            return None
        blobs[name] = data
    import onnxruntime as runtime
    from tokenizers import Tokenizer
    opts = runtime.SessionOptions()
    opts.intra_op_num_threads = min(4, os.cpu_count() or 1)
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    def load(name):
        return runtime.InferenceSession(blobs[name], opts, providers=["CPUExecutionProvider"])
    return load("encoder_model.onnx"), load("decoder_model.onnx"), Tokenizer.from_buffer(blobs["tokenizer.json"])


def _decode(gray, models):
    import cv2
    import numpy as np
    enc, dec, tokenizer = models
    a = cv2.resize(gray, (384,384), interpolation=cv2.INTER_CUBIC)
    pixels = np.repeat(a[None,None,:,:].astype("float32")/127.5 - 1, 3, axis=1)
    state = enc.run(None, {"pixel_values": pixels})[0]
    tokens, confidence, math_tokens = [1], [], []
    for _ in range(74):
        logits = dec.run(None, {"input_ids": np.array([tokens], dtype=np.int64),
                                "encoder_hidden_states": state})[0][0,-1,:]
        best = int(logits.argmax())
        if best == 2:
            if not confidence or not math_tokens:
                return "", 0, 0
            return tokenizer.decode(tokens[1:], skip_special_tokens=True), min(math_tokens), sum(confidence)/len(confidence)
        if best < 5:
            break
        tokens.append(best)
        confidence.append(float(1/np.exp(logits-logits[best]).sum()))
        if re.search(r"[=+\d−-]", tokenizer.id_to_token(best) or ""):
            math_tokens.append(confidence[-1])
    return "", 0, 0


def compare(image, bounds, text):
    """Bound CPU and memory even on a page with many mathematical expressions."""
    expected = assignments(text)
    if not expected or os.getenv("MATH_FORMULA_LOCAL", "1") == "0":
        return None
    try:
        with _LOCK:
            models = _load(cache_dir())
            if not models:
                return None
            import numpy as np
            import cv2
            page = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if page is None:
                return None
            h,w = page.shape
            for i, box in enumerate(_candidates(page, bounds, len(expected))):
                if i >= 4:
                    break
                box = [max(0., min(1., v)) for v in box]
                x,y,r,b = [round(c*n) for c,n in zip(box,[w,h,w,h])]
                result, low, avg = _decode(page[y:b,x:r], models)
                observed = assignments(result)
                if not observed or [v[:2] for v in observed] != [v[:2] for v in expected]:
                    continue
                if not (math.isfinite(low) and math.isfinite(avg)):
                    continue
                return {"reader": MODEL, "revision": REVISION[:12], "box": box,
                        "status": ("agree" if low >= .90 and avg >= .975 else "uncertain")
                                  if observed == expected else "disagree",
                        "values": [list(x) for x in observed],
                        "min_math_token": round(low, 4), "mean_token": round(avg, 4)}
    except Exception:
        # Missing/incompatible optional runtime or a corrupt crop cannot approve a response.
        return None
    return None
