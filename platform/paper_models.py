"""Bound model roles. Only non-secret configuration and metering enter paper tables."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import ai_helper
import work_store

ROLES = ("recognition", "grading", "verification")


class ModelFailure(RuntimeError):
    """A safe message, never raw model output, request, credentials or HTTP body."""


def _model_key(cfg, url):
    # A teacher-selected endpoint must bring its own key, even on the same host.
    if (cfg.get("base_url") or "").strip().rstrip("/"):
        return (cfg.get("api_key") or "").strip()
    path = os.getenv("MATH_PAPER_KEY_FILE", "").strip()
    if not path:
        return ai_helper._key()
    if url != "https://api.deepseek.com/v1/chat/completions":
        raise ModelFailure("The paper credential requires the default DeepSeek endpoint.")
    try:
        key = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        raise ModelFailure("Paper model credential unavailable.") from None
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        raise ModelFailure("Paper model credential unavailable.")
    return key


def model_configured():
    """Presence only, without a remote request. Test harnesses supply a separate client."""
    if os.getenv("MATH_AI") == "stub":
        return None
    cfg = work_store.get_teacher_ai()
    try:
        return bool(_model_key(cfg, ai_helper.chat_url((cfg.get("base_url") or "").strip())))
    except (ModelFailure, OSError, UnicodeError):
        return False


def current_models(overrides=None):
    cfg = work_store.get_teacher_ai()
    base = (cfg.get("base_url") or "").strip().rstrip("/")
    endpoint = ai_helper.chat_url(base)
    host = urlsplit(endpoint).hostname
    model = (cfg.get("model") or "").strip() or ai_helper.MODEL
    result = {"provider": host, "endpoint_id": hashlib.sha256(endpoint.encode()).hexdigest()}
    for role in ROLES:
        default = model if role == "recognition" else cfg.get("review_model") or model
        value = (overrides or {}).get(role) or os.getenv("MATH_PAPER_" + role.upper() + "_MODEL") or default
        if not isinstance(value, str) or not re.fullmatch(r"[\w./:+@-]{1,128}", value.strip()):
            raise ValueError("Invalid paper model name.")
        result[role] = value.strip()
    return result


def _parse(raw):
    s = raw.strip()
    if s.startswith('```'):
        s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I)
    try:
        value = json.loads(s, parse_constant=lambda _: None)
    except (TypeError, ValueError, RecursionError):
        raise ModelFailure("Invalid JSON from model. Retry or review manually.") from None
    if not isinstance(value, dict):
        raise ModelFailure("Unexpected model response. Retry or review manually.")
    return value


def _meter(response, model, role, start, status):
    # Bad or missing usage metadata must not discard a valid grade or hide an API error.
    usage = response.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    def count(n):
        return n if type(n) is int and 0 <= n < 2**31 else 0
    inputs = count(usage.get("prompt_tokens", usage.get("input_tokens")))
    outputs = count(usage.get("completion_tokens", usage.get("output_tokens")))
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details")
    cached = count(usage.get("prompt_cache_hit_tokens"))
    if not cached and isinstance(details, dict):
        cached = count(details.get("cached_tokens"))
    cost = usage.get("cost", response.get("cost"))
    return dict(role=role, model=str(response.get("model") or model)[:128], status=status,
                seconds=round(time.monotonic() - start, 3), input=inputs,
                output=outputs, cached=min(cached, inputs),
                cost=cost if type(cost) in (int, float) and 0 <= cost < 1e9 else None)


class Client:
    def __init__(self, models, record=None):
        self.models = models
        self.record = record
        self.calls = []

    def __call__(self, role, system, data, *, images=(), max_tokens=4096):
        if role not in ROLES:
            raise ValueError("Unknown role.")
        cfg = work_store.get_teacher_ai()
        base = (cfg.get("base_url") or "").strip().rstrip("/")
        url = ai_helper.chat_url(base)
        if hashlib.sha256(url.encode()).hexdigest() != self.models["endpoint_id"]:
            raise ModelFailure("Teacher AI provider changed. Review and save the model settings first.")
        if os.environ.get("MATH_AI") == "stub":
            raise ModelFailure("Live model disabled in this environment.")
        if urlsplit(url).scheme != "https" and urlsplit(url).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ModelFailure("Paper data requires HTTPS or a local model.")
        key = _model_key(cfg, url)
        if not key:
            raise ModelFailure("Missing teacher model configuration.")
        text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        if len(text) > 150_000 or len(images) > 8:
            raise ModelFailure("Input too large. Split the question or material.")
        content = [{"type": "text", "text": text}]
        for img in images:
            content.append({"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(img).decode("ascii")}})
        model = self.models[role]
        token_field, use_temp = ai_helper._model_opts(model)
        payload = {"model": model, token_field: max_tokens,
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": content if images else text}]}
        if use_temp:
            payload["temperature"] = 0
        if urlsplit(url).hostname == "api.deepseek.com":
            payload.update(thinking={"type": "disabled"}, response_format={"type": "json_object"})
        start = time.monotonic()
        result, status = {}, "failed"
        try:
            result = ai_helper._post(payload, timeout=100, attempts=1, url=url, key=key)
            choice = result["choices"][0]
            if choice.get("finish_reason") in ("length", "content_filter"):
                raise ModelFailure("Model response was incomplete. Review or retry.")
            out = _parse(choice["message"]["content"])
            status = "ok"
            return out
        except ModelFailure:
            raise
        except Exception as exc:
            code = getattr(exc, "code", None)
            if not isinstance(result, dict):
                result = {}
            raise ModelFailure(f"Model request failed ({code if isinstance(code, int) else type(exc).__name__}).") from None
        finally:
            metric = _meter(result, model, role, start, status)
            self.calls.append(metric)
            if self.record:
                self.record(metric)
