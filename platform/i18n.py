# -*- coding: utf-8 -*-
"""界面语言：开发版中文，服务器上用 MATH_LANG=en 换成英文。

只换界面文字。题目内容、助教回复、AI 判分意见都是模型生成的，原样保留。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from jinja2 import FileSystemLoader
from flask import has_request_context, request, session
from hashlib import sha256
from functools import cached_property
from flask import Flask

_HERE = Path(__file__).resolve().parent

LANG = (os.environ.get("MATH_LANG") or "zh").strip().lower()
EN = LANG.startswith("en")

_HAN = re.compile(r"[\u3400-\u9fff]")

_TABLE: dict = {}
try:
    _TABLE = json.loads((_HERE / "i18n_en.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    _TABLE = {}

# 长的先换，短的留到后面（“题”不能把“题目”吃掉）
_KEYS = sorted(_TABLE, key=len, reverse=True)


def _guarded(text: str, key: str, val: str) -> str:
    """短词只在左右都不是汉字时替换。"""
    out, i = [], 0
    while True:
        j = text.find(key, i)
        if j < 0:
            out.append(text[i:])
            return "".join(out)
        out.append(text[i:j])
        before = text[j - 1] if j else ""
        after = text[j + len(key)] if j + len(key) < len(text) else ""
        if _HAN.match(before) or _HAN.match(after):
            out.append(key)          # 夹在更长的中文里，不动
        else:
            out.append(val)
        i = j + len(key)


def language():
    if has_request_context() and session.get("role") == "teacher":
        return teacher_preference()
    return "en" if EN else "zh"


def teacher_preference():
    return "zh" if request.cookies.get(teacher_language_cookie()) == "zh" else "en"


def teacher_language_cookie():
    account = session.get("teacher_id") or session.get("teacher_username") or ""
    return "mathforai_teacher_lang_" + sha256(account.encode()).hexdigest()[:16]


def t(text, lang=None):
    """把界面中文换成英文；zh 模式（开发版）原样返回。"""
    if (lang or language()) != "en" or not text:
        return text
    if text in _TABLE:
        return _TABLE[text]
    for key in _KEYS:
        if key in text:
            val = _TABLE[key]
            text = _guarded(text, key, val) if len(key) <= 3 else text.replace(key, val)
    return text


class TemplateLoader(FileSystemLoader):
    """英文模式下，模板加载时就把界面上中文换掉（Jinja 逻辑一行没动）。"""

    def __init__(self, searchpath, lang):
        super().__init__(searchpath)
        self.lang = lang

    def get_source(self, environment, template):
        source, filename, uptodate = super().get_source(environment, template)
        if self.lang != "en":
            return source, filename, uptodate
        return t(source, self.lang), filename, uptodate


class LocalizedFlask(Flask):
    @cached_property
    def _localized_templates(self):
        env = super().jinja_env
        return {lang: env.overlay(loader=TemplateLoader(self.template_folder, lang))
                for lang in ("en", "zh")}

    @property
    def jinja_env(self):
        # Each locale has its own compiled-template cache. Globals and filters are shared.
        return self._localized_templates[language()]


def validation_message(message, lang=None):
    lang = lang or language()
    if lang != "en" or not message:
        return message
    match = re.fullmatch(r"(\d+) 个输入代进去都得到 (.+)", message)
    if match:
        return f"All {match[1]} inputs give {match[2]}"
    match = re.fullmatch(r"要至少 (\d+) 个不同的输入，你给了 (\d+) 个", message)
    if match:
        return f"Enter at least {match[1]} different inputs. You provided {match[2]}."
    translated = t(message, lang)
    return message if re.search(r"[\u3400-\u9fff]", translated) else translated
