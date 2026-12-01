# -*- coding: utf-8 -*-
"""做题页中文内容覆盖层：只对完整指纹匹配的同一道题生效。

英文主库不动；中文覆盖条目带 source_fingerprints（英文/中文修订完整指纹）。
绝不能按 id/code 套用另一版本或教师改过的题，否则学生会看到新题面而 API 仍按旧题判。
"""
from __future__ import annotations

import json
from pathlib import Path

import rubrics

_PATH = Path(__file__).resolve().parent / "work_zh.json"
_DATA = json.loads(_PATH.read_text(encoding="utf-8"))


def matches(question: dict | None) -> bool:
    """题目的完整内容指纹是否命中某个中文覆盖条目。"""
    return get(question) is not None


def get(question: dict | None) -> dict | None:
    """按完整内容指纹返回中文覆盖；id/code 相同但内容不同一律回退英文。"""
    if not isinstance(question, dict):
        return None
    cand = {x.lower() for x in rubrics.question_fingerprints(question)}
    if not cand:
        return None
    for item in _DATA.values():
        src = {str(x).lower() for x in (item.get("source_fingerprints") or [])}
        if src & cand:
            return item
    return None
