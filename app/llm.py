# -*- coding: utf-8 -*-
r"""辅助 LLM 通道（GLM）——与讲解生成（deepseek）物理分离。

分工（用户 2026-10-03 拍板）：
- **agent 本身的讲解产出**（问答/讲义/对话）→ deepseek（DS key）——
  满意度主指标就是对着它测出来的，不许换；
- **其他一切辅助推断**（画像软通道、M2 误解推断、模拟学生等）→ GLM——
  两个用途两个模型，仪器互相独立（错题本 M19 同族应用：不同用途不共用判分仪器）。

GLM 走智谱 bigmodel 的 OpenAI 兼容端点（chat.completions 同形）。
配置全部环境变量驱动；没有 GLM_API_KEY 时调用方拿到明确 error，不抛异常、不降级到
deepseek——**辅助通道宁可缺失也不许静默借用讲解通道**（静默降级是错题本 E 组的老坑）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass
class AuxConfig:
    api_key: str = ""
    base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    model: str = "glm-4-flash"
    temperature: float = 0.2
    max_tokens: int = 1500
    timeout: float = 120.0


def aux_config() -> AuxConfig:
    """从环境读辅助通道配置（GLM_API_KEY / GLM_BASE_URL / GLM_MODEL）。"""
    return AuxConfig(
        api_key=os.environ.get("GLM_API_KEY", ""),
        base_url=os.environ.get("GLM_BASE_URL", AuxConfig.base_url),
        model=os.environ.get("GLM_MODEL", AuxConfig.model),
        temperature=float(os.environ.get("GLM_TEMPERATURE", AuxConfig.temperature)),
    )


def chat(cfg: AuxConfig, system: str, user: str) -> tuple[str, str | None]:
    """单轮补全。返回 (text, error)；error 非 None 时 text 为空串。"""
    if not cfg.api_key:
        return "", "GLM_API_KEY 未配置（.env 里加上，辅助通道不借用 DS key）"
    try:
        from openai import OpenAI  # 与 generator 同一 SDK，延迟导入
    except ImportError as e:
        return "", f"openai SDK 未安装：{e}"
    try:
        client = OpenAI(api_key=cfg.api_key, base_url=cfg.base_url, timeout=cfg.timeout)
        r = client.chat.completions.create(
            model=cfg.model, temperature=cfg.temperature, max_tokens=cfg.max_tokens,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}])
        return (r.choices[0].message.content or ""), None
    except Exception as e:
        return "", f"{type(e).__name__}: {e}"
