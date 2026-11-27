# -*- coding: utf-8 -*-
"""gunicorn 入口：`gunicorn wsgi:app`。

app.py 在 platform/ 目录里，并且以「同目录模块」的方式 import（store、ai_helper 等），
所以这里把 platform/ 加进 sys.path，再导出 app。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "platform"))

from app import app  # noqa: E402,F401
