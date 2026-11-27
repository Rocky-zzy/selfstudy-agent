# -*- coding: utf-8 -*-
"""把题库换成英文版（服务器上用；本地开发版不动）。

用法：
    python scripts/apply_bank_en.py            # 直接改当前 data/question_bank.db
    MATH_DB=... python scripts/apply_bank_en.py

只改写“还是中文原样”的题与作业，老师手工改过的跳过；结果打印成一份报告。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "platform"))

import bank_en  # noqa: E402
import store    # noqa: E402

store.init()
report = bank_en.apply_to_db(store, force="--force" in sys.argv)
print(json.dumps(report, ensure_ascii=False, indent=1))
