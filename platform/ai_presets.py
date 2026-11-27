# -*- coding: utf-8 -*-
"""学生自接模型的服务商预设。

只放**服务商无关 UI 的静态数据**：接口地址、默认模型、取 Key 的地址、标签、说明。
不存任何密钥；密钥仍然只进 student_ai 表。

范围按课程需要收敛为四家：DeepSeek、Kimi、通义千问、OpenAI GPT。
所有预设都必须是 OpenAI 兼容的 /chat/completions 接口（学生端只走这一套协议）。
"""
from __future__ import annotations

TAG_LABELS = {
    "cn": ("国内直连", "Direct in China"),
    "global": ("国际", "Global"),
    "official": ("官方", "Official"),
    "recommended": ("推荐", "Recommended"),
}

CATEGORIES = [
    ("all", "全部", "All"),
    ("cn", "国内", "China"),
    ("global", "国际", "Global"),
]

PROVIDERS = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "cn": "深度求索",
        "mark": "D",
        "accent": "#4d6bfe",
        "tagline": "课程默认模型，国内直连，价格低",
        "tagline_en": "Course default, direct in China, low cost",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-flash", "deepseek-v4-pro"],
        "default_model": "deepseek-flash",
        "gen_model": "deepseek-flash",
        "review_model": "deepseek-flash",
        "key_url": "https://platform.deepseek.com/api_keys",
        "tags": ["cn", "official"],
        "cats": ["cn"],
        "note": "支持思考模式；课程自己的助教也用这个模型，最省事。",
        "note_en": "Supports thinking mode; the course tutor uses it too — the simplest choice.",
    },
    {
        "id": "kimi",
        "name": "Kimi",
        "cn": "月之暗面",
        "mark": "K",
        "accent": "#111827",
        "tagline": "长上下文，中文写作与推理",
        "tagline_en": "Long context, strong Chinese writing and reasoning",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k3.1-pro", "kimi-k3"],
        "default_model": "kimi-k3.1-pro",
        "gen_model": "kimi-k3.1-pro",
        "review_model": "kimi-k3.1-pro",
        "key_url": "https://platform.kimi.com/console/api-keys",
        "tags": ["cn", "official"],
        "cats": ["cn"],
        "note": "K2 系列 2026 年底下线，默认用 K3.1 Pro；连不上时点「拉取可用模型」再选。",
        "note_en": "K2 models retire at the end of 2026; K3.1 Pro is the default. Use “Fetch models” if it fails.",
    },
    {
        "id": "qwen",
        "name": "Qwen",
        "cn": "通义千问 · 阿里云百炼",
        "mark": "Q",
        "accent": "#7c3aed",
        "tagline": "百炼兼容模式，qwen-plus 性价比高",
        "tagline_en": "Bailian compatible mode; qwen-plus is good value",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-plus", "qwen3.8-max", "qwen-max", "qwen-turbo"],
        "default_model": "qwen-plus",
        "gen_model": "qwen-plus",
        "review_model": "qwen-plus",
        "key_url": "https://bailian.console.aliyun.com/?apiKey=1",
        "tags": ["cn", "official"],
        "cats": ["cn"],
        "note": "在百炼控制台开通后创建 API Key；兼容模式不需要改代码。",
        "note_en": "Create a key in the Bailian console; compatible mode needs no code changes.",
    },
    {
        "id": "openai",
        "name": "GPT",
        "cn": "OpenAI",
        "mark": "G",
        "accent": "#059669",
        "tagline": "GPT 系列，国际网络",
        "tagline_en": "GPT models, international network",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-4o", "gpt-4o-mini", "gpt-5"],
        "default_model": "gpt-4o",
        "gen_model": "gpt-4o",
        "review_model": "gpt-4o",
        "key_url": "https://platform.openai.com/api-keys",
        "tags": ["global", "official"],
        "cats": ["global"],
        "note": "需要国际网络与支付方式；gpt-5 等新模型平台会自动换 max_completion_tokens。",
        "note_en": "Needs international network and billing; newer GPT-5 models automatically use max_completion_tokens.",
    },
]


def _pick(lang: str, zh: str, en: str) -> str:
    return en if (lang or "").lower().startswith("en") else zh


def public(lang: str = "zh") -> list[dict]:
    """给模板用的公开卡片数据（不含任何密钥）。"""
    out = []
    for p in PROVIDERS:
        tags = [_pick(lang, *TAG_LABELS[t]) for t in p["tags"] if t in TAG_LABELS]
        out.append({
            "id": p["id"],
            "name": p["name"],
            "cn": p.get("cn", ""),
            "mark": p["mark"],
            "accent": p["accent"],
            "tagline": _pick(lang, p["tagline"], p.get("tagline_en", p["tagline"])),
            "base_url": p["base_url"],
            "models": list(p["models"]),
            "default_model": p["default_model"],
            "gen_model": p.get("gen_model", ""),
            "review_model": p.get("review_model", ""),
            "key_url": p["key_url"],
            "tags": tags,
            "cats": list(p["cats"]),
            "note": _pick(lang, p["note"], p.get("note_en", p["note"])),
        })
    return out


def get(pid: str) -> dict | None:
    for p in PROVIDERS:
        if p["id"] == (pid or "").strip().lower():
            return p
    return None


def _norm(base: str) -> str:
    return (base or "").strip().rstrip("/").lower()


def find_by_base(base_url: str) -> dict | None:
    b = _norm(base_url)
    if not b:
        return None
    for p in PROVIDERS:
        if _norm(p["base_url"]) == b:
            return p
    # 允许学生把 /v1 去掉或补上：按 host + 已知路径前缀匹配
    for p in PROVIDERS:
        pb = _norm(p["base_url"])
        if b == pb.rsplit("/v1", 1)[0] or pb.startswith(b + "/"):
            return p
    return None


def validate() -> list[str]:
    """自检：新加预设时跑一下，免得把坏数据发到页面。"""
    bad = []
    seen = set()
    for p in PROVIDERS:
        pid = p.get("id", "")
        if not pid or pid in seen:
            bad.append(f"id 重复或为空：{pid!r}")
        seen.add(pid)
        if not str(p.get("base_url", "")).startswith("https://"):
            bad.append(f"{pid} 的 base_url 不是 https")
        if not p.get("models") or p.get("default_model") not in p["models"]:
            bad.append(f"{pid} 的 default_model 不在 models 里")
        if not str(p.get("key_url", "")).startswith("https://"):
            bad.append(f"{pid} 的 key_url 不是 https")
        for t in p.get("tags") or []:
            if t not in TAG_LABELS:
                bad.append(f"{pid} 的 tag 不认识：{t}")
        for c in p.get("cats") or []:
            if c not in {x[0] for x in CATEGORIES}:
                bad.append(f"{pid} 的 cat 不认识：{c}")
    return bad


if __name__ == "__main__":
    errs = validate()
    print("\n".join(errs) if errs else f"{len(PROVIDERS)} 个预设，全部通过")
    raise SystemExit(1 if errs else 0)
