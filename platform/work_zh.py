# -*- coding: utf-8 -*-
"""做题页中文内容覆盖层：英文主库不动，中文只用于学生做题页的语言切换。"""
from __future__ import annotations

import json
from pathlib import Path

_PATH = Path(__file__).resolve().parent / "work_zh.json"
_DATA = json.loads(_PATH.read_text(encoding="utf-8"))


def get(qid: str = "", code: str = "") -> dict | None:
    q = _DATA.get((qid or "").strip())
    if q:
        return q
    if code:
        for item in _DATA.values():
            if (item.get("code") or "").strip().upper() == code.strip().upper():
                return item
    return None
