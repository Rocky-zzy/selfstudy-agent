"""Student and teacher model settings."""
from __future__ import annotations

import ai_helper
import ai_presets
import i18n
import work_store
from flask import jsonify, render_template, request, url_for
from web_runtime import _student, app


def _mask_key(k: str) -> str:
    k = (k or "").strip()
    if not k:
        return ""
    return "••••" + k[-4:] if len(k) > 6 else "••••"


def _render_ai_page(stu, cfg: dict, is_teacher: bool):
    current = {"kind": "platform", "preset_id": "", "name": "", "model": ai_helper.MODEL,
               "masked": ""}
    if cfg and (cfg.get("base_url") or "").strip():
        p = ai_presets.find_by_base(cfg["base_url"])
        current = {
            "kind": "preset" if p else "custom",
            "preset_id": p["id"] if p else "",
            "name": p["name"] if p else "",
            "model": (cfg.get("model") or "").strip() or ai_helper.MODEL,
            "masked": _mask_key(cfg.get("api_key") or ""),
        }
    cats = [(cid, (en if i18n.language() == "en" else zh)) for cid, zh, en in ai_presets.CATEGORIES]
    endpoint = "api_teacher_ai_" if is_teacher else "api_student_ai_"
    return render_template("student_ai.html", stu=stu, cfg=cfg,
                           masked=_mask_key(cfg.get("api_key") or ""),
                           default_model=ai_helper.MODEL,
                           providers=ai_presets.public(i18n.language()),
                           cats=cats, current=current, is_teacher=is_teacher,
                           ai_save=url_for(endpoint + "save"), ai_test=url_for(endpoint + "test"),
                           ai_models=url_for(endpoint + "models"))


@app.get("/student/ai")
def student_ai_page():
    """学生自己的模型：助教 / 出题 / 批改 三个都用这份配置。"""
    stu = _student()
    return _render_ai_page(stu, work_store.get_ai(stu["id"]) if stu else {}, False)


@app.get("/teacher/ai")
def teacher_ai_page():
    """教师出题用的模型：平台级一份，先这样；以后有教师登录再按人分。"""
    return _render_ai_page(None, work_store.get_teacher_ai(), True)


def _base_key(b: str) -> str:
    return (b or "").strip().rstrip("/")


def _ai_cfg_from(body: dict, old: dict) -> dict:
    """A blank key reuses the key for the same provider."""
    base = (body.get("base_url") or "").strip()
    key = (body.get("api_key") or "").strip()
    if not key:
        key = old.get("api_key") or ""
    model = (body.get("model") or "").strip() or ai_helper.MODEL
    gen = (body.get("gen_model") or "").strip()
    review = (body.get("review_model") or "").strip()
    return {"base_url": base, "api_key": key, "model": model,
            "gen_model": gen, "review_model": review}


def _key_reuse_guard(body: dict, old: dict) -> str:
    """换了接口地址还留空密钥时，不能把旧 Key 发给新地址。返回错误文案或空串。"""
    raw_key = (body.get("api_key") or "").strip()
    new_base = _base_key(body.get("base_url") or "")
    old_base = _base_key(old.get("base_url") or "")
    if raw_key and not new_base:
        return i18n.t("先选一个服务商，或填接口地址")
    if new_base and old_base and new_base != old_base and not raw_key:
        return i18n.t("换了接口地址，请重新填写密钥")
    return ""


@app.post("/api/student/ai", endpoint="api_student_ai_save", defaults={"action": "save"})
@app.post("/api/student/ai/test", endpoint="api_student_ai_test", defaults={"action": "test"})
@app.post("/api/student/ai/models", endpoint="api_student_ai_models", defaults={"action": "models"})
@app.post("/api/teacher/ai", endpoint="api_teacher_ai_save", defaults={"action": "save"})
@app.post("/api/teacher/ai/test", endpoint="api_teacher_ai_test", defaults={"action": "test"})
@app.post("/api/teacher/ai/models", endpoint="api_teacher_ai_models", defaults={"action": "models"})
def configure_ai(action):
    """The role guard checks the URL. Never use a client-supplied account ID."""
    teacher = request.path.startswith("/api/teacher/")
    student = None if teacher else _student()
    if not teacher and not student:
        return jsonify(ok=False, need_student=True), 401

    body = request.get_json(silent=True) or {}
    fields = ("base_url", "api_key", "model", "gen_model", "review_model")
    if not isinstance(body, dict) or any(not isinstance(body.get(k) or "", str) for k in fields):
        return jsonify(ok=False, error=i18n.t("配置格式不正确")), 400
    old = work_store.get_teacher_ai() if teacher else work_store.get_ai(student["id"])
    clearing = action == "save" and body.get("clear")
    if not clearing:
        error = _key_reuse_guard(body, old)
        if error:
            return jsonify(ok=False, error=error), 400
    cfg = _ai_cfg_from(body, old)
    base, key = cfg["base_url"], cfg["api_key"]
    if action == "save" and (clearing or not _base_key(base)):
        if teacher:
            work_store.clear_teacher_ai()
        else:
            work_store.clear_ai(student["id"])
        return jsonify(ok=True, cleared=True)
    if action == "models" and not base:
        return jsonify(ok=False, error=i18n.t("先选一个服务商，或填接口地址")), 400
    if base and not base.startswith(("http://", "https://")):
        return jsonify(ok=False, error=i18n.t("接口地址要以 http:// 或 https:// 开头")), 400
    if action == "models":
        return jsonify(ai_helper.list_models(base, key))
    if base and not key:
        return jsonify(ok=False, error=i18n.t("填了自己的接口地址，就要一起填密钥")), 400
    if action == "test":
        result = ai_helper.ping(cfg if base else {})
        result["ok"] = bool(result.get("ok"))
        return jsonify(result)
    if teacher:
        work_store.set_teacher_ai(**cfg)
    else:
        work_store.set_ai(student["id"], **cfg)
    return jsonify(ok=True, masked=_mask_key(key))
