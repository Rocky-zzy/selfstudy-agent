# -*- coding: utf-8 -*-
"""生成 V2 方案的 PDF 转换脚本（复用 md2pdf_abc.py，替换源/目标/元数据）。"""
src_code = open(r"C:\Users\27059\Desktop\数据采集思路\build_pdf\md2pdf_abc.py", encoding="utf-8").read()

src_code = src_code.replace(
    r'SRC = r"C:\Users\27059\Desktop\数据采集思路\ABC深入脑暴_20260928.md"',
    r'SRC = r"C:\Users\27059\Desktop\数据采集思路\自学Agent数据采集方案_V2_20260930.md"')
src_code = src_code.replace(
    r'OUT = r"C:\Users\27059\Desktop\数据采集思路\ABC深入脑暴_20260928.pdf"',
    r'OUT = r"C:\Users\27059\Desktop\数据采集思路\自学Agent数据采集方案_V2_20261007.pdf"')
src_code = src_code.replace('title="A/B/C 深入脑暴（2026-09-28）"', 'title="自学 Agent 数据采集设计方案 V2"')
src_code = src_code.replace(
    'subject="自学 Agent 数据采集设计 · 任务 1-4 脑暴记录"',
    'subject="自学 Agent 数据采集设计 · 方案文档 V2.2"')

open(r"C:\Users\27059\Desktop\数据采集思路\build_pdf\md2pdf_v2.py", "w", encoding="utf-8").write(src_code)
print("SCRIPT_OK")
