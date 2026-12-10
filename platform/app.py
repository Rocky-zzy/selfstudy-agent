# -*- coding: utf-8 -*-
"""Math for AI · 题目库（按章节组织 + AI 出题）。

启动：  python platform/app.py            →  http://127.0.0.1:5055
自检：  python platform/smoke_test.py
"""
from __future__ import annotations

import contextvars
import difflib
import json
import math
import os
import queue
import re
import secrets
import sys
import threading
import time
from datetime import timedelta
from functools import wraps
from pathlib import Path
from urllib.parse import unquote, urlsplit

from flask import (Flask, Response, abort, copy_current_request_context, jsonify, redirect, render_template, request,
                   send_file, session, url_for)
from werkzeug.exceptions import HTTPException, NotFound
from werkzeug.middleware.dispatcher import DispatcherMiddleware

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import ai_helper       # noqa: E402
import ai_presets      # noqa: E402
import chapters        # noqa: E402
import pipeline        # noqa: E402
import review as review_mod  # noqa: E402
import md              # noqa: E402
import store           # noqa: E402
import i18n            # noqa: E402
import work_store      # noqa: E402
import work_zh         # noqa: E402
import grading as grading_mod  # noqa: E402
import grading_queue   # noqa: E402
import rubrics         # noqa: E402
import student_review  # noqa: E402
import review_store    # noqa: E402
import review_queue    # noqa: E402
from jinja2 import FileSystemLoader  # noqa: E402

app = Flask(__name__, template_folder=str(APP_DIR / "templates"),
            static_folder=str(APP_DIR / "static"))
mount_path = os.environ.get("MATH_URL_PREFIX", "").strip()
if mount_path and not re.fullmatch(r"/[A-Za-z0-9][A-Za-z0-9_-]*", mount_path):
    raise ValueError("MATH_URL_PREFIX must be empty or a single path segment such as /math")
app.secret_key = os.environ.get("MATH_SECRET") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("MATH_HTTPS") == "1",
    APPLICATION_ROOT=mount_path or "/",
    SESSION_COOKIE_NAME="mathforai_mounted_session" if mount_path else "mathforai_session",
    SESSION_COOKIE_PATH=mount_path + "/",
    SESSION_REFRESH_EACH_REQUEST=False,  # Polling responses must not reissue a cookie after logout.
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    STUDENT_DEMO_LOGIN=os.environ.get("MATH_STUDENT_DEMO") == "1",
)
if mount_path:
    flask_wsgi = app.wsgi_app

    def outside_mount(environ, start_response):
        # Keep existing loopback health checks in the launcher and watchdog working.
        if environ["PATH_INFO"] == "/api/health":
            return flask_wsgi(environ, start_response)
        return NotFound()(environ, start_response)

    app.wsgi_app = DispatcherMiddleware(outside_mount, {mount_path: flask_wsgi})

# 界面语言：开发版默认中文；服务器 .env 里设 MATH_LANG=en 就是英文（模板在加载时换掉界面文字）
app.jinja_loader = i18n.TemplateLoader(str(APP_DIR / "templates"))


# ============================================================ 登录与角色边界
# 学生 / 教师（开发者）使用两套入口和两套页面；不再有「切换角色」的 cookie。
# 教师端路径默认拒绝学生，学生端路径默认拒绝教师；新路由如果没归类，按教师端处理。
PUBLIC_PATHS = ("/login", "/logout", "/api/health")
PUBLIC_PREFIXES = ("/login/", "/assets/", "/static/")
STUDENT_PREFIXES = ("/student/", "/q/", "/assignments/",
                    "/api/student/", "/api/attempt")
TEACHER_PREFIXES = ("/grading", "/chapters/", "/questions", "/generate", "/gen/",
                    "/teacher/", "/api/teacher/", "/api/gen/", "/api/questions",
                    "/export/", "/submissions/")


def _required_role(path: str) -> str:
    if path == "/":
        return ""
    if path.startswith(STUDENT_PREFIXES):
        return "student"
    if path.startswith(TEACHER_PREFIXES):
        return "teacher"
    return "teacher"          # 未归类的页面/API 默认只给教师端


def _wants_json() -> bool:
    return request.path.startswith("/api/")


def _login_redirect():
    nxt = request.full_path if request.query_string else request.path
    return redirect(url_for("login", next=request.script_root + nxt))


def _clear_login():
    session.clear()


TRYOUT_PREFIX = "__tryout__:"


def _teacher_tryout_sid(username: str = "") -> str:
    """教师试做使用独立身份，不建 students 行，也不会混进学生统计。"""
    username = (username or session.get("teacher_username") or "").strip().lower()
    return TRYOUT_PREFIX + username


def _is_tryout_attempt(attempt) -> bool:
    return bool(attempt and str(attempt.get("student_id") or "").startswith(TRYOUT_PREFIX))


def _teacher_tryout_path(path: str) -> bool:
    """教师可以试做的学生路径；其他学生页仍然不开放。"""
    if path.startswith("/q/"):
        return True
    if path.startswith("/api/attempt"):
        return True
    return path.startswith("/assignments/") and "/q/" in path


@app.before_request
def _auth_guard():
    path = request.path
    if path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
        return None

    role = session.get("role") or ""
    if _required_role(path) and role not in ("student", "teacher"):
        if _wants_json():
            return jsonify({"ok": False, "need_login": True,
                            "error": i18n.t("请先登录")}), 401
        return _login_redirect()

    if role == "student":
        sid = session.get("student_id") or ""
        if not sid or not work_store.valid_student_session(
                sid, session.get("student_session_key") or "", app.config["STUDENT_DEMO_LOGIN"]):
            _clear_login()
            if _wants_json():
                return jsonify({"ok": False, "need_login": True,
                                "error": i18n.t("登录已过期，请重新登录")}), 401
            return _login_redirect()
        if path.startswith("/api/attempts/"):
            aid = (request.view_args or {}).get("aid") or ""
            attempt = work_store.get_attempt(aid)
            if not attempt or attempt.get("student_id") != sid:
                if _wants_json():
                    return jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404
                abort(404)
    elif role == "teacher":
        username = session.get("teacher_username") or ""
        if not username or not work_store.get_teacher_by_username(username):
            _clear_login()
            if _wants_json():
                return jsonify({"ok": False, "need_login": True,
                                "error": i18n.t("登录已过期，请重新登录")}), 401
            return _login_redirect()
        if path.startswith("/api/attempts/"):
            aid = (request.view_args or {}).get("aid") or ""
            attempt = work_store.get_attempt(aid)
            if not attempt or attempt.get("student_id") != _teacher_tryout_sid(username):
                if _wants_json():
                    return jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404
                abort(404)
    else:
        if _wants_json():
            return jsonify({"ok": False, "need_login": True,
                            "error": i18n.t("请先登录")}), 401
        return _login_redirect()

    need = _required_role(path)
    tryout = role == "teacher" and _teacher_tryout_path(path)
    if need and need != role and not tryout:
        if _wants_json():
            return jsonify({"ok": False, "error": i18n.t("没有访问权限")}), 403
        # 学生端不展示教师页，也不把教师页伪装成“重定向”：直接当作不存在。
        abort(404)
    return None


@app.before_request
def _ensure_grading_worker():
    """首个请求（含健康检查）才启动本进程 worker；fork 后按 PID 重建。"""
    try:
        grading_queue.ensure_worker()
    except Exception:
        pass
    return None


@app.after_request
def _private_response(response):
    if not request.path.startswith(("/assets/", "/static/")) and (
            session.get("role") or request.path.startswith("/login")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.before_request
def _gen_ai_cfg():
    """出题相关 API 用教师配置的模型（没有配置就退回平台模型）。"""
    if request.path.startswith("/api/gen/") or request.endpoint == "api_question_followup":
        try:
            pipeline.set_ai_cfg(work_store.get_teacher_ai())
        except Exception:
            pipeline.set_ai_cfg(None)

store.init()
store.seed_if_empty()
store.sync_seed_meta()
try:
    work_store.init()
    teacher_password = os.environ.get("MATH_BOOTSTRAP_TEACHER_PASSWORD")
    if teacher_password:
        work_store.ensure_default_teacher(password=teacher_password)
    elif app.config["STUDENT_DEMO_LOGIN"]:
        work_store.ensure_default_teacher(password="12345678")
except Exception as _auth_exc:
    # 数据库还没就绪时不要挡住只读页面；登录时会再失败一次并显示错误。
    print("teacher seed failed:", _auth_exc)

# 英文界面：题库内容也换成英文（只改写还是中文原样的行，老师改过的跳过）
if i18n.EN:
    try:
        import bank_en
        _en_rep = bank_en.apply_to_db()
        if _en_rep.get("questions") or _en_rep.get("assignments"):
            print("bank_en:", _en_rep)
    except Exception as _en_exc:
        print("bank_en failed:", _en_exc)

# 平台里不再提供"设计文档"浏览（2026-11-04 去掉）：文档只在仓库里看


def _fmt_num(x):
    """展示用：浮点一律两位小数（学生填的、机器算的都一样）。"""
    if isinstance(x, bool) or x is None:
        return "—" if x is None else str(x)
    if isinstance(x, float):
        return f"{x:.2f}"
    if isinstance(x, (list, tuple)):
        # 学生和老师看的是数学写法，不是 JSON
        return "(" + ", ".join(_fmt_num(i) for i in x) + ")"
    if isinstance(x, dict):
        if not x:
            return "—"
        return i18n.t("，").join(f"{k} = {_fmt_num(v)}" for k, v in x.items())
    return str(x)


app.jinja_env.filters["fmt"] = _fmt_num


@app.template_global()
def asset_url(name: str, lang: str | None = None) -> str:
    """带文件修改时间的静态资源 URL，避免浏览器拿着旧 JS 点击无反应。"""
    p = APP_DIR / "static" / name
    try:
        v = int(p.stat().st_mtime)
    except OSError:
        v = 0
    if lang:
        return url_for("assets", name=name, lang=lang, v=v)
    return url_for("assets", name=name, v=v)


def _qs(q: dict) -> dict:
    q = dict(q)
    q["statement_html"] = md.render(q.get("statement") or "")
    q["solution_html"] = md.render(q.get("solution") or "")
    plain = q.get("statement") or ""
    plain = re.sub(r"\$\$.*?\$\$", i18n.t("（公式）"), plain, flags=re.S)   # 独立公式
    plain = re.sub(r"\$([^$\n]*)\$", r" \1 ", plain)              # 行内公式：去掉 $，保留式子
    plain = re.sub(r"[#*`>]", "", plain)
    plain = re.sub(r"\\[a-zA-Z]+", "", plain)                     # 残留的 latex 命令
    plain = re.sub(r"\n\s*[-•]\s*", " · ", plain)
    q["preview"] = re.sub(r"\s+", " ", plain).strip()[:120]
    return q


# ------------------------------------------------------------------ 页面
@app.context_processor
def _inject_role():
    return {"auth_role": session.get("role") or "",
            "student_ext": session.get("student_external_id") or "",
            "teacher_username": session.get("teacher_username") or "",
            "LANG": i18n.LANG, "EN": i18n.EN}


@app.errorhandler(HTTPException)
def _render_page_error(error):
    if _wants_json() or request.path.startswith(("/assets/", "/static/")):
        return error
    response = error.get_response()
    response.set_data(render_template("error.html", code=error.code, name=error.name))
    return response


@app.get("/assets/<path:name>")
def assets(name: str):
    """静态文件；英文模式下 .js 里写死的中文先换掉（页面文案有一部分在 JS 里）。"""
    base = (APP_DIR / "static").resolve()
    path = (base / name).resolve()
    if base not in path.parents or not path.is_file():
        abort(404)
    if request.args.get("lang") == "zh" or not i18n.EN or path.suffix.lower() != ".js":
        return send_file(path)
    return Response(i18n.t(path.read_text(encoding="utf-8")),
                    mimetype="application/javascript; charset=utf-8")


def _safe_next(nxt: str, role: str) -> str:
    """只允许站内、且目标页面属于刚登录角色的地址。"""
    nxt = (nxt or "").strip()
    home = url_for("index")
    if not nxt.startswith("/") or nxt.startswith("//") or re.search(r"[\\\x00-\x1f]", nxt):
        return home
    path = unquote(urlsplit(nxt).path)
    if path.startswith("//") or re.search(r"[\\\x00-\x1f]", path) or any(
            segment in (".", "..") for segment in path.split("/")):
        return home
    prefix = request.script_root
    if not path.startswith(prefix + "/"):
        return home
    path = path[len(prefix):]
    need = _required_role(path)
    if need and need != role and not (role == "teacher" and _teacher_tryout_path(path)):
        return home
    return nxt


def _login_page(role: str, error: str = "", student_id: str = "", username: str = "",
                nxt: str | None = None):
    if session.get("role") in ("student", "teacher"):
        return redirect(url_for("index"))
    role = role if role in ("student", "teacher") else "student"
    if nxt is None:
        nxt = request.values.get("next") or ""
    return render_template("login.html", login_role=role, error=error,
                           student_id=student_id, username=username,
                           student_demo=app.config["STUDENT_DEMO_LOGIN"],
                           next=_safe_next(nxt, role))


@app.get("/login")
def login():
    return _login_page((request.args.get("role") or "student").strip().lower(),
                       nxt=request.args.get("next") or "")


@app.post("/login/student")
def login_student():
    sid = (request.form.get("student_id") or "").strip()
    nxt = request.form.get("next") or ""
    if not re.fullmatch(r"[0-9]{8}", sid):
        return _login_page("student", i18n.t("学号必须是 8 位数字。"),
                           student_id=sid, username=""), 400
    password = request.form.get("password") or ""
    stu = None
    if len(password) <= 128:
        stu = work_store.authenticate_student(sid, password, demo=app.config["STUDENT_DEMO_LOGIN"])
    if not stu:
        message = ("Student ID or password is incorrect." if i18n.EN else "学号或密码不正确。")
        return _login_page("student", message, student_id=sid), 401
    session.clear()
    session.permanent = True
    session["role"] = "student"
    session["student_id"] = stu["id"]
    session["student_external_id"] = stu["external_id"]
    session["student_session_key"] = stu["session_key"]
    return redirect(_safe_next(nxt, "student"))


@app.post("/login/teacher")
def login_teacher():
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    nxt = request.form.get("next") or ""
    teacher = None
    if password != "12345678" or app.config["STUDENT_DEMO_LOGIN"]:
        teacher = work_store.authenticate_teacher(username, password)
    if not teacher:
        return _login_page("teacher", i18n.t("用户名或密码不正确。"),
                           username=username), 401
    session.clear()
    session.permanent = True
    session["role"] = "teacher"
    session["teacher_username"] = teacher["username"]
    session["teacher_id"] = teacher["id"]
    return redirect(_safe_next(nxt, "teacher"))


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
def index():
    if session.get("role") == "student":
        return _student_home()
    if session.get("role") == "teacher":
        return _teacher_home()
    return redirect(url_for("login"))


def _teacher_home():
    cs = []
    allc = store.counts()
    for c in chapters.SITE_CHAPTERS:
        d = dict(c)
        d["counts"] = allc.get(c["code"], {"active": 0, "draft": 0, "total": 0})
        cs.append(d)
    total = sum(x["counts"]["total"] for x in cs)
    return render_template("index.html", chapters=cs, total=total,
                           lecture_count=len(chapters.CHAPTERS),
                           assignments=store.list_assignments())


def _student_home():
    """学生版：下一步卡片 + 课程章节路径。

    首页只做三件事：告诉学生现在做什么、作业进度、从 L01→L09 看整门课。
    练习不再按“每道题一张大卡”铺开，而是收进各章节的展开区。
    """
    stu = _student()
    all_questions = []
    for c in chapters.SITE_CHAPTERS:
        all_questions.extend(store.list_by_chapter(c["code"], include_drafts=False))
    states = work_store.attempt_states(stu["id"], [q["id"] for q in all_questions]) if stu else {}

    # 作业：先取开放作业和每道题的作答状态；首页只做进度，不复制整张作业页。
    assigns = []
    assignment_by_qid = {}
    for a in store.list_assignments():
        if a.get("status") != "open":
            continue
        qs = store.assignment_questions(a["id"])
        a = dict(a)
        items = []
        for q in qs:
            st = states.get(q["id"]) or {}
            item = {"q": _qs(q), "role": q.get("item_role") or "",
                    "state": st, "done": st.get("status") == "submitted"}
            item["href"] = url_for("work_in_assignment", aid=a["id"], qid=q["id"])
            items.append(item)
            assignment_by_qid[q["id"]] = item
        a["items"] = items
        a["done"] = sum(1 for it in items if it["done"])
        a["total"] = len(items)
        a["next_item"] = next((it for it in items if not it["done"]), None)
        a["href"] = url_for("assignment_page", aid=a["id"])
        assigns.append(a)

    # 课程路径：章节内保留真实题目，空的章节也保留位置，明确显示“暂无题目”。
    chapter_cards = []
    for c in chapters.SITE_CHAPTERS:
        qs = []
        for q in all_questions:
            if q.get("chapter") != c["code"]:
                continue
            q = _qs(q)
            st = states.get(q["id"]) or {}
            q["state"] = st
            q["submitted"] = st.get("status") == "submitted"
            q["started"] = bool(st) and not q["submitted"]
            item = assignment_by_qid.get(q["id"])
            q["in_assignment"] = bool(item)
            q["href"] = item["href"] if item else url_for("work_question", qid=q["id"])
            if q["submitted"]:
                q["status_label"], q["status_label_en"] = "已交", "Done"
                q["action_label"], q["action_label_en"] = "查看", "Review"
            elif item:
                q["status_label"], q["status_label_en"] = "作业", "Assignment"
                q["action_label"], q["action_label_en"] = ("继续", "Continue") if q["started"] else ("开始", "Start")
            elif q["started"]:
                q["status_label"], q["status_label_en"] = "进行中", "In progress"
                q["action_label"], q["action_label_en"] = "继续", "Continue"
            else:
                q["status_label"], q["status_label_en"] = "未开始", "Not started"
                q["action_label"], q["action_label_en"] = "开始", "Start"
            qs.append(q)
        cc = dict(c)
        cc["questions"] = qs
        cc["total"] = len(qs)
        cc["done"] = sum(1 for q in qs if q["submitted"])
        cc["started"] = sum(1 for q in qs if q["started"])
        cc["empty"] = not qs
        chapter_cards.append(cc)

    # 当前章节：第一个还有未提交题目的章节；没有则最后一个有题章节。
    current_code = ""
    for c in chapter_cards:
        if c["total"] and c["done"] < c["total"]:
            current_code = c["code"]
            break
    for c in chapter_cards:
        c["current"] = c["code"] == current_code
        c["pct"] = round(c["done"] * 100 / c["total"]) if c["total"] else 0

    # 下一步：优先未完成的作业题；作业都交了再推练习；都没有则显示完成状态。
    next_step = None
    for a in assigns:
        if not a["next_item"]:
            continue
        it = a["next_item"]
        q = it["q"]
        started = bool(it["state"])
        next_step = {
            "kind": "assignment",
            "kicker": "本次作业",
            "kicker_en": "This assignment",
            "title": q.get("title") or "",
            "preview": q.get("preview") or "",
            "meta": a.get("title") or "",
            "done": a["done"],
            "total": a["total"],
            "action": "继续做题" if started else "开始做题",
            "action_en": "Continue" if started else "Start",
            "progress_label": "作业进度",
            "progress_label_en": "Assignment progress",
            "href": it["href"],
            "assignment_href": a["href"],
            "progress": round(a["done"] * 100 / a["total"]) if a["total"] else 0,
        }
        break

    if next_step is None:
        practice = []
        for c in chapter_cards:
            for q in c["questions"]:
                if not q["in_assignment"] and not q["submitted"]:
                    practice.append((c, q))
        # 已经动过手的题优先，避免让学生每次从第一题重新开始。
        practice.sort(key=lambda pair: (not pair[1]["started"], pair[1]["id"]))
        if practice:
            c, q = practice[0]
            next_step = {
                "kind": "practice",
                "kicker": "自由练习",
                "kicker_en": "Practice",
                "title": q.get("title") or "",
                "preview": q.get("preview") or "",
                "meta": f"{c['code']} · {c.get('cn') or ''}",
                "done": c["done"],
                "total": c["total"],
                "action": "继续做题" if q["started"] else "开始做题",
                "action_en": "Continue" if q["started"] else "Start",
                "progress_label": "章节进度",
                "progress_label_en": "Chapter progress",
                "href": q["href"],
                "assignment_href": "",
                "progress": c["pct"],
            }

    empty_chapters = [c for c in chapter_cards if c["empty"]]
    total_done = sum(1 for q in all_questions if (states.get(q["id"]) or {}).get("status") == "submitted")
    total_started = sum(1 for q in all_questions
                        if states.get(q["id"]) and (states.get(q["id"]) or {}).get("status") != "submitted")
    # 错题与复盘：读时派生，不在首页写任何错题记录。
    review_counts = {"open": 0, "review": 0, "passed": 0, "bookmark": 0, "all": 0}
    try:
        review_counts = student_review.list_rows(stu["id"], "open").get("counts") or review_counts
    except Exception:
        pass
    review_todo = int(review_counts.get("open") or 0) + int(review_counts.get("review") or 0)
    return render_template("student_home.html", next_step=next_step, assignments=assigns,
                           chapter_cards=chapter_cards, empty_chapters=empty_chapters, stu=stu,
                           total_done=total_done, total_started=total_started,
                           total_questions=len(all_questions),
                           review_todo=review_todo, review_counts=review_counts)


# ============================================================ 错题与复盘（学生）
REVIEW_STATUSES = ("open", "all", "passed", "bookmark", "review")


def _review_lang_override() -> str:
    if i18n.EN and (request.args.get("lang") or "").lower() == "zh":
        return "zh"
    return ""


def _review_display_zh() -> bool:
    return (not i18n.EN) or _review_lang_override() == "zh"


def _review_lang_switch() -> tuple[str, str]:
    if not i18n.EN:
        return "", ""
    args = request.args.to_dict()
    if args.get("lang") == "zh":
        args.pop("lang", None)
        label = "English"
    else:
        args["lang"] = "zh"
        label = "中文"
    args.update(request.view_args or {})
    return url_for(request.endpoint, **args), label


def _render_review_template(name: str, **ctx):
    """英文平台支持 ?lang=zh 只看复盘页；模板仍用原始中文源，不翻译内容。"""
    lang = _review_lang_override()
    ctx["lang_override"] = lang
    if not lang:
        return render_template(name, **ctx)
    app.update_template_context(ctx)
    ctx["EN"] = False
    ctx["LANG"] = "zh"
    env = app.jinja_env.overlay(loader=FileSystemLoader(str(APP_DIR / "templates")))
    return env.get_template(name).render(**ctx)


def _review_owned(aid: str):
    """页面入口：学生只能看自己的已交 attempt；教师试做/他人/未交一律 404。"""
    stu = _student()
    if not stu:
        abort(404)
    a = work_store.get_attempt(aid)
    if not a or a.get("student_id") != stu["id"] or _is_tryout_attempt(a):
        abort(404)
    return stu, a


def _review_owned_api(aid: str):
    stu = _student()
    if not stu:
        return None, None, (jsonify({"ok": False, "error": i18n.t("没有访问权限")}), 403)
    a = work_store.get_attempt(aid)
    if not a or a.get("student_id") != stu["id"] or _is_tryout_attempt(a):
        return None, None, (jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404)
    return stu, a, None


def _review_draft_payload(body: dict) -> dict:
    anchors = body.get("anchors") if isinstance(body.get("anchors"), dict) else {}
    checks = body.get("checks") if isinstance(body.get("checks"), dict) else {}
    reason = body.get("reason")
    reason = reason if isinstance(reason, str) else ""
    return {"anchors": anchors, "checks": checks, "reason": reason}


def _review_save_draft(stu: dict, aid: str, body: dict) -> bool:
    payload = _review_draft_payload(body)
    # 不截断用户输入：超限就明确拒绝，旧草稿原样保留。
    if len(payload["reason"]) > student_review.MAX_REASON:
        return False
    raw = json.dumps(payload, ensure_ascii=False)
    if len(raw) > student_review.MAX_PAYLOAD:
        return False
    rev = work_store.latest_revision(aid) or {}
    try:
        ahash = student_review.assessment_hash(aid)
        review_store.save_draft(stu["id"], aid, payload, rev.get("id") or "", ahash)
    except Exception:
        return False
    return True


def _public_correction(corr: dict, fb: dict) -> dict:
    result = student_review._json(corr.get("result_json"), {})
    current = (corr.get("base_revision_id") == fb.get("revision_id")
               and corr.get("base_assessment_hash") == fb.get("assessment_hash")
               and corr.get("status") not in ("stale",))
    status = corr.get("status") if current else "stale"
    return {"id": corr.get("id"), "status": status, "raw_status": corr.get("status"),
            "current": current, "created_at": corr.get("created_at") or 0,
            "finished_at": corr.get("finished_at") or 0,
            "summary": student_review._short(result.get("summary") or "", 160),
            "result": student_review._safe_result(result)}


@app.get("/student/review")
def student_review_list():
    stu = _student()
    if not stu:
        abort(404)
    status = (request.args.get("status") or "open").strip().lower()
    if status not in REVIEW_STATUSES:
        status = "open"
    source = (request.args.get("source") or "").strip().lower()
    if source not in ("", "assignment", "practice"):
        source = ""
    chapter = (request.args.get("chapter") or "").strip()
    data = student_review.list_rows(stu["id"], status, source, chapter,
                                    display_zh=_review_display_zh())
    for row in data["rows"]:
        row["submitted_fmt"] = _fmt_ts(row.get("submitted_at"))
    switch_url, switch_label = _review_lang_switch()
    return _render_review_template("review_list.html", data=data, rows=data["rows"],
                                   counts=data["counts"], status=status, source=source,
                                   chapter=chapter, labels=student_review.LABELS,
                                   source_labels=student_review.SOURCE_LABELS,
                                   site_chapters=chapters.SITE_CHAPTERS,
                                   switch_url=switch_url, switch_label=switch_label)


@app.get("/student/review/<aid>")
def student_review_detail(aid: str):
    stu, a = _review_owned(aid)
    fb = student_review.assessment(aid, stu["id"], display_zh=_review_display_zh())
    if not fb:
        abort(404)
    fb["submitted_fmt"] = _fmt_ts(fb.get("submitted_at"))
    fb["form"] = student_review.correction_form(fb)
    switch_url, switch_label = _review_lang_switch()
    return _render_review_template("review_detail.html", fb=fb, labels=student_review.LABELS,
                                   source_labels=student_review.SOURCE_LABELS,
                                   ai_labels=student_review.AI_LABELS,
                                   switch_url=switch_url, switch_label=switch_label)


@app.get("/api/student/review/<aid>")
def api_student_review(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    return jsonify(student_review.public_feedback(fb, include_detail=True))


@app.get("/api/attempts/<aid>/feedback")
def api_attempt_feedback(aid: str):
    """做题页入口：只回已交提交的安全反馈；教师试做不进入错题。"""
    a = work_store.get_attempt(aid)
    if not a or _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404
    stu = _student()
    if not stu or a.get("student_id") != stu["id"]:
        return jsonify({"ok": False, "error": i18n.t("没有访问权限")}), 403
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 404
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    return jsonify(student_review.public_feedback(fb, include_detail=False))


@app.post("/api/student/review/<aid>/bookmark")
def api_student_review_bookmark(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True) or {}
    val = body.get("bookmark")
    flag = val is True or val == 1 or str(val).lower() in ("1", "true", "yes", "on")
    mark = review_store.set_bookmark(stu["id"], aid, flag)
    return jsonify({"ok": True, "bookmark": bool(mark.get("bookmark"))})


@app.post("/api/student/review/<aid>/note")
def api_student_review_note(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True) or {}
    note = body.get("note")
    if note is None:
        note = ""
    if not isinstance(note, str):
        return jsonify({"ok": False, "error": i18n.t("笔记应为文本")}), 400
    if len(note) > student_review.MAX_NOTE:
        return jsonify({"ok": False, "error": i18n.t("笔记最多 1000 字")}), 400
    mark = review_store.set_note(stu["id"], aid, note)
    return jsonify({"ok": True, "note": mark.get("note") or ""})


@app.post("/api/student/review/<aid>/draft")
def api_student_review_draft(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    if not work_store.get_submission(aid):
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    body = request.get_json(silent=True) or {}
    if not _review_save_draft(stu, aid, body):
        return jsonify({"ok": False,
                        "error": i18n.t("草稿超过长度限制，未保存；原草稿保留")}), 400
    rev = work_store.latest_revision(aid) or {}
    return jsonify({"ok": True, "revision_id": rev.get("id") or "",
                    "assessment_hash": student_review.assessment_hash(aid)})


@app.post("/api/student/review/<aid>/corrections")
def api_student_review_correction(aid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    # 旧 tab 防串：必须携带提交时看到的 base revision + 有效判定 hash。
    base_rev = str(body.get("base_revision_id") or "").strip()
    base_hash = str(body.get("assessment_hash") or "").strip()
    if not base_rev or not base_hash:
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("缺少提交版本，请刷新后重试"),
                        "code": "revision_mismatch"}), 409
    if base_rev != (fb.get("revision_id") or "") or base_hash != (fb.get("assessment_hash") or ""):
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                        "code": "revision_mismatch",
                        "revision_id": fb.get("revision_id") or "",
                        "assessment_hash": fb.get("assessment_hash") or ""}), 409
    prepared, bad = student_review.prepare_correction(stu["id"], aid, body)
    if bad:
        _review_save_draft(stu, aid, body)
        return bad
    # 从准备到创建之间 teacher/AI 可能已改有效判定；旧 tab 不能被新 hash 放行。
    if (prepared.get("base_revision_id") != base_rev
            or prepared.get("base_assessment_hash") != base_hash):
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                        "code": "revision_mismatch",
                        "revision_id": prepared.get("base_revision_id") or "",
                        "assessment_hash": prepared.get("base_assessment_hash") or ""}), 409
    initial_status = "needs_review" if prepared.get("too_long") else "pending"
    initial_result = ({"summary": "",
                       "message": "原文加本次补充理由超过 %d 字，系统不截断判分，需人工复核。"
                                  % student_review.MAX_COMBINED}
                      if prepared.get("too_long") else None)
    try:
        outcome = review_store.create_correction_idempotent(
            stu["id"], aid, prepared["base_revision_id"], prepared["base_assessment_hash"],
            prepared["payload"], prepared["input_hash"],
            max_attempts=review_queue.MAX_ATTEMPTS, status=initial_status,
            result=initial_result, failed_limit=2)
    except ValueError as exc:
        _review_save_draft(stu, aid, body)
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not outcome.get("ok"):
        if outcome.get("conflict"):
            _review_save_draft(stu, aid, body)
            return jsonify({"ok": False, "error": i18n.t("原提交或有效判定已更新，请刷新后重试"),
                            "code": "revision_mismatch",
                            "revision_id": outcome.get("revision_id") or "",
                            "assessment_hash": outcome.get("assessment_hash") or ""}), 409
        if outcome.get("retry_limit"):
            return jsonify({"ok": False,
                            "error": i18n.t("这次订正核验已连续失败，请检查内容后再试。")}), 429
        return jsonify({"ok": False, "error": i18n.t("这次订正暂时无法创建")}), 500
    corr = outcome.get("correction") or {}
    if not outcome.get("existing") and corr.get("status") == "pending":
        grading_queue.ensure_worker()
    return jsonify({"ok": True, "correction_id": corr.get("id"),
                    "status": corr.get("status") or "pending",
                    "revision_id": prepared["base_revision_id"],
                    "assessment_hash": prepared["base_assessment_hash"]}), 202


@app.get("/api/student/review/<aid>/corrections/<cid>")
def api_student_review_correction_status(aid: str, cid: str):
    stu, a, err = _review_owned_api(aid)
    if err:
        return err
    corr = review_store.get_correction_for_owner(cid, stu["id"], aid)
    if not corr:
        return jsonify({"ok": False, "error": i18n.t("没有这次订正")}), 404
    fb = student_review.assessment(aid, stu["id"])
    if not fb:
        return jsonify({"ok": False, "error": i18n.t("没有这份复盘")}), 404
    return jsonify({"ok": True, **_public_correction(corr, fb)})


TEST_DEMO_ATTEMPT = "at_d9fc36c9264e"
TUTOR_TEST_STUDENT = "90000002"
TUTOR_TEST_CODE = "TUTOR-TEST2"


def _grading_test_card(aid: str, label: str) -> dict | None:
    a = work_store.get_attempt(aid)
    sub = work_store.get_submission(aid)
    if not a or not sub:
        return None
    q = store.get(a.get("question_id") or "") or {}
    fin = grading_mod.compute_final(aid, q, include_items=False)
    return {
        "attempt_id": aid,
        "label": label,
        "code": q.get("code") or "",
        "submitted_fmt": _fmt_ts(a.get("submitted_at") or sub.get("ts")),
        "status_label": _grade_status_label(fin),
        "final": fin,
        "possible": fin.get("possible") or q.get("points") or 10,
    }


@app.get("/grading")
def grading():
    """作业复核批改总入口。"""
    rows = []
    for a in store.list_assignments():
        subs = work_store.assignment_submissions(a["id"])
        submitted = [r for r in subs if r.get("sub_ts")]
        fins = [grading_mod.compute_final(r["attempt_id"], include_items=False) for r in submitted]
        rows.append({"a": a, "n": len(subs), "n_sub": len(submitted),
                     "n_review": sum(1 for f in fins if not f.get("review_status")),
                     "n_inter": sum(1 for f in fins
                                    if not (f.get("interaction") or {}).get("complete")),
                     "n_todo": sum(1 for f in fins
                                   if f.get("status") in ("pending", "failed", "needs_review"))})
    test_cards = [_grading_test_card(TEST_DEMO_ATTEMPT, "test")]
    test2 = work_store.demo_submission_id(TUTOR_TEST_STUDENT, TUTOR_TEST_CODE)
    if test2:
        test_cards.append(_grading_test_card(test2, "test2"))
    return render_template("grading.html", rows=rows, test_cards=[card for card in test_cards if card])


@app.get("/chapters/<code>")
def chapter(code: str):
    c = chapters.get(code)
    if not c:
        abort(404)
    qs = [_qs(q) for q in store.list_by_chapter(c["code"], include_followup_flag=True)]
    return render_template("chapter.html", c=c, questions=qs)


@app.get("/questions/<qid>")
def question(qid: str):
    """对照视图：左学生、右教师，一屏核对。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("compare.html", q=_qs(q), c=chapters.get(q["chapter"]),
                           followups=store.list_followups(qid))


@app.get("/questions/<qid>/student")
def question_student(qid: str):
    """学生视图：只有题面与通用交付要求。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("question_student.html", q=_qs(q), c=chapters.get(q["chapter"]))


@app.get("/questions/<qid>/teacher")
def question_teacher(qid: str):
    """教师视图：评分依据 + 标准解答 + 设计依据（不链接给学生）。"""
    q = store.get(qid)
    if not q:
        abort(404)
    return render_template("question_teacher.html", q=_qs(q), c=chapters.get(q["chapter"]),
                           followups=store.list_followups(qid))


@app.get("/followups/<fid>")
def followup_detail(fid: str):
    """教师查看独立纸面 Follow-up；学生端不暴露。"""
    f = store.get_followup(fid)
    if not f:
        abort(404)
    parent = store.get(f.get("parent_question_id") or "") if f.get("parent_question_id") else None
    return render_template("followup.html", f=f, parent=parent,
                           statement_html=md.render(f.get("statement") or ""),
                           solution_html=md.render(f.get("solution") or ""))


@app.get("/questions/<qid>/submissions")
def question_submissions_page(qid: str):
    """教师的"这题谁做了"：不分套题，散题也算。"""
    q = store.get(qid)
    if not q:
        abort(404)
    rows = work_store.question_submissions(qid)
    for r in rows:
        v = r.get("verdict") or {}
        r["n_ok"] = sum(1 for x in v.values() if x.get("ok") is True)
        r["n_bad"] = sum(1 for x in v.values() if x.get("ok") is False)
        r["n_manual"] = sum(1 for x in v.values() if x.get("ok") is None)
        r["missing_n"] = len(r.get("missing") or [])
        r["started_fmt"] = _fmt_ts(r.get("started_at"))
        r["submitted_fmt"] = _fmt_ts(r.get("sub_ts"))
        r["is_submitted"] = bool(r.get("sub_ts") or r.get("submitted_at")
                                 or r.get("status") == "submitted")
        r["answer_summary"] = _answer_summary(r.get("sub_text") or "")
        r["final"] = grading_mod.compute_final(r["attempt_id"], q, include_items=False)
        r["status_label"] = _grade_status_label(r["final"])
    return render_template("question_submissions.html", q=_qs(q), rows=rows)


def _answer_summary(text: str, limit: int = 90) -> str:
    """列表用的安全摘要：只取纯文本，模板负责转义，不渲染 HTML。"""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip() + "…"


@app.get("/assignments/<aid>")
def assignment_page(aid: str):
    """学生版：一次作业里的题（L01 / L02 / 融合）。"""
    a = store.get_assignment(aid)
    if not a:
        abort(404)
    qs = store.assignment_questions(aid)
    stu = _student()
    states = work_store.attempt_states(stu["id"], [q["id"] for q in qs]) if stu else {}
    items = []
    for q in qs:
        st = states.get(q["id"]) or {}
        items.append({"q": _qs(q), "role": q.get("item_role") or "", "state": st,
                      "done": st.get("status") == "submitted"})
    return render_template("assignment.html", a=a, items=items, stu=stu)

# ============================================================ 作答层

import ai_helper          # noqa: E402
import ai_review          # noqa: E402
import anchors as anchor_mod   # noqa: E402
import validators         # noqa: E402
import tutor_evidence     # noqa: E402
import answer_annotations  # noqa: E402

work_store.init()
# 固定大小的进程内 daemon 线程池；跨进程 claim 靠 SQLite lease。
# 不在 import 时启动：Gunicorn --preload master 会把线程带进 fork；改为首个请求延迟启动。

# 交卷后是否锁卷：测试期不锁（默认），正式投入使用设 MATH_LOCK=1。
# 锁了以后：不能改、不能问、不能再交，只能看自己交过的答案和判定。
LOCK_AFTER_SUBMIT = os.environ.get("MATH_LOCK", "0") == "1"

# 每道题的助教问答硬上限。第 10 轮开始提示剩余轮数，答满 15 轮后锁住输入。
ASK_LIMIT = 15
ASK_WARN_AT = 10


def _student():
    """学生身份只来自登录 session；不再接受任何「填学号即进入」的 cookie。"""
    if session.get("role") != "student":
        return None
    return work_store.get_student(session.get("student_id") or "")


def _teacher():
    if session.get("role") != "teacher":
        return None
    return work_store.get_teacher_by_username(session.get("teacher_username") or "")


def _teacher_name() -> str:
    return session.get("teacher_username") or "teacher"


def _finite_number(value, default=None):
    if value in (None, ""):
        return default
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _revision_guard(aid: str, body: dict):
    """教师写评分前校验页面 revision；旧 tab 不能给新提交打分。"""
    latest = work_store.latest_revision(aid)
    req = str(body.get("revision_id") or "").strip()
    if latest:
        if req != latest.get("id"):
            return None, (jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                                   "code": "revision_mismatch"}), 409)
        return latest, None
    sub = work_store.get_submission(aid)
    if not sub:
        return None, (jsonify({"ok": False, "error": "还没有提交"}), 400)
    # 旧数据没有 revision：只允许空 revision，且只能按 legacy 处理。
    if req:
        return None, (jsonify({"ok": False, "error": "提交版本不存在",
                               "code": "revision_mismatch"}), 409)
    return None, None


_ANCHOR_PUBLIC = ("key", "type", "label", "hint", "dim", "count", "rows", "cols",
                  "labels", "min", "max", "maxlen")
_CHECK_PUBLIC = ("id", "kind", "title", "prompt", "inputs")


def _public_anchor(a: dict) -> dict:
    """作答页只需要画输入框的字段；reference / validator 留在服务端。

    min/max 只对 vectors 开放（控件行数上下限）；number 的判分区间绝不能公开。
    """
    out = {k: a.get(k) for k in _ANCHOR_PUBLIC if k in a and k not in ("min", "max")}
    if a.get("type") == "vectors":
        for k in ("min", "max"):
            if k in a:
                out[k] = a[k]
    return out


def _public_check(c: dict) -> dict:
    """作答页只需要标题、提示和输入形状；evaluator / reference_inputs 留在服务端。"""
    out = {k: c.get(k) for k in _CHECK_PUBLIC if k in c}
    if c.get("inputs"):
        out["inputs"] = [{k: v for k, v in (inp or {}).items()
                          if k in ("key", "type", "dim", "count", "rows", "cols", "label", "labels", "maxlen")}
                         for inp in c["inputs"]]
    return out


def _work_ctx(assignment, q: dict) -> dict:
    q = _qs(q)
    return dict(assignment=assignment or {"id": "", "title": ""}, q=q,
                ask_limit=ASK_LIMIT, ask_warn_at=ASK_WARN_AT,
                anchors=json.dumps([_public_anchor(a) for a in (q.get("anchors") or [])],
                                   ensure_ascii=False),
                ui=json.dumps(q.get("ui") or {}, ensure_ascii=False),
                checks=json.dumps([_public_check(c) for c in (q.get("checks") or [])],
                                  ensure_ascii=False))


def _work_lang_url(lang: str) -> str:
    args = dict(request.view_args or {})
    args["lang"] = lang
    return url_for(request.endpoint, **args)


def _work_page_ctx(assignment, q: dict, tryout: bool = False,
                   teacher: str = "") -> dict:
    ctx = _work_ctx(assignment, q)
    ctx["work_lang"] = "en"
    ctx["work_js_lang"] = ""
    ctx["lang_switch_url"] = _work_lang_url("zh")
    ctx["tryout"] = tryout
    ctx["tryout_user"] = teacher
    if tryout:
        ctx["back_url"] = url_for("question_teacher", qid=q["id"])
        ctx["back_label"] = "← 教师视图"
        ctx["back_label_en"] = "← Teacher view"
        ctx["model_url"] = url_for("teacher_ai_page")
    elif assignment and assignment.get("id"):
        ctx["back_url"] = url_for("assignment_page", aid=assignment["id"])
        ctx["back_label"] = "← 作业"
        ctx["back_label_en"] = "← Assignment"
    else:
        ctx["back_url"] = url_for("index") + "#path"
        ctx["back_label"] = "← 学习路径"
        ctx["back_label_en"] = "← Learning path"
    return ctx


_ZH_IDENTITY_KEYS = ("id", "code", "status", "chapter", "points", "anchor_points",
                     "answer_points", "interaction_points", "missing_penalty")


def _zh_display(q: dict) -> dict | None:
    """中文覆盖只做内容层；运行身份（id/code/status/章节/分值）始终取真实 q。"""
    zh = work_zh.get(q)
    if not zh:
        return None
    out = dict(zh)
    for key in _ZH_IDENTITY_KEYS:
        if key in q:
            out[key] = q[key]
    return out


def _work_display_q(q: dict, lang: str) -> dict:
    if (lang or "").strip().lower() == "zh":
        return _zh_display(q) or q
    return q


def _render_work_zh(assignment, q: dict, tryout: bool = False,
                    teacher: str = ""):
    """用不翻译的原始模板渲染中文做题页；英文主库不动。"""
    zh = _zh_display(q)
    if not zh:
        return None
    ctx = _work_ctx(assignment, zh)
    ctx["work_lang"] = "zh"
    ctx["work_js_lang"] = "zh"
    ctx["lang_switch_url"] = _work_lang_url("en")
    ctx["tryout"] = tryout
    ctx["tryout_user"] = teacher
    if tryout:
        ctx["back_url"] = url_for("question_teacher", qid=q["id"])
        ctx["back_label"] = "← 教师视图"
        ctx["back_label_en"] = "← Teacher view"
        ctx["model_url"] = url_for("teacher_ai_page")
    elif assignment and assignment.get("id"):
        ctx["back_url"] = url_for("assignment_page", aid=assignment["id"])
        ctx["back_label"] = "← 作业"
        ctx["back_label_en"] = "← Assignment"
    else:
        ctx["back_url"] = url_for("index") + "#path"
        ctx["back_label"] = "← 学习路径"
        ctx["back_label_en"] = "← Learning path"
    app.update_template_context(ctx)
    ctx["EN"] = False
    ctx["LANG"] = "zh"
    env = app.jinja_env.overlay(loader=FileSystemLoader(str(APP_DIR / "templates")))
    return env.get_template("work.html").render(**ctx)


@app.get("/assignments/<aid>/q/<qid>")
def work_in_assignment(aid: str, qid: str):
    a = store.get_assignment(aid)
    q = store.get(qid)
    if not a or not q:
        abort(404)
    tryout = session.get("role") == "teacher"
    teacher = session.get("teacher_username") or ""
    if (request.args.get("lang") or "").strip().lower() == "zh":
        html = _render_work_zh(a, q, tryout=tryout, teacher=teacher)
        if html is not None:
            return html
    return render_template("work.html", **_work_page_ctx(a, q, tryout=tryout, teacher=teacher))


@app.get("/q/<qid>")
def work_question(qid: str):
    """练习入口：不进作业也能做（assignment 记为空）。"""
    q = store.get(qid)
    if not q:
        abort(404)
    tryout = session.get("role") == "teacher"
    teacher = session.get("teacher_username") or ""
    if (request.args.get("lang") or "").strip().lower() == "zh":
        html = _render_work_zh(None, q, tryout=tryout, teacher=teacher)
        if html is not None:
            return html
    return render_template("work.html", **_work_page_ctx(None, q, tryout=tryout, teacher=teacher))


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
    cats = [(cid, (en if i18n.EN else zh)) for cid, zh, en in ai_presets.CATEGORIES]
    endpoint = "api_teacher_ai_" if is_teacher else "api_student_ai_"
    return render_template("student_ai.html", stu=stu, cfg=cfg,
                           masked=_mask_key(cfg.get("api_key") or ""),
                           default_model=ai_helper.MODEL,
                           providers=ai_presets.public(i18n.LANG),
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


def _ai_cfg_from(body: dict, stu_id: str | None = None, old: dict | None = None) -> dict:
    """表单 → 配置。密钥留空 = 不修改；连同 clear 一起给别的东西时以 clear 为准。"""
    if old is None:
        old = work_store.get_ai(stu_id) if stu_id else {}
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


@app.post("/api/student/ai")
def api_student_ai_save():
    stu = _student()
    if not stu:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(silent=True) or {}
    if body.get("clear"):
        work_store.clear_ai(stu["id"])
        return jsonify({"ok": True, "cleared": True})
    old = work_store.get_ai(stu["id"])
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    if not _base_key(body.get("base_url") or ""):
        # 接口地址清空 = 用回平台默认；不要留下一个没有地址的 Key。
        work_store.clear_ai(stu["id"])
        return jsonify({"ok": True, "cleared": True})
    cfg = _ai_cfg_from(body, stu["id"])
    if cfg["base_url"] and not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    if cfg["base_url"] and not cfg["api_key"]:
        return jsonify({"ok": False, "error": i18n.t("填了自己的接口地址，就要一起填密钥")}), 400
    work_store.set_ai(stu["id"], cfg["base_url"], cfg["api_key"], cfg["model"],
                      cfg["gen_model"], cfg["review_model"])
    return jsonify({"ok": True, "masked": _mask_key(cfg["api_key"])})


@app.post("/api/student/ai/test")
def api_student_ai_test():
    stu = _student()
    if not stu:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(silent=True) or {}
    old = work_store.get_ai(stu["id"])
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    cfg = _ai_cfg_from(body, stu["id"])
    if cfg["base_url"] and not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    if cfg["base_url"] and not cfg["api_key"]:
        return jsonify({"ok": False, "error": i18n.t("填了自己的接口地址，就要一起填密钥")}), 400
    res = ai_helper.ping(cfg if cfg["base_url"] else {})
    res["ok"] = bool(res.get("ok"))
    return jsonify(res)


@app.post("/api/student/ai/models")
def api_student_ai_models():
    """拉一次 OpenAI 兼容的 /models；拿不到就让用户手填模型名。"""
    stu = _student()
    if not stu:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(silent=True) or {}
    old = work_store.get_ai(stu["id"])
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    cfg = _ai_cfg_from(body, stu["id"])
    if not cfg["base_url"]:
        return jsonify({"ok": False, "error": i18n.t("先选一个服务商，或填接口地址")}), 400
    if not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    res = ai_helper.list_models(cfg["base_url"], cfg["api_key"])
    return jsonify(res)


@app.post("/api/teacher/ai")
def api_teacher_ai_save():
    """教师出题模型：平台级一份（以后按教师账号分）。"""
    body = request.get_json(silent=True) or {}
    if body.get("clear"):
        work_store.clear_teacher_ai()
        return jsonify({"ok": True, "cleared": True})
    old = work_store.get_teacher_ai()
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    if not _base_key(body.get("base_url") or ""):
        work_store.clear_teacher_ai()
        return jsonify({"ok": True, "cleared": True})
    cfg = _ai_cfg_from(body, old=old)
    if cfg["base_url"] and not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    if cfg["base_url"] and not cfg["api_key"]:
        return jsonify({"ok": False, "error": i18n.t("填了自己的接口地址，就要一起填密钥")}), 400
    work_store.set_teacher_ai(cfg["base_url"], cfg["api_key"], cfg["model"],
                              cfg["gen_model"], cfg["review_model"])
    return jsonify({"ok": True, "masked": _mask_key(cfg["api_key"])})


@app.post("/api/teacher/ai/test")
def api_teacher_ai_test():
    body = request.get_json(silent=True) or {}
    old = work_store.get_teacher_ai()
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    cfg = _ai_cfg_from(body, old=old)
    if cfg["base_url"] and not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    if cfg["base_url"] and not cfg["api_key"]:
        return jsonify({"ok": False, "error": i18n.t("填了自己的接口地址，就要一起填密钥")}), 400
    res = ai_helper.ping(cfg if cfg["base_url"] else {})
    res["ok"] = bool(res.get("ok"))
    return jsonify(res)


@app.post("/api/teacher/ai/models")
def api_teacher_ai_models():
    body = request.get_json(silent=True) or {}
    old = work_store.get_teacher_ai()
    bad = _key_reuse_guard(body, old)
    if bad:
        return jsonify({"ok": False, "error": bad}), 400
    cfg = _ai_cfg_from(body, old=old)
    if not cfg["base_url"]:
        return jsonify({"ok": False, "error": i18n.t("先选一个服务商，或填接口地址")}), 400
    if not cfg["base_url"].startswith(("http://", "https://")):
        return jsonify({"ok": False, "error": i18n.t("接口地址要以 http:// 或 https:// 开头")}), 400
    return jsonify(ai_helper.list_models(cfg["base_url"], cfg["api_key"]))


@app.post("/api/attempt")
def api_attempt():
    stu = _student()
    tryout = False
    if stu:
        sid = stu["id"]
        external_id = stu["external_id"]
    elif session.get("role") == "teacher":
        sid = _teacher_tryout_sid()
        external_id = ""
        tryout = True
    else:
        return jsonify({"ok": False, "need_student": True}), 401
    body = request.get_json(force=True, silent=True) or {}
    q = store.get(body.get("question_id") or "")
    if not q:
        return jsonify({"ok": False, "error": i18n.t("没有这道题")}), 404
    qd = _work_display_q(q, body.get("lang") or "")
    a = work_store.open_attempt(sid, body.get("assignment_id") or "", q["id"])
    sub = work_store.get_submission(a["id"])
    return jsonify({"ok": True, "attempt": a, "submission": sub, "tryout": tryout,
                    "draft": work_store.last_snapshot(a["id"]),
                    **work_store.tutor_visibility(a["id"]),
                    "solution_html": _qs(qd)["solution_html"] if sub else "",
                    "messages": work_store.messages(a["id"]),
                    "tutor_references": [] if tryout else work_store.tutor_references(a["id"]),
                    "dispositions": work_store.dispositions(a["id"]),
                    "checks": work_store.check_summary(a["id"]),
                    "student": {"id": sid, "external_id": external_id}})


@app.post("/api/attempts/<aid>/save")
def api_save(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    body = request.get_json(force=True, silent=True) or {}
    first = work_store.snapshot_count(aid) == 0
    kind = body.get("kind") or "auto"
    if not isinstance(kind, str) or kind in ("before_ai", "after_ai", "final"):
        kind = "auto"
    snid = work_store.add_snapshot(aid, kind,
                                   body.get("blocks") or {}, body.get("text") or "",
                                   anchors=body.get("anchors") or {})
    if snid is not None:
        after_reply = tutor_evidence.reply_id(body.get("after_reply_id"))
        work_store.log_event(aid, "MAKE_ATTEMPT" if first else "REVISE_ANSWER",
                             {"chars": len(body.get("text") or ""), "snapshot_id": snid,
                              "after_reply_id": after_reply})
    return jsonify({"ok": True, "snapshot": snid})


@app.post("/api/attempts/<aid>/check/<cid>")
def api_check(aid: str, cid: str):
    """跑一条三步校验：判 → 落一行 check_runs → 回结果。不拦提交。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    q = store.get(a["question_id"]) or {}
    conf = next((c for c in (q.get("checks") or []) if c.get("id") == cid), None)
    if not conf:
        return jsonify({"ok": False, "error": i18n.t("没有这条校验")}), 404
    body = request.get_json(force=True, silent=True) or {}
    inputs = body.get("inputs") or {}
    ctx = body.get("anchors") or {}
    ev = conf.get("evaluator") or {}
    fields = conf.get("inputs") or []
    key = conf.get("answer_key") or (fields[0].get("key") if fields else None)
    answer = inputs.get(key) if key else inputs
    try:
        res = validators.check(ev, answer, ctx)
    except validators.BadParams as exc:
        return jsonify({"ok": False, "error": i18n.t("这条校验的配置有问题：") + str(exc)}), 500
    run_id = work_store.add_check_run(aid, cid, inputs, res.get("ok"), res.get("detail", ""),
                                      (ev or {}).get("name", ""))
    work_store.log_event(aid, "CHECK_RUN", {"check_id": cid, "ok": res.get("ok")})
    summary = work_store.check_summary(aid).get(cid) or {}
    return jsonify({"ok": True, "result": res, "run_id": run_id, "runs": summary.get("n", 1)})


@app.post("/api/attempts/<aid>/ask")
def api_ask(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    body = request.get_json(force=True, silent=True)
    body = body if isinstance(body, dict) else {}
    message = body.get("message")
    message = message.strip() if isinstance(message, str) else ""
    if not message:
        return jsonify({"ok": False, "error": i18n.t("没有提问")}), 400
    text = body.get("text") if isinstance(body.get("text"), str) else ""
    values = body.get("anchors") if isinstance(body.get("anchors"), dict) else {}
    blocks = body.get("blocks") if isinstance(body.get("blocks"), dict) else {}
    q = store.get(a["question_id"]) or {}
    page_lang = "zh" if body.get("lang") == "zh" else "en"
    tutor_question = _work_display_q(q, page_lang)
    scope = tutor_evidence.question_scope(body.get("scope"), text, message,
                                         tutor_question.get("statement") or "")
    try:
        asked, user_mid, msgs = work_store.record_tutor_ask(
            aid, message, blocks, text, values, scope, ASK_LIMIT,
            tutor_evidence.reply_id(body.get("after_reply_id")))
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    if user_mid is None:
        return jsonify({"ok": False, "limit_reached": True,
                        "error": i18n.t("本题问答已达上限（15 轮），不能再问了。请基于已有提示继续作答。"),
                        "asked": asked, "ask_limit": ASK_LIMIT, "remaining": 0}), 429
    round_no = asked
    previous = msgs[-1] if msgs and msgs[-1]["role"] == "assistant" else None
    last_hint = (work_store.last_tutor_hint_level(aid, previous) if previous
                 and previous.get("prompt_version") == ai_helper.PROMPT_VERSION else None)
    res = ai_helper.ask(tutor_question, message, text, values, msgs[-10:],
                        last_hint_level=last_hint, page_lang=page_lang,
                        selected_excerpt=scope.get("quote", "") if scope.get("kind") == "selection" else "",
                        ai_cfg=work_store.get_ai(a["student_id"]))
    mid = work_store.record_tutor_reply(aid, user_mid, res)
    remaining = max(0, ASK_LIMIT - round_no)
    warning = ""
    if round_no >= ASK_WARN_AT:
        warning = (f"本题问答上限 {ASK_LIMIT} 轮，这是第 {round_no} 轮，"
                   f"还剩 {remaining} 轮。请把问题集中在当前题目上。")
    return jsonify({"ok": True, "reply": res["text"], "level": res["level"],
                    "model": res["model"], "message_id": mid,
                    "reference": tutor_evidence.selection_reference(scope, text, mid, round_no),
                    "stub": res.get("stub", False),
                    "asked": round_no, "ask_limit": ASK_LIMIT,
                    "remaining": remaining, "warning": warning,
                    "limit_reached": remaining <= 0})


@app.post("/api/attempts/<aid>/tutor-seen")
def api_tutor_seen(aid: str):
    body = request.get_json(silent=True)
    if not isinstance(body, dict) or not tutor_evidence.reply_id(body.get("message_id")):
        return jsonify({"ok": False}), 400
    blocks, text, anchors = (body.get(key) for key in ("blocks", "text", "anchors"))
    if not isinstance(blocks, dict) or not isinstance(text, str) or not isinstance(anchors, dict):
        return jsonify({"ok": False}), 400
    sid = work_store.record_tutor_seen(
        aid, body["message_id"], blocks, text, anchors, tutor_evidence.reply_id(body.get("after_reply_id")))
    return (jsonify({"ok": True, "snapshot": sid}) if sid else (jsonify({"ok": False}), 404))


def _revalidated_checks(attempt_id: str, q: dict, anchors: dict) -> dict:
    """Freeze checks after deterministic re-evaluation at submit time.

    Re-run the latest real ``check_runs`` inputs against the *current* anchors and
    current check config. This keeps a pass from surviving an anchor edit (e.g.
    lambda changed after c2 passed) without creating a fake run or calling a model.
    The real run count/timestamp stay untouched.
    """
    runs = work_store.check_runs(attempt_id)
    summary = work_store.check_summary(attempt_id)
    latest: dict[str, dict] = {}
    counts: dict[str, int] = {}
    for r in runs:
        cid = r.get("check_id") or ""
        latest[cid] = r
        counts[cid] = counts.get(cid, 0) + 1
    out: dict[str, dict] = {}
    for conf in q.get("checks") or []:
        if not isinstance(conf, dict):
            continue
        cid = conf.get("id") or ""
        run = latest.get(cid)
        if not run:
            continue
        inputs = run.get("inputs") or {}
        fields = conf.get("inputs") or []
        key = conf.get("answer_key") or (fields[0].get("key") if fields else None)
        answer = inputs.get(key) if key else inputs
        try:
            res = validators.check(conf.get("evaluator") or {}, answer, anchors)
            ok, detail = res.get("ok"), res.get("detail") or ""
        except validators.BadParams as exc:
            ok, detail = False, "提交时无法按当前配置重核验：" + str(exc)
        except Exception as exc:
            ok, detail = False, "提交时重核验失败：" + str(exc)
        prev = summary.get(cid) or {}
        out[cid] = {"ok": ok, "detail": detail,
                    "ts": prev.get("ts") or run.get("ts") or 0,
                    "n": prev.get("n") or counts.get(cid, 0)}
    return out


@app.post("/api/attempts/<aid>/submit")
def api_submit(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if a.get("locked"):
        return jsonify({"ok": False, "error": i18n.t("本题已提交")}), 400
    body = request.get_json(force=True, silent=True) or {}
    blocks = body.get("blocks") or {}
    text = body.get("text") or ""
    values = body.get("anchors") or {}
    q = store.get(a["question_id"]) or {}
    qd = _work_display_q(q, body.get("lang") or "")
    code = q.get("code") or ""
    is_zh = (body.get("lang") or "").strip().lower() == "zh"
    spec = (qd.get("anchors") if is_zh else q.get("anchors")) or []
    spec_disp = qd.get("anchors") or spec

    verdict = anchor_mod.validate(code, values, spec) if code else {}
    missing = [s["label"] for s in spec_disp
               if values.get(s["key"]) in (None, "", [], {})]
    points = float(q.get("points") or 10)
    penalty = float(q.get("missing_penalty") if q.get("missing_penalty") is not None else 0.2)
    auto_score = max(0.0, points * (1 - penalty * len(missing)))

    is_tryout = _is_tryout_attempt(a)
    binding = rubrics.find_for_question(q)
    frozen_rubric = rubrics.frozen(binding["rubric"]) if binding.get("ok") else {}
    rubric_ver = (binding.get("version") or "") if binding.get("ok") else ""
    rubric_hash = (binding.get("hash") or "") if binding.get("ok") else ""
    rubric_policy = (binding.get("policy") or {}) if binding.get("ok") else {}
    checks = _revalidated_checks(aid, q, values)
    snid = work_store.add_snapshot(aid, "final", blocks, text, anchors=values, force=True)
    rev_id = work_store.save_submission(
        aid, blocks, values, text, verdict, missing, auto_score,
        lock=LOCK_AFTER_SUBMIT, question=q, rubric=frozen_rubric,
        rubric_version=rubric_ver, rubric_hash=rubric_hash,
        checks=checks, policy=rubric_policy)
    job = {}
    if not is_tryout:
        job = grading_queue.enqueue(aid, rev_id)
        grading_queue.ensure_worker()
    work_store.log_event(aid, "SUBMIT", {"chars": len(text), "missing": len(missing),
                                         "anchors": len(spec), "auto_score": auto_score,
                                         "tryout": is_tryout, "revision_id": rev_id,
                                         "snapshot_id": snid,
                                         "after_reply_id": tutor_evidence.reply_id(body.get("after_reply_id")),
                                         "rubric_version": binding.get("version") or "",
                                         "rubric_ok": bool(binding.get("ok")),
                                         "job_id": job.get("id") or ""})

    if not is_tryout:
        ev = work_store.log_event(aid, "SCORE", {"items": len(verdict)})
        for key, r in verdict.items():
            if r.get("ok") is False:
                work_store.memory_add(a["student_id"],
                                      f"{code} 的 {key} 判定未通过：{r.get('detail','')}",
                                      "anchor_fail", ev, node=q.get("chapter", ""))

    cfg_checks = (qd.get("checks") if is_zh else q.get("checks")) or []
    ran = sum(1 for c in cfg_checks if c.get("id") in work_store.check_summary(aid))
    return jsonify({"ok": True, "verdict": verdict, "missing": missing,
                    "auto_score": auto_score, "points": points,
                    "checks_total": len(cfg_checks), "checks_ran": ran,
                    "locked": LOCK_AFTER_SUBMIT,
                    "solution_html": _qs(qd)["solution_html"]})


@app.get("/api/attempts/<aid>/messages")
def api_messages(aid: str):
    return jsonify({"ok": True, "messages": work_store.messages(aid)})


def _run_review(aid: str) -> None:
    """把重跑交给持久队列；HTTP 请求不在这里等模型。"""
    try:
        a = work_store.get_attempt(aid)
        if not a or _is_tryout_attempt(a):
            return
        rev = work_store.latest_revision(aid)
        if not rev:
            return
        grading_queue.enqueue(aid, rev["id"], force=True)
        grading_queue.ensure_worker()
    except Exception:
        pass


def _interaction_metrics(aid: str) -> dict:
    msgs = work_store.messages(aid)
    evs = work_store.events_of(aid)
    asks = [e for e in evs if e["type"] == "ASK_AI"]
    first_ask = asks[0]["ts"] if asks else None
    disps = work_store.dispositions(aid)
    return {
        "n_ask": len(asks),
        "n_helpful": sum(1 for v in disps.values() if v == "helpful"),
        "n_not_helpful": sum(1 for v in disps.values() if v == "not_helpful"),
        "first_ask_at": first_ask,
        "levels": [m["level"] for m in msgs if m["role"] == "assistant" and m["level"] is not None],
        "n_msgs": len(msgs),
    }


@app.post("/api/teacher/attempts/<aid>/review")
def api_teacher_review(aid: str):
    """教师重跑：只入队，立即返回 job 状态，不在请求里等模型。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("教师试做不跑 AI 复核")}), 400
    q = store.get(a["question_id"]) or {}
    binding = rubrics.find_for_question(q)
    rev_id = work_store.ensure_revision(
        aid, question=q,
        rubric=rubrics.frozen(binding["rubric"]) if binding.get("ok") else {},
        rubric_version=(binding.get("version") or "") if binding.get("ok") else "",
        rubric_hash=(binding.get("hash") or "") if binding.get("ok") else "",
        policy=(binding.get("policy") or {}) if binding.get("ok") else {})
    if not rev_id:
        return jsonify({"ok": False, "error": i18n.t("还没有提交，不能重跑")}), 400
    job = grading_queue.enqueue(aid, rev_id, force=True)
    grading_queue.ensure_worker()
    work_store.log_event(aid, "AI_RERUN", {"job_id": job.get("id") or "",
                                            "revision_id": rev_id})
    return jsonify({"ok": True, "job": job,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


@app.post("/api/teacher/assignments/<aid>/review_missing")
def api_teacher_review_missing(aid: str):
    """批量补判：把失败、缺失、待复核的提交全部入队，HTTP 立即返回。"""
    rows = work_store.assignment_submissions(aid)
    queued = 0
    skipped = 0
    for row in rows:
        if not row.get("sub_ts"):
            continue
        aid0 = row["attempt_id"]
        q = store.get(row.get("question_id") or "") or {}
        rev = work_store.latest_revision(aid0)
        job = work_store.latest_job_for_revision((rev or {}).get("id") or "")
        ai = work_store.latest_ai_run((rev or {}).get("id") or "")
        job_status = str((job or {}).get("status") or "")
        ai_status = str((ai or {}).get("status") or "")
        # 只看 AI 任务是否缺失/失败/需复核；交互未批不是重跑 AI 的理由。
        need = (not rev) or (not job and not ai) or job_status in (
            "failed", "needs_review") or (job_status == "completed" and ai_status != "completed") \
            or (not ai and job_status not in ("pending", "running"))
        if not need or job_status in ("pending", "running"):
            skipped += 1
            continue
        if any(str(r).startswith(("no_rubric", "rubric_"))
               for r in (grading_mod.compute_final(aid0, q, include_items=False)
                         .get("reasons") or [])):
            skipped += 1
            continue
        binding = rubrics.find_for_question(q)
        rev_id = work_store.ensure_revision(
            aid0, question=q,
            rubric=rubrics.frozen(binding["rubric"]) if binding.get("ok") else {},
            rubric_version=(binding.get("version") or "") if binding.get("ok") else "",
            rubric_hash=(binding.get("hash") or "") if binding.get("ok") else "",
            policy=(binding.get("policy") or {}) if binding.get("ok") else {})
        if not rev_id:
            skipped += 1
            continue
        grading_queue.enqueue(aid0, rev_id, force=True)
        queued += 1
    grading_queue.ensure_worker()
    return jsonify({"ok": True, "reviewed": queued, "queued": queued,
                    "skipped": skipped, "remaining": 0})


@app.post("/api/teacher/attempts/<aid>/answer_review")
def api_teacher_answer_review(aid: str):
    """教师复核 AI 的作答判定：给结论，必要时改判作答分。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    status = (body.get("status") or "").strip()
    if status not in ("", "ok", "partial", "wrong"):
        return jsonify({"ok": False, "error": i18n.t("结论只能是 ok / partial / wrong")}), 400
    q = store.get(a["question_id"]) or {}
    amax = _finite_number(q.get("answer_points") if q.get("answer_points") is not None else 3, 3.0)
    if amax is None or amax < 0:
        return jsonify({"ok": False, "error": "正文满分不合法"}), 400
    raw = body.get("answer_points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    if pts is not None:
        pts = max(0.0, min(amax, pts))
    expected_rev = rev["id"] if rev else ""
    try:
        work_store.set_answer_review(aid, status, (body.get("comment") or "").strip(), pts,
                                     _teacher_name(), expected_revision_id=expected_rev)
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_ANSWER", {"status": status, "answer_points": pts})
    return jsonify({"ok": True, "status": status, "answer_points": pts,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


@app.post("/api/teacher/attempts/<aid>/item_grade")
def api_teacher_item_grade(aid: str):
    """教师按固定评分项改判；绑定当前 submission revision。"""
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    if _is_tryout_attempt(a):
        return jsonify({"ok": False, "error": i18n.t("教师试做不计成绩")}), 400
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    kind = (body.get("kind") or "").strip()
    item_id = (body.get("item_id") or "").strip()
    verdict = (body.get("verdict") or "").strip().lower()
    reason = (body.get("reason") or "").strip()
    if kind not in ("answer", "manual", "anchor", "check"):
        return jsonify({"ok": False, "error": "无效的评分项类型"}), 400
    if (verdict and verdict not in grading_mod.VERDICTS) or (not verdict and not reason):
        return jsonify({"ok": False, "error": i18n.t("非法判定")}), 400
    if not rev:
        q0 = store.get(a["question_id"]) or {}
        binding0 = rubrics.find_for_question(q0)
        rev_id = work_store.ensure_revision(
            aid, question=q0,
            rubric=rubrics.frozen(binding0["rubric"]) if binding0.get("ok") else {},
            rubric_version=(binding0.get("version") or "") if binding0.get("ok") else "",
            rubric_hash=(binding0.get("hash") or "") if binding0.get("ok") else "",
            policy=(binding0.get("policy") or {}) if binding0.get("ok") else {})
        rev = work_store.get_revision(rev_id) if rev_id else None
    if not rev:
        return jsonify({"ok": False, "error": i18n.t("还没有提交")}), 400
    try:
        rubric = json.loads(rev.get("rubric_json") or "{}")
    except Exception:
        rubric = {}
    try:
        frozen_q = json.loads(rev.get("question_json") or "{}")
    except ValueError:
        frozen_q = {}
    score_q = frozen_q or store.get(a["question_id"]) or {}
    manual_ids = {str(x.get("key")) for x in rubric.get("manual_anchors") or []}
    manual_ids.update(str(x.get("key")) for x in score_q.get("anchors") or []
                      if (x.get("validator") or {}).get("name") == "manual")
    valid_ids = {
        "answer": {str(x.get("id")) for x in rubric.get("answer_items") or []},
        "manual": manual_ids,
        "anchor": {str(x.get("key")) for x in score_q.get("anchors") or []} - manual_ids,
        "check": {str(x.get("id")) for x in score_q.get("checks") or []},
    }
    valid = item_id in valid_ids[kind]
    if not valid:
        return jsonify({"ok": False, "error": i18n.t("评分表里没有这一项")}), 400
    if len(reason) > 300:
        return jsonify({"ok": False, "error": "意见请控制在 300 字以内"}), 400
    if kind in ("manual", "anchor") and verdict in ("correct", "partial"):
        values = json.loads(rev.get("anchors_json") or "{}")
        if grading_mod._blank(values.get(item_id)):
            return jsonify({"ok": False, "error": "该锚点没有填值，不能改为达成或部分达成"}), 400
    try:
        work_store.set_item_grade(rev["id"], kind if verdict else "note:" + kind, item_id, verdict, reason, _teacher_name(),
                                  expected_revision_id=rev["id"])
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_ITEM" if verdict else "REVIEW_ITEM_NOTE", {"kind": kind, "item_id": item_id,
                                              "verdict": verdict, "reason": reason[:120],
                                              "revision_id": rev["id"]})
    return jsonify({"ok": True, "kind": kind, "item_id": item_id, "verdict": verdict, "revision_id": rev["id"],
                    "grading": grading_mod.compute_final(aid, store.get(a["question_id"]) or {})})


@app.post("/api/teacher/attempts/<aid>/interaction")
def api_teacher_interaction(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    raw = body.get("points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    tags = body.get("tags") or []
    if not isinstance(tags, list):
        tags = []
    q = store.get(a["question_id"]) or {}
    imax = _finite_number(q.get("interaction_points") if q.get("interaction_points") is not None else 3, 3.0)
    if imax is None or imax < 0:
        return jsonify({"ok": False, "error": "交互满分不合法"}), 400
    if pts is not None:
        pts = max(0.0, min(imax, pts))
    expected_rev = rev["id"] if rev else ""
    try:
        work_store.set_interaction_grade(aid, pts, (body.get("comment") or "").strip(),
                                         [str(t)[:30] for t in tags],
                                         _teacher_name(), expected_revision_id=expected_rev)
    except work_store.RevisionConflict:
        return jsonify({"ok": False, "error": "提交已更新，请刷新后重试",
                        "code": "revision_mismatch"}), 409
    work_store.log_event(aid, "GRADE_INTERACTION", {"points": pts, "tags": tags})
    return jsonify({"ok": True, "points": pts,
                    "grading": grading_mod.compute_final(aid, q, include_items=False)})


@app.post("/api/attempts/<aid>/dispositions")
def api_disposition(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    action = (body.get("action") or "").strip()
    if action not in ("helpful", "not_helpful"):
        return jsonify({"ok": False, "error": i18n.t("action 只能是 helpful / not_helpful")}), 400
    try:
        mid = int(body.get("message_id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": i18n.t("缺少 message_id")}), 400
    m = work_store.message_belongs(aid, mid)
    if not m or m["role"] != "assistant":
        return jsonify({"ok": False, "error": i18n.t("这条消息不属于本题")}), 400
    work_store.set_disposition(aid, mid, action)
    work_store.log_event(aid, "ACCEPT_AI" if action == "helpful" else "REJECT_AI",
                         {"message_id": mid, "action": action})
    return jsonify({"ok": True, "message_id": mid, "action": action})


EVENT_WHITELIST = {"ACTIVITY", "IDLE_LOCK", "RESUME"}


@app.post("/api/attempts/<aid>/event")
def api_attempt_event(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    etype = (body.get("type") or "").strip()
    if etype not in EVENT_WHITELIST:
        return jsonify({"ok": False, "error": i18n.t("不允许的事件类型")}), 400
    payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
    work_store.log_event(aid, etype, payload)
    return jsonify({"ok": True})


# ------------------------------------------------------------ 教师端：提交与批改
def _fmt_ts(ts) -> str:
    if not ts:
        return ""
    from datetime import datetime, timedelta, timezone
    return datetime.fromtimestamp(float(ts), timezone(timedelta(hours=8))).strftime("%m-%d %H:%M")


def _grade_status_label(fin: dict) -> str:
    reasons = [str(x) for x in (fin or {}).get("reasons") or []]
    if any(r.startswith(("no_rubric", "rubric_")) for r in reasons):
        return i18n.t("评分标准待生成")
    if (fin or {}).get("complete"):
        return i18n.t("已完成")
    st = (fin or {}).get("status") or ""
    job = (fin or {}).get("job_status") or ""
    if job == "running":
        return i18n.t("批改中")
    if st == "failed" or job == "failed":
        return i18n.t("批改失败")
    if st == "needs_review" or job == "needs_review":
        return i18n.t("需复核")
    if st == "completed":
        return i18n.t("已完成")
    return i18n.t("待批改")


def _pending_labels(fin: dict) -> list[str]:
    labels = []
    for r in (fin or {}).get("reasons") or []:
        r = str(r)
        if r.startswith(("no_rubric", "rubric_")):
            labels.append(i18n.t("评分标准待生成（由 Codex 维护）"))
        elif r == "interaction_pending":
            labels.append(i18n.t("交互分待批"))
        elif r.startswith("body_pending"):
            labels.append(i18n.t("正文评分待完成"))
        elif r.startswith("anchor_pending"):
            labels.append(i18n.t("锚点判定待完成"))
        elif r == "ai_not_accepted":
            labels.append(i18n.t("AI 批改待完成"))
    return list(dict.fromkeys(labels))

@app.get("/grading/<aid>")
def grading_assignment(aid: str):
    p = store.get_assignment(aid)
    if not p:
        abort(404)
    rows = work_store.assignment_submissions(aid)
    for r in rows:
        v = r.get("verdict") or {}
        r["n_ok"] = sum(1 for x in v.values() if x.get("ok") is True)
        r["n_bad"] = sum(1 for x in v.values() if x.get("ok") is False)
        r["n_manual"] = sum(1 for x in v.values() if x.get("ok") is None)
        r["missing_n"] = len(r.get("missing") or [])
        r["ai_max"] = ((r.get("q_anchor_points") if r.get("q_anchor_points") is not None else 4)
                       + (r.get("q_answer_points") if r.get("q_answer_points") is not None else 3))
        r["imax"] = r.get("q_interaction_points") if r.get("q_interaction_points") is not None else 3
        r["started_fmt"] = _fmt_ts(r.get("started_at"))
        r["submitted_fmt"] = _fmt_ts(r.get("sub_ts"))
        r["final"] = grading_mod.compute_final(r["attempt_id"], include_items=False)
        r["status_label"] = _grade_status_label(r["final"])
    submitted = [r for r in rows if r.get("sub_ts")]
    counts = {
        "all": len(rows),
        "submitted": len(submitted),
        "todo_ai": sum(1 for r in submitted
                       if (r.get("final") or {}).get("status") in ("pending", "failed")),
        "todo_review": sum(1 for r in submitted if not (r.get("final") or {}).get("review_status")),
        "todo_interaction": sum(1 for r in submitted
                                if not ((r.get("final") or {}).get("interaction") or {}).get("complete")),
    }
    f = request.args.get("f") or "all"
    if f == "todo_ai":
        rows = [r for r in submitted
                if (r.get("final") or {}).get("status") in ("pending", "failed")]
    elif f == "todo_review":
        rows = [r for r in submitted if not (r.get("final") or {}).get("review_status")]
    elif f == "todo_interaction":
        rows = [r for r in submitted
                if not ((r.get("final") or {}).get("interaction") or {}).get("complete")]
    elif f == "submitted":
        rows = submitted

    qcode = request.args.get("q") or ""
    if qcode:
        rows = [r for r in rows if r.get("code") == qcode]

    # 按题批改：找到该题第一个待批的提交
    queue_next = None
    if qcode:
        pend = [r for r in submitted if r.get("code") == qcode
                and not ((r.get("final") or {}).get("interaction") or {}).get("complete")]
        if pend:
            queue_next = pend[0]["attempt_id"]

    codes = [q.get("code") for q in store.assignment_questions(aid) if q.get("code")]
    return render_template("submissions.html", p=p, rows=rows, counts=counts, f=f,
                           qcode=qcode, queue_next=queue_next, codes=codes,
                           n_submitted=len(submitted), n_total=counts["all"])


# ---------------------------------------------------------------- 提问前后
_MATH_TOK = re.compile(r"⟦(.*?)⟧", re.S)


def _split_prose(s: str) -> list[str]:
    """按换行和句读切块，块内原样保留（不丢字）。"""
    return [p for p in re.findall(r"[^\n。；;！？!?]+[。；;！？!?]?|\n", s) if p]


def _diff_blocks(text: str) -> list[str]:
    """切成比对块：公式 ⟦…⟧ 整块不可拆，其余按句。公式转成 $…$ 交给页面渲染。"""
    text = text or ""
    out: list[str] = []
    pos = 0
    for m in _MATH_TOK.finditer(text):
        if m.start() > pos:
            out.extend(_split_prose(text[pos:m.start()]))
        tex = m.group(1).strip()
        if tex:
            out.append("$" + tex + "$")
        pos = m.end()
    if pos < len(text):
        out.extend(_split_prose(text[pos:]))
    return [x for x in out if x]


def _diff_text(before: str, after: str) -> tuple[list[dict], int]:
    """提问前的稿子 → 最后提交的稿子。返回 (分段, 改动块数)。"""
    a, b = _diff_blocks(before), _diff_blocks(after)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    segs: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            segs.append({"op": "same", "text": "".join(a[i1:i2])})
            continue
        if i1 < i2:
            segs.append({"op": "del", "text": "".join(a[i1:i2])})
        if j1 < j2:
            segs.append({"op": "add", "text": "".join(b[j1:j2])})
    merged: list[dict] = []
    for s in segs:
        if merged and merged[-1]["op"] == s["op"]:
            merged[-1]["text"] += s["text"]
        else:
            merged.append(dict(s))
    return merged, sum(1 for m in merged if m["op"] != "same")


@app.get("/submissions/<aid>")
def submission_detail(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        abort(404)
    q = store.get(a["question_id"]) or {}
    sub = work_store.get_submission(aid)
    pre = work_store.first_snapshot(aid, "before_ai")
    pre_text = (pre or {}).get("text") or ""
    final_text = (sub or {}).get("text") or ""
    diff, diff_changed = _diff_text(pre_text, final_text) if (pre and sub) else ([], 0)
    pre_line = (i18n.t("提问前 %s 字 · 提交时 %s 字")
                % (len(pre_text), len(final_text))) if (pre and sub) else ""
    blocks = (sub or {}).get("blocks") or {}
    msgs = work_store.messages(aid)
    for m in msgs:
        m["t_fmt"] = _fmt_ts(m["ts"])
    evs = work_store.events_of(aid)
    tutor_rounds = tutor_evidence.rounds(msgs, evs, work_store.snapshots_of(aid), work_store.dispositions(aid))
    for e in evs:
        e["t_fmt"] = _fmt_ts(e["ts"])
        if e["type"] == "START_TASK":
            e["payload"] = ""      # {"paper":..., "question":...} 对批改没有意义
    metrics = _interaction_metrics(aid)
    metrics["first_ask_fmt"] = _fmt_ts(metrics.get("first_ask_at"))

    # ---- 批改队列：同一道题、已提交，按提交时间排 ----
    qcode = q.get("code") or ""
    same = [r for r in work_store.question_submissions(a["question_id"])
            if r.get("sub_ts")]
    same.sort(key=lambda r: r.get("sub_ts") or 0)
    ids = [r["attempt_id"] for r in same]
    idx = ids.index(aid) if aid in ids else -1
    queue = {
        "code": qcode,
        "pos": (idx + 1) if idx >= 0 else 0,
        "total": len(ids),
        "prev": ids[idx - 1] if idx > 0 else None,
        "next": ids[idx + 1] if 0 <= idx < len(ids) - 1 else None,
        "next_pending": next((r["attempt_id"] for r in same[idx + 1:]
                              if not ((grading_mod.compute_final(r["attempt_id"], q,
                                                             include_items=False)
                                       .get("interaction") or {}).get("complete"))), None),
    }
    fin = grading_mod.compute_final(aid, q)
    anchor_view = {str(x.get("id")): x for x in (fin.get("anchor") or {}).get("items") or []}
    item_notes = {kind: work_store.item_grade_map(fin["revision_id"], ("note:" + kind,))
                  for kind in ("answer", "manual", "anchor", "check")}
    check_view = {str(x["id"]): x for x in fin["anchor"]["items"] if x["kind"] == "check"}
    review = work_store.get_ai_review(aid)
    answer_view, anns = answer_annotations.build_answer_view(blocks, final_text, fin.get("annotations") or [])
    # ---- 三步校验：展示提交时冻结值；运行历史另列 ----
    rev = work_store.latest_revision(aid)
    try:
        check_sum = json.loads(rev.get("checks_json") or "{}") if rev else work_store.check_summary(aid)
    except Exception:
        check_sum = work_store.check_summary(aid)
    try:
        review_question = (json.loads(rev.get("question_json") or "{}") if rev else {}) or q
    except ValueError:
        review_question = q
    check_conf = {c.get("id"): c for c in review_question.get("checks") or []}
    c_runs = work_store.check_runs(aid)
    for r_ in c_runs:
        r_["t_fmt"] = _fmt_ts(r_["ts"])
        r_["title"] = (check_conf.get(r_["check_id"]) or {}).get("title", r_["check_id"])
    # 提交状态看提交记录/版本，不看 locked：测试期允许提交后继续修改。
    submitted = bool(sub or work_store.latest_revision(aid) or a.get("submitted_at")
                     or a.get("status") == "submitted")
    return render_template(
        "submission_detail.html", a=a, q=_qs(review_question),
        submitted=submitted,
        check_conf=check_conf, check_runs=c_runs,
        check_sum=check_sum,
        pre=pre, diff=diff, diff_changed=diff_changed, pre_line=pre_line,
        stu=work_store.get_student(a["student_id"]) or {},
        sub=sub, grade=work_store.get_grade(aid), final=fin,
        anchor_view=anchor_view, check_view=check_view, item_notes=item_notes,
        status_label=_grade_status_label(fin), pending_labels=_pending_labels(fin),
        review=review, metrics=metrics, annotations=anns, answer_view=answer_view, queue=queue,
        tags=["问得具体", "泛泛而问", "持续追问", "被 AI 带着走", "有验证意识", "直接要答案"],
        tutor_rounds=tutor_rounds, evs=evs, fmt_ts=_fmt_ts,
        started_fmt=_fmt_ts(a.get("started_at")),
        submitted_fmt=_fmt_ts(a.get("submitted_at")))


@app.get("/grading/<aid>/export.csv")
def export_scores(aid: str):
    import csv as _csv
    import io as _io
    p = store.get_assignment(aid)
    if not p:
        abort(404)
    rows = work_store.assignment_submissions(aid)
    buf = _io.StringIO()
    w = _csv.writer(buf)
    w.writerow(["学号", "题号", "题目", "批改状态", "是否完整", "锚点已知", "锚点满分",
                "正文已知", "正文满分", "交互分", "交互满分", "已知分", "合计", "满分",
                "缺项数", "提交时间", "复核结论", "待处理", "交互评语", "交互标签"])
    for r in rows:
        if not r.get("sub_ts"):
            continue
        fin = grading_mod.compute_final(r["attempt_id"], include_items=False)
        anchor = (fin.get("anchor") or {}).get("known")
        body = (fin.get("body") or {}).get("known")
        inter = (fin.get("interaction") or {}).get("points")
        g = work_store.get_grade(r["attempt_id"]) or {}
        rev_review = work_store.get_teacher_review(fin.get("revision_id") or "") or {}
        w.writerow([r.get("external_id"), r.get("code"), r.get("title"),
                    fin.get("status") or "pending", "是" if fin.get("complete") else "否",
                    "" if anchor is None else round(anchor, 1),
                    "" if (fin.get("anchor") or {}).get("max") is None else round((fin.get("anchor") or {}).get("max"), 1),
                    "" if body is None else round(body, 1),
                    "" if (fin.get("body") or {}).get("max") is None else round((fin.get("body") or {}).get("max"), 1),
                    "" if inter is None else round(inter, 1),
                    "" if (fin.get("interaction") or {}).get("max") is None else round((fin.get("interaction") or {}).get("max"), 1),
                    "" if fin.get("known") is None else round(fin.get("known"), 1),
                    "" if fin.get("total") is None else round(fin.get("total"), 1),
                    fin.get("possible") if fin.get("possible") is not None else 10,
                    len(r.get("missing") or []),
                    _fmt_ts(r.get("sub_ts")),
                    fin.get("review_status") or rev_review.get("status") or "",
                    "；".join(fin.get("reasons") or []),
                    g.get("interaction_comment", ""),
                    "、".join(g.get("interaction_tags") or [])])
    body = "\ufeff" + buf.getvalue()
    return Response(body, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=scores_%s.csv" % aid})


@app.post("/api/teacher/attempts/<aid>/grade")
def api_grade(aid: str):
    a = work_store.get_attempt(aid)
    if not a:
        return jsonify({"ok": False}), 404
    body = request.get_json(force=True, silent=True) or {}
    rev, err = _revision_guard(aid, body)
    if err:
        return err
    raw = body.get("points")
    pts = _finite_number(raw, None)
    if raw not in (None, "") and pts is None:
        return jsonify({"ok": False, "error": "分数必须是有限数字"}), 400
    work_store.set_grade(aid, pts, (body.get("comment") or "").strip(),
                         _teacher_name())
    work_store.log_event(aid, "GRADE", {"points": pts})
    return jsonify({"ok": True, "points": pts})




@app.get("/generate")
def generate_page():
    parent_id = (request.args.get("parent") or "").strip()
    followup_parent = store.get(parent_id) if parent_id else None
    if parent_id and not followup_parent:
        abort(404)
    tree = [{"code": c["code"], "cn": c.get("cn") or c["code"],
             "summary": c.get("summary") or "",
             "nodes": [{"id": n["id"], "title": n["title"]} for n in c.get("nodes") or []]}
            for c in chapters.CHAPTERS]
    themes = []
    links = []
    try:
        for t in pipeline.themes():
            nodes = []
            for lec, nid in t.get("path") or []:
                n = chapters.node(lec, nid)
                if n:
                    nodes.append({"lecture": lec, "id": nid, "title": n["title"],
                                  "lec_cn": (chapters.get(lec) or {}).get("cn", lec)})
            themes.append({"id": t["id"], "title": t["title"], "goal": t.get("goal") or "",
                           "hooks": t.get("hooks") or [], "nodes": nodes,
                           "recommendations": t.get("recommendations") or []})
        links = [[pipeline.qkey(a), pipeline.qkey(b)] for a, b in pipeline.selection_links()]
    except ValueError:
        themes = []
    tai = work_store.get_teacher_ai()
    tp = ai_presets.find_by_base(tai.get("base_url") or "") if tai else None
    return render_template("generate.html", chapters=chapters.CHAPTERS, tree=tree,
                           themes=themes, links=links, rules=pipeline.RULES,
                           followup_parent=_qs(followup_parent) if followup_parent else None,
                           student_actions=pipeline.STUDENT_ACTIONS,
                           rules_en=pipeline.RULES_EN, has_key=bool(ai_helper._key()),
                           preselect=(request.args.get("chapter") or "").strip().upper(),
                           teacher_ai=tai, teacher_preset=tp,
                           platform_model=ai_helper.MODEL,
                           gen_lang=("en" if i18n.EN else "zh"))


@app.get("/api/gen/drafts")
def api_gen_drafts():
    """列出可续出的草稿（未结束、未入库），最近保存的在前。"""
    out = []
    for did, d in pipeline.list_open_drafts(10):
        q = d.get("question") or {}
        out.append({
            "id": did,
            "title": q.get("title") or "",
            "intent": (d.get("intent") or "").strip()[:160],
            "mode": d.get("mode") or "single",
            "chapter": d.get("chapter") or "",
            "stage": _draft_stage(d),
            "ts": d.get("ts") or 0,
        })
    return jsonify({"ok": True, "drafts": out})


def _draft_stage(d: dict) -> str:
    """A=题面阶段；B=锚点阶段；C=校验阶段。靠草稿里已有的键推断。"""
    q = d.get("question") or {}
    if not q.get("anchors"):
        return "A"
    if "checks" not in q:
        return "B"
    return "C"


@app.post("/api/gen/render")
def api_gen_render():
    """把出题编辑器里的 Markdown/LaTeX 片段渲染成 HTML（只给教师端预览用）。"""
    body = request.get_json(silent=True) or {}
    texts = body.get("texts") or []
    if not isinstance(texts, list) or len(texts) > 20:
        return jsonify({"error": i18n.t("一次最多预览 20 段")}), 400
    if any(len(str(t or "")) > 20000 for t in texts):
        return jsonify({"error": i18n.t("单段太长")}), 400
    return jsonify({"ok": True, "htmls": [md.render(str(t or "")) for t in texts]})


@app.get("/api/gen/draft/<did>/resume")
def api_gen_resume(did: str):
    """恢复一份未结束的草稿：返回前端渲染三步所需的全部数据与原表单输入。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    if d.get("closed") or (d.get("imported") or {}).get("qid"):
        return jsonify({"ok": False, "closed": True,
                        "error": i18n.t("这份草稿已经结束或已入库，不能再续出")}), 410
    q = d.get("question") or {}
    if pipeline.normalize_question_shapes(q):
        d["question"] = q
        pipeline.save_draft(did, d)
    try:
        issues = _draft_issues(d, q)
    except Exception as exc:
        issues = ["草稿检查跑不通：" + str(exc)[:120]]
    out = {
        "ok": True,
        "id": did,
        "stage": _draft_stage(d),
        "question": q,
        "anchors": q.get("anchors") or [],
        "checks": q.get("checks") or [],
        "issues": issues,
        "statement_html": md.render(q.get("statement") or ""),
        "solution_html": md.render(q.get("solution") or ""),
        "ts": d.get("ts") or 0,
        "brief": {
            "mode": d.get("mode") or "single",
            "chapter": d.get("chapter") or "",
            "nodes": d.get("nodes") or [],
            "theme": d.get("theme") or "",
            "intent": d.get("intent") or "",
            "rules": d.get("rules") or [],
            "ref": d.get("ref") or "",
            "judgment": d.get("judgment") or "",
            "cognitive": d.get("cognitive") or "",
            "action": d.get("action") or "",
            "lang": d.get("lang") or "zh",
        },
    }
    out.update(_draft_extra(d))
    return jsonify(out)


@app.get("/questions/new")
def new_question():
    code = request.args.get("chapter") or (chapters.CHAPTERS[0]["code"] if chapters.CHAPTERS else "")
    return render_template("new_question.html", chapters=chapters.CHAPTERS, c=chapters.get(code))


# ------------------------------------------------------------------ API
def _fail(e: Exception):
    return jsonify({"error": type(e).__name__ + ": " + str(e)}), 500


def _pick(body: dict) -> tuple[str, list, str, list]:
    chapter = (body.get("chapter") or "").strip()
    nodes = [str(n).strip() for n in (body.get("nodes") or []) if str(n).strip()]
    intent = (body.get("intent") or "").strip()
    rules = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    return chapter, nodes, intent, rules


def stream_generation(stage):
    """Let the browser opt in to stage events while keeping the JSON API intact."""
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if request.headers.get("Accept") != "application/x-ndjson":
                return view(*args, **kwargs)
            request.get_json(silent=True)
            events = queue.Queue()
            context = contextvars.copy_context()

            @copy_current_request_context
            def run():
                token = pipeline.PROGRESS.set(lambda name, percent: events.put(
                    {"event": "progress", "stage": name, "percent": percent}))
                try:
                    pipeline.report_progress(stage, 12)
                    response = app.make_response(view(*args, **kwargs))
                    events.put({"event": "result", "status": response.status_code,
                                "data": response.get_json(silent=True) or {}})
                except Exception:
                    app.logger.exception("Generation stream failed")
                    events.put({"event": "result", "status": 500,
                                "data": {"error": "出题失败，请重试"}})
                finally:
                    pipeline.PROGRESS.reset(token)

            def stream():
                yield json.dumps({"event": "progress", "stage": "prepare", "percent": 3}) + "\n"
                threading.Thread(target=context.run, args=(run,), daemon=True).start()
                while True:
                    try:
                        event = events.get(timeout=8)
                    except queue.Empty:
                        event = {"event": "heartbeat"}
                    yield json.dumps(event, ensure_ascii=False) + "\n"
                    if event["event"] == "result":
                        return

            return Response(stream(), mimetype="application/x-ndjson",
                            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        return wrapped
    return decorate


@app.post("/api/gen/draft")
@stream_generation("draft")
def api_gen_draft():
    body = request.get_json(silent=True) or {}
    mode = (body.get("mode") or "single").strip()
    lang = (body.get("lang") or "").strip().lower()
    if lang not in ("en", "zh"):
        lang = "en" if i18n.EN else "zh"
    pipeline.set_lang(lang)
    intent = (body.get("intent") or "").strip()
    rules = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    ref = (body.get("ref") or "").strip()
    action = body.get("action") or ""
    if not isinstance(action, str) or (action and action not in pipeline.STUDENT_ACTIONS):
        return jsonify({"error": i18n.t("请选择有效的学生主要任务")}), 400
    if not intent and not action:
        return jsonify({"error": i18n.t("先写一句：想让学生判断什么")}), 400

    if mode == "composite":
        theme_id = (body.get("theme") or "").strip()
        if not theme_id:
            return jsonify({"error": i18n.t("先选一条复习主线")}), 400
        try:
            pairs = pipeline.parse_nodes(body.get("nodes") or [])
            t = pipeline.theme(theme_id)
            q = pipeline.stage_draft_composite(theme_id, pairs, intent, rules, ref,
                                               judgment=(body.get("judgment") or "").strip(),
                                               cognitive=(body.get("cognitive") or "").strip(), action=action)
            q, review, issues = pipeline.self_review_composite(q, theme_id, pairs, rules, action=action)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
        except Exception as e:
            return _fail(e)
        probs = pipeline.review_problems(review)
        if probs:
            return jsonify({"error": i18n.t("综合题复核连着改了 3 轮还没过，这一版已经丢掉（没进草稿、没入库）。"
                                     "换个说法或换一条主线再试。问题示例：") + probs[0]}), 400
        pipeline.report_progress("save", 92)
        did = pipeline.new_draft({
            "prompt_version": pipeline.PROMPT_VERSION,
            "mode": "composite", "theme": theme_id, "theme_title": t.get("title"),
            "chapter": "MIX", "nodes": [pipeline.qkey(p) for p in pairs],
            "intent": intent, "rules": rules, "ref": ref,
            "judgment": (body.get("judgment") or "").strip(),
            "cognitive": (body.get("cognitive") or "").strip(),
            "action": action,
            "model": pipeline.current_model(), "lang": lang,
            "question": q, "auto_review": review})
        draft = pipeline.load_draft(did) or {"question": q, "mode": "composite"}
        return jsonify({"ok": True, "id": did, "mode": "composite", "question": q,
                        "auto_review": review,
                        "issues": _issues_full(draft, q, issues),
                        "unmet": pipeline.check_rules(q, rules),
                        "theme": {"id": theme_id,
                                                   "title": t.get("title"), "goal": t.get("goal")},
                        "statement_html": md.render(q.get("statement") or ""),
                        "solution_html": md.render(q.get("solution") or "")})

    chapter, nodes, intent, rules = _pick(body)
    if not nodes:
        return jsonify({"error": i18n.t("至少勾一个知识点")}), 400
    try:
        titles = pipeline.node_titles(chapter, nodes)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    try:
        q = pipeline.stage_draft(chapter, nodes, intent, titles, rules, ref,
                                 judgment=(body.get("judgment") or "").strip(),
                                 cognitive=(body.get("cognitive") or "").strip(), action=action)
        q, review, issues = pipeline.self_review(q, rules, action=action)
    except Exception as e:
        return _fail(e)
    probs = pipeline.review_problems(review)
    if probs:
        return jsonify({"error": i18n.t("复核连着自动改了 3 轮还有数学问题，这一版已经丢掉（没进草稿、没入库）。"
                                 "换个说法再生成一次。问题示例：") + probs[0]}), 400
    pipeline.report_progress("save", 92)
    did = pipeline.new_draft({
        "prompt_version": pipeline.PROMPT_VERSION,
        "mode": "single",
        "chapter": chapter, "nodes": nodes, "intent": intent, "rules": rules, "ref": ref,
        "judgment": (body.get("judgment") or "").strip(),
        "cognitive": (body.get("cognitive") or "").strip(),
        "action": action,
        "model": pipeline.current_model(), "lang": lang,
        "question": q, "auto_review": review})
    draft = pipeline.load_draft(did) or {"question": q, "mode": "single"}
    return jsonify({"ok": True, "id": did, "mode": "single", "question": q,
                    "auto_review": review,
                    "issues": _issues_full(draft, q, issues),
                    "unmet": pipeline.check_rules(q, rules),
                    "statement_html": md.render(q.get("statement") or ""),
                    "solution_html": md.render(q.get("solution") or "")})


def _draft_extra(d: dict) -> dict:
    """重来/改稿的响应也要带 mode + theme，否则前端会丢掉综合题的桥接卡片。"""
    out = {"mode": d.get("mode") or "single", "auto_review": d.get("auto_review")}
    if out["mode"] == "composite":
        try:
            t = pipeline.theme(d.get("theme") or "")
            out["theme"] = {"id": t.get("id"), "title": t.get("title"), "goal": t.get("goal")}
        except ValueError:
            out["theme"] = {"id": d.get("theme"), "title": d.get("theme_title") or "", "goal": ""}
    return out


def _brief_from(body: dict) -> dict:
    """表单里的「这一轮要求」：给了就以新的为准，没给的沿用草稿。"""
    brief = {}
    for k in ("mode", "chapter", "theme", "intent", "ref", "judgment", "cognitive", "action"):
        if k in body and body.get(k) is not None:
            brief[k] = str(body.get(k)).strip()
    if body.get("lang") in ("en", "zh"):
        brief["lang"] = body["lang"]
    if "nodes" in body:
        brief["nodes"] = [str(n).strip() for n in (body.get("nodes") or []) if str(n).strip()]
    if "rules" in body:
        brief["rules"] = [r for r in (body.get("rules") or []) if r in pipeline.RULES]
    return brief


def _apply_brief(d: dict, brief: dict) -> None:
    """把新要求落到草稿上，旧的一份进 briefs 历史（这一轮改过什么，事后能查）。"""
    keep = ("mode", "chapter", "nodes", "theme", "intent", "rules", "ref", "action", "judgment", "cognitive", "lang")
    snap = {k: d.get(k) for k in keep}
    if any(brief.get(k) is not None and brief.get(k) != snap.get(k) for k in keep):
        d.setdefault("briefs", []).append(dict(ts=time.time(), **snap))
        d["briefs"] = d["briefs"][-10:]
    for k, v in brief.items():
        if v is not None:
            d[k] = v
    if d.get("mode") == "composite":
        d["chapter"] = "MIX"
        d["theme_title"] = pipeline.theme(d["theme"])["title"]
    else:
        d.pop("theme", None)
        d.pop("theme_title", None)


def _rebuild_steps(d: dict, q: dict) -> tuple[dict, list[str]]:
    """Regenerate anchors + checks for a freshly changed question, with shape normalization."""
    composite = d.get("mode") == "composite"
    q.pop("anchors", None)
    q.pop("checks", None)
    pipeline.report_progress("anchors", 73)
    anchors = pipeline.normalize_anchors(pipeline.stage_anchors(q))
    q["anchors"] = anchors
    pipeline.report_progress("checks", 85)
    checks = pipeline.normalize_checks(
        pipeline.stage_checks(q, anchors, composite=composite))
    q["checks"] = checks
    issues = pipeline.check_anchors(anchors) + pipeline.check_checks(checks, anchors)
    return q, issues


def _redraft_response(did: str, brief: dict):
    """同一轮里重出题面：带上一版 + 这次改了什么 + 这一轮的修改意见。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    old = d.get("question") or {}
    note = pipeline._brief_note(d, brief)
    mode = (brief.get("mode") or d.get("mode") or "single")
    action = brief.get("action", d.get("action")) or ""
    if action and action not in pipeline.STUDENT_ACTIONS:
        return jsonify({"error": i18n.t("请选择有效的学生主要任务")}), 400
    if "lang" in brief:
        pipeline.set_lang(brief["lang"])
    rules = [r for r in (brief.get("rules") if brief.get("rules") is not None
                         else d.get("rules") or []) if r in pipeline.RULES]
    try:
        q = pipeline.redraft(d, brief)
        if mode == "composite":
            pairs = pipeline.parse_nodes(brief.get("nodes") or d.get("nodes") or [])
            q, review, issues = pipeline.self_review_composite(
                q, brief.get("theme") or d.get("theme"), pairs, rules, action=action)
        else:
            q, review, issues = pipeline.self_review(q, rules, action=action)
    except pipeline.Impossible as exc:
        return jsonify({"ok": False, "impossible": True,
                        "error": i18n.t("这条要求做不到：") + str(exc)}), 422
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        return _fail(exc)
    probs = pipeline.review_problems(review)
    if probs:
        return jsonify({"error": i18n.t("复核连着改了 3 轮还有数学问题，这一版丢掉了（草稿还是上一版）。"
                                 "问题示例：") + probs[0]}), 400
    d.setdefault("versions", []).append({
        "ts": time.time(), "title": old.get("title"),
        "statement": (old.get("statement") or "")[:300], "changed": note})
    d["versions"] = d["versions"][-8:]
    _apply_brief(d, brief)
    d["prompt_version"] = pipeline.PROMPT_VERSION
    if note:
        d["revisions"] = (d.get("revisions") or []) + ["（改了要求）" + note.replace("\n", " ")[:160]]
    q.pop("anchors", None)
    q.pop("checks", None)
    steps_state = "cleared"
    step_issues = []
    try:
        q, step_issues = _rebuild_steps(d, q)
        steps_state = "regenerated"
    except Exception as exc:
        q.pop("anchors", None)
        q.pop("checks", None)
        step_issues = ["自动重生成锚点/校验失败：" + str(exc)[:120]]
    issues = list(issues or []) + list(step_issues or [])
    d["question"] = q
    d["auto_review"] = review
    pipeline.report_progress("save", 94)
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did, "question": q,
                    "issues": _issues_full(d, q, issues),
                    "anchors": q.get("anchors") or [],
                    "checks": q.get("checks") or [],
                    "steps": steps_state,
                    "unmet": pipeline.check_rules(q, rules),
                    **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or ""),
                    "solution_html": md.render(q.get("solution") or "")})


@app.post("/api/gen/draft/<did>/regenerate")
@stream_generation("draft")
def api_gen_regenerate(did: str):
    """老师在表单里改了知识点 / 要求，点「按现在的选择重出」：同一轮，按新要求覆盖。"""
    body = request.get_json(silent=True) or {}
    return _redraft_response(did, _brief_from(body))


@app.post("/api/gen/draft/<did>/restate")
@stream_generation("draft")
def api_gen_restate(did: str):
    """要求不变，换一版（不吃表单：防止把表单里没提交的旧值混进来）。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    d["revisions"] = (d.get("revisions") or []) + ["要求没变，换一版（别和上一版一样）"]
    pipeline.save_draft(did, d)
    return _redraft_response(did, {})


@app.post("/api/gen/draft/<did>/close")
def api_gen_close(did: str):
    """结束这一轮：草稿留档，但不再当作当前会话。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    d["closed"] = True
    d["closed_at"] = time.time()
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did})


@app.post("/api/gen/draft/<did>/revise")
def api_gen_revise(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    rules = d.get("rules") or []
    action = d.get("action") or ""
    try:
        if d.get("mode") == "composite":
            pairs = pipeline.parse_nodes(d["nodes"])
            q = pipeline.revise_composite(q, d["theme"], pairs,
                                          [f"老师的修改意见：{instruction}"], action=action, rules=rules)
            issues = (pipeline.check_draft(q, lo=120, hi=800)
                      + _saved_draft_rules(d, q)
                      + pipeline.check_composite(q, d["theme"], pairs,
                                                 require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION))
            if issues:
                return jsonify({"error": i18n.t("按这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                                "issues": issues}), 400
        else:
            q, issues = pipeline.revise_by_instruction(q, instruction, rules, action=action)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        return _fail(e)
    d["question"] = q
    d.pop("auto_review", None)
    d["revisions"] = (d.get("revisions") or []) + [instruction[:200]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": did, "question": q,
                    "issues": _issues_full(d, q, issues), **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or ""),
                    "solution_html": md.render(q.get("solution") or "")})


def _saved_draft_rules(d: dict, q: dict) -> list[str]:
    return pipeline.check_rules(q, d.get("rules") or [],
                                legacy_counterexample=d.get("prompt_version") != pipeline.PROMPT_VERSION)


def _draft_issues(d: dict, q: dict) -> list[str]:
    """A/B/C/D 里能不用模型就算的检查；手改后和入库前都跑这一份。"""
    pipeline.normalize_question_shapes(q)
    anchors = q.get("anchors") or []
    issues = []
    try:
        issues += pipeline.check_draft(
            q, pipeline.anchor_ctx(anchors),
            lo=120 if d.get("mode") == "composite" else 80,
            hi=800 if d.get("mode") == "composite" else 600)
    except Exception as exc:
        issues.append("题面/解答检查跑不通：" + str(exc)[:120])
    issues += _saved_draft_rules(d, q)
    issues += pipeline.check_anchors(anchors)
    issues += pipeline.check_checks(q.get("checks") or [], anchors)
    if d.get("mode") == "composite":
        try:
            issues += pipeline.check_composite(q, d.get("theme") or "",
                                               pipeline.parse_nodes(d.get("nodes") or []),
                                               require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION)
        except Exception as exc:
            issues.append("综合题检查跑不通：" + str(exc)[:120])
    return issues


def _issues_full(d: dict, q: dict, extra: list[str] | None = None) -> list[str]:
    """整题检查：每一步生成/编辑后都按当前完整草稿重算，避免残留旧警告。"""
    out = list(extra or [])
    try:
        out += _draft_issues(d, q)
    except Exception as exc:
        out.append("整题检查跑不通：" + str(exc)[:120])
    return list(dict.fromkeys(out))


def _manual_changes(old_q: dict, new_q: dict, old_anchors: list, old_checks: list) -> list[dict]:
    out = []
    for f in ("title", "statement", "solution", "delivery"):
        a, b = (old_q.get(f) or ""), (new_q.get(f) or "")
        if a != b:
            out.append({"field": f, "before": str(a)[:300], "after": str(b)[:300]})
    old_a = {a.get("key"): a for a in old_anchors if isinstance(a, dict)}
    for a in (new_q.get("anchors") or []):
        key = a.get("key")
        if key not in old_a:
            continue
        for f in ("label", "hint"):
            if (old_a[key].get(f) or "") != (a.get(f) or ""):
                out.append({"field": f"锚点 {key} 的 {f}",
                            "before": str(old_a[key].get(f) or "")[:300],
                            "after": str(a.get(f) or "")[:300]})
    old_c = {c.get("id"): c for c in old_checks if isinstance(c, dict)}
    for c in (new_q.get("checks") or []):
        cid = c.get("id")
        if cid not in old_c:
            continue
        for f in ("title", "prompt"):
            if (old_c[cid].get(f) or "") != (c.get(f) or ""):
                out.append({"field": f"校验 {cid} 的 {f}",
                            "before": str(old_c[cid].get(f) or "")[:300],
                            "after": str(c.get(f) or "")[:300]})
    return out


@app.post("/api/gen/draft/<did>/edit")
def api_gen_edit(did: str):
    """老师直接手改题目/解答/锚点文字/校验文字。判法参数不动。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    q = d.get("question") or {}
    old_q = dict(q)
    old_anchors = [dict(a) for a in (q.get("anchors") or []) if isinstance(a, dict)]
    old_checks = [dict(c) for c in (q.get("checks") or []) if isinstance(c, dict)]
    for f in ("title", "statement", "solution", "delivery"):
        if f in body and isinstance(body.get(f), str):
            q[f] = body[f].strip()
    by_key = {a.get("key"): a for a in (q.get("anchors") or []) if isinstance(a, dict)}
    anchor_items = [x for x in (body.get("anchors") or []) if isinstance(x, dict)]
    if body.get("replace_anchors"):
        # 结构化编辑：文本框清空 = 删掉这条；保持顺序，判法参数仍取原对象。
        kept = []
        for item in anchor_items:
            a = by_key.get(item.get("key"))
            if not a:
                continue
            for f in ("label", "hint"):
                if f in item and isinstance(item.get(f), str):
                    a[f] = item[f].strip()
            kept.append(a)
        q["anchors"] = kept
    else:
        for item in anchor_items:
            a = by_key.get(item.get("key"))
            if not a:
                continue
            for f in ("label", "hint"):
                if f in item and isinstance(item.get(f), str):
                    a[f] = item[f].strip()
    by_id = {c.get("id"): c for c in (q.get("checks") or []) if isinstance(c, dict)}
    check_items = [x for x in (body.get("checks") or []) if isinstance(x, dict)]
    if body.get("replace_checks"):
        kept = []
        for item in check_items:
            c0 = by_id.get(item.get("id"))
            if not c0:
                continue
            for f in ("title", "prompt"):
                if f in item and isinstance(item.get(f), str):
                    c0[f] = item[f].strip()
            kept.append(c0)
        q["checks"] = kept
    else:
        for item in check_items:
            c0 = by_id.get(item.get("id"))
            if not c0:
                continue
            for f in ("title", "prompt"):
                if f in item and isinstance(item.get(f), str):
                    c0[f] = item[f].strip()
    changes = _manual_changes(old_q, q, old_anchors, old_checks)
    if changes:
        d["manual_changes"] = ((d.get("manual_changes") or [])[-20:] + changes)[-20:]
    pipeline.normalize_question_shapes(q)
    steps_state = "kept"
    sync_issues = []
    old_statement = old_q.get("statement") or ""
    if (q.get("statement") or "") != old_statement and (q.get("anchors") or q.get("checks")):
        kind = pipeline.statement_change_kind(old_statement, q.get("statement") or "")
        need_rebuild = kind == "major"
        if kind == "minor":
            a_issues = pipeline.check_anchors(q.get("anchors") or [])
            c_issues = pipeline.check_checks(q.get("checks") or [], q.get("anchors") or [])
            need_rebuild = bool(a_issues or c_issues)
        if need_rebuild:
            try:
                q, sync_issues = _rebuild_steps(d, q)
                steps_state = "rebuilt"
            except Exception as exc:
                q.pop("anchors", None)
                q.pop("checks", None)
                steps_state = "cleared"
                sync_issues = ["题面大改后自动重生成锚点/校验失败：" + str(exc)[:120]]
    d["question"] = q
    if any(old_q.get(key) != q.get(key) for key in ("statement", "solution", "delivery")):
        d.pop("auto_review", None)
    d["edited_at"] = time.time()
    pipeline.save_draft(did, d)
    issues = _draft_issues(d, q)
    issues = list(issues or []) + list(sync_issues or [])
    return jsonify({"ok": True, "id": did, "question": q, "issues": issues,
                    "anchors": q.get("anchors") or [], "checks": q.get("checks") or [],
                    "steps": steps_state,
                    "unmet": _saved_draft_rules(d, q),
                    **_draft_extra(d),
                    "statement_html": md.render(q.get("statement") or ""),
                    "solution_html": md.render(q.get("solution") or "")})


@app.post("/api/gen/draft/<did>/review")
def api_gen_draft_review(did: str):
    """AI 复核：只看真问题，不自动改稿；老师的改动优先。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    try:
        context = {}
        if d.get("mode") == "composite":
            context = {"theme_id": d["theme"], "pairs": pipeline.parse_nodes(d["nodes"])}
        got = pipeline.review_teacher(q, d.get("manual_changes") or [],
                                      action=d.get("action") or "", rules=d.get("rules") or [], **context)
    except Exception as exc:
        return jsonify({"ok": False, "error": "复核调用失败：" + str(exc)[:160]}), 500
    issues = _draft_issues(d, q)
    return jsonify({"ok": True, "id": did, "review_status": got["status"],
                    "composite": got.get("composite"), "mode": d.get("mode") or "single",
                    "problems": pipeline.review_problems(got), "scenario_note": got["scenario_note"],
                    "action_evidence": got.get("action_evidence"), "issues": issues})


@app.post("/api/gen/draft/<did>/anchors")
@stream_generation("anchors")
def api_gen_anchors(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    try:
        anchors = pipeline.stage_anchors(q)
        issues = pipeline.check_anchors(anchors)
    except Exception as e:
        return _fail(e)
    q["anchors"] = anchors
    q.pop("checks", None)
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": anchors, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/revise-anchors")
def api_gen_revise_anchors(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("还没有锚点")}), 400
    try:
        anchors, issues = pipeline.revise_anchors(q, anchors, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["anchors"] = anchors
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["锚点：" + instruction[:160]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": anchors, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/revise-checks")
def api_gen_revise_checks(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句要改什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("先设计锚点")}), 400
    try:
        checks, issues = pipeline.revise_checks(q, anchors, q.get("checks") or [], instruction,
                                            composite=d.get("mode") == "composite")
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["checks"] = checks
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["校验：" + instruction[:160]]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": checks, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/checks")
@stream_generation("checks")
def api_gen_checks(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    if not q.get("anchors"):
        return jsonify({"error": i18n.t("先设计锚点，再设计校验")}), 400
    try:
        checks = pipeline.stage_checks(q, q["anchors"], composite=d.get("mode") == "composite")
        issues = pipeline.check_checks(checks, q["anchors"])
    except Exception as e:
        return _fail(e)
    q["checks"] = checks
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": checks, "step_issues": issues,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/anchor/<key>/revise")
def api_gen_anchor_revise(did: str, key: str):
    """只改这一条锚点（逐条改），别的锚点不动。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句这条锚点要改成什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    idx = next((i for i, a in enumerate(anchors) if a.get("key") == key), -1)
    if idx < 0:
        return jsonify({"error": i18n.t("没有这条锚点")}), 400
    try:
        got, issues = pipeline.revise_one_anchor(q, anchors, idx, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["anchors"] = got
    dropped = []
    if q.get("checks"):
        left = pipeline.check_checks(q["checks"], got)
        if left:
            dropped = [c.get("title") or c.get("id") for c in q["checks"]]
            q.pop("checks", None)
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["锚点 %s：%s" % (key, instruction[:160])]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": got, "checks": q.get("checks") or [],
                    "dropped_checks": dropped, "step_issues": [],
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/anchor/<key>/drop")
def api_gen_anchor_drop(did: str, key: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    try:
        got, checks, issues = pipeline.drop_anchor(anchors, q.get("checks") or [], key)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": issues[0], "issues": issues}), 400
    q["anchors"] = got
    if checks:
        q["checks"] = checks
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["删掉锚点 " + key]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "anchors": got, "checks": checks,
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/check/<cid>/revise")
def api_gen_check_revise(did: str, cid: str):
    """只改这一条校验（逐条改）。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    instruction = (body.get("instruction") or "").strip()
    if not instruction:
        return jsonify({"error": i18n.t("写一句这条校验要改成什么")}), 400
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    checks = q.get("checks") or []
    try:
        got, issues = pipeline.revise_one_check(q, anchors, checks, cid, instruction)
    except Exception as e:
        return _fail(e)
    if issues:
        return jsonify({"error": i18n.t("这条改完没过检查，已经保留原来那版。原因：") + issues[0],
                        "issues": issues}), 400
    q["checks"] = got
    d["question"] = q
    d["revisions"] = (d.get("revisions") or []) + ["校验 %s：%s" % (cid, instruction[:160])]
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": got, "step_issues": [],
                    "issues": _issues_full(d, q)})


@app.post("/api/gen/draft/<did>/drop-check")
def api_gen_drop_check(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    body = request.get_json(silent=True) or {}
    cid = (body.get("id") or "").strip()
    q = d.get("question") or {}
    q["checks"] = [c for c in (q.get("checks") or []) if c.get("id") != cid]
    d["question"] = q
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "checks": q["checks"]})


_DRAFT_LOCKS: dict[str, threading.Lock] = {}
_DRAFT_LOCKS_GUARD = threading.Lock()


def _draft_lock(did: str) -> threading.Lock:
    """同一份草稿同一时刻只允许一个入库请求（防双击两次建两道题）。"""
    with _DRAFT_LOCKS_GUARD:
        return _DRAFT_LOCKS.setdefault(did, threading.Lock())


def _followup_language(value: str, fallback: str = "") -> str:
    lang = (value or fallback or ("en" if i18n.EN else "zh")).strip().lower()
    return lang if lang in ("en", "zh") else ("en" if i18n.EN else "zh")


def _create_followup(parent: dict, relation: str, focus: str, lang: str, *,
                     relationship: str = "", opinion: str = "") -> dict:
    """父题上下文 → 现有 Follow-up 生成逻辑 → 独立 draft。两个入口共用。"""
    relation = (relation or "follow_up").strip().lower()
    if relation not in ("follow_up", "similar"):
        raise ValueError("关系只能是 follow_up 或 similar")
    pipeline.set_lang(_followup_language(lang))
    parent_qid = parent.get("id") or ""
    try:
        data = pipeline.stage_followup(parent, relation=relation, focus=focus,
                                       relationship=relationship, opinion=opinion)
    except ValueError:
        raise
    except Exception as exc:
        raise RuntimeError("Follow-up 生成失败：" + str(exc)[:200]) from exc
    design = dict(data.get("design") or {})
    design.update({
        "parent_code": parent.get("code") or "",
        "parent_question_id": parent_qid,
        "relation_type": relation,
        "paper_format": True,
        "ai_interaction": False,
        "original_visible": False,
        "prompt_version": pipeline.FOLLOWUP_PROMPT_VERSION,
        "teacher_relationship": relationship,
        "teacher_capability": focus,
        "teacher_opinion": opinion,
    })
    pipeline.report_progress("save", 92)
    fid = store.create_followup(
        parent_question_id=parent_qid,
        parent_code=parent.get("code") or "",
        relation_type=relation,
        chapter=parent.get("chapter") or "",
        title=(data.get("title") or "(无标题)").strip(),
        statement=(data.get("statement") or "").strip(),
        delivery=(data.get("delivery") or "").strip(),
        solution=(data.get("solution") or "").strip(),
        rubric=data.get("rubric") or [],
        design=design,
        source="followup_pipeline",
        model=pipeline.current_model(),
        status="draft",
    )
    return store.get_followup(fid) or {}


def _followup_response(fid: str, parent: dict) -> dict:
    f = store.get_followup(fid) or {}
    return {
        "ok": True,
        "followup": f,
        "statement_html": md.render(f.get("statement") or ""),
        "solution_html": md.render(f.get("solution") or ""),
        "parent_url": url_for("question_teacher", qid=parent["id"]),
        "detail_url": url_for("followup_detail", fid=fid),
    }


@app.post("/api/questions/<qid>/followup")
@stream_generation("followup")
def api_question_followup(qid: str):
    """教师题目详情直接生成/继续生成 Follow-up，使用父题上下文。"""
    parent = store.get(qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    return _generate_followup_for(parent)


@app.post("/api/gen/followup/<qid>/options")
@stream_generation("options")
def api_followup_options(qid: str):
    parent = store.get(qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"error": "无效的子题参数"}), 400
    pipeline.set_lang(_followup_language(body.get("lang") if body.get("lang") in ("en", "zh") else None))
    try:
        options = pipeline.suggest_followup(parent, _followup_text(body, "opinion", 1800))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 422
    return jsonify({"ok": True, "options": options})


def _followup_text(body: dict, key: str, limit: int = 1000) -> str:
    value = body.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit:
        raise ValueError("子题设计字段格式不正确或过长")
    return value.strip()


def _generate_followup_for(parent: dict, fallback_lang: str = ""):
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"error": "无效的子题参数"}), 400
    try:
        relation = (_followup_text(body, "relation") or "follow_up").lower()
        raw_lang = _followup_text(body, "lang").lower()
        focus = _followup_text(body, "focus")
        relationship = _followup_text(body, "relationship")
        opinion = _followup_text(body, "opinion", 1800)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if relation not in ("follow_up", "similar"):
        return jsonify({"error": i18n.t("关系只能是 follow_up 或 similar")}), 400
    if raw_lang and raw_lang not in ("en", "zh"):
        return jsonify({"error": i18n.t("语言只能是 en 或 zh")}), 400
    lang = _followup_language(raw_lang, fallback_lang)
    lock = _draft_lock("q:" + parent["id"] + ":followup")
    if not lock.acquire(timeout=40):
        return jsonify({"error": i18n.t("上一份 Follow-up 还在生成，等几秒再试")}), 409
    try:
        try:
            f = _create_followup(parent, relation, focus, lang, relationship=relationship, opinion=opinion)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
        except RuntimeError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500
        except Exception as exc:
            return _fail(exc)
        return jsonify(_followup_response(f.get("id") or "", parent))
    finally:
        lock.release()


@app.post("/api/gen/draft/<did>/followup")
@stream_generation("followup")
def api_gen_followup(did: str):
    """为已入库的出题草稿生成一道独立纸面 Follow-up，并绑定父题。"""
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    parent_qid = ((d.get("imported") or {}).get("qid") or "").strip()
    if not parent_qid:
        return jsonify({"error": i18n.t("先把这道题保存进题库，才能生成 Follow-up")}), 400
    parent = store.get(parent_qid)
    if not parent:
        return jsonify({"error": i18n.t("父题不存在或已删除")}), 404
    return _generate_followup_for(parent, d.get("lang") or "")


@app.post("/api/gen/draft/<did>/save")
@stream_generation("rubric")
def api_gen_save(did: str):
    lock = _draft_lock(did)
    if not lock.acquire(timeout=40):
        return jsonify({"error": i18n.t("上一次入库还没结束，等几秒再点一次")}), 409
    try:
        return _save_locked(did)
    finally:
        lock.release()


def _save_locked(did: str):
    d = pipeline.load_draft(did)
    if not d:
        return jsonify({"error": i18n.t("草稿不存在或已过期")}), 404
    q = d.get("question") or {}
    anchors = q.get("anchors") or []
    if not anchors:
        return jsonify({"error": i18n.t("还没有锚点，入库后学生交的东西没法判")}), 400
    sha = pipeline.content_sha(q)
    prev = d.get("imported") or {}
    if prev.get("qid") and prev.get("sha") == sha and store.get(prev["qid"]):
        d["closed"] = True
        d["closed_at"] = time.time()
        pipeline.save_draft(did, d)
        return jsonify({"ok": True, "id": prev["qid"], "already": True,
                        "url": url_for("question", qid=prev["qid"])})
    same = store.find_by_sha(sha)
    if same:
        d["imported"] = {"qid": same, "sha": sha, "ts": time.time()}
        d["closed"] = True
        d["closed_at"] = time.time()
        pipeline.save_draft(did, d)
        return jsonify({"ok": True, "id": same, "already": True,
                        "url": url_for("question", qid=same)})
    bad = pipeline.check_draft(q, pipeline.anchor_ctx(anchors),
                               lo=120 if d.get("mode") == "composite" else 80,
                               hi=800 if d.get("mode") == "composite" else 600) + \
        pipeline.check_anchors(anchors) + \
        _saved_draft_rules(d, q) + \
        pipeline.check_checks(q.get("checks") or [], anchors)
    if d.get("mode") == "composite":
        try:
            bad += pipeline.check_composite(q, d["theme"], pipeline.parse_nodes(d["nodes"]),
                                            require_connected=d.get("prompt_version") == pipeline.PROMPT_VERSION)
        except ValueError as e:
            return jsonify({"error": str(e)}), 400
    if bad:
        return jsonify({"error": i18n.t("入库前复检没过，先回去改题面或重生成：") + "；".join(bad[:3]),
                        "issues": bad}), 400
    try:
        meta = pipeline.stage_meta(q, anchors, q.get("checks") or [], d["chapter"], d["nodes"],
                                   action=d.get("action") or "")
    except Exception as e:
        return _fail(e)
    reqs = [r.get("text") if isinstance(r, dict) else str(r) for r in (meta.get("requirements") or [])]
    maps = [(r.get("text"), r.get("maps_to")) for r in (meta.get("requirements") or []) if isinstance(r, dict)]
    design = dict(meta.get("design") or {})
    design.update({"nodes": d["nodes"], "maps_to": maps, "rules": d.get("rules") or [],
                   "artifact": did})
    def _pts(v):
        try:
            fv = float(v)
            return int(fv) if fv.is_integer() else fv
        except (TypeError, ValueError):
            return None

    scoring = [{"maps_to": r.get("maps_to"), "points": _pts(r.get("points")), "text": r.get("text")}
               for r in (meta.get("requirements") or [])
               if isinstance(r, dict) and _pts(r.get("points")) is not None]
    if scoring:
        design["scoring"] = scoring
    if d.get("mode") == "composite":
        design.update({"mode": "composite", "theme": d.get("theme"),
                       "theme_title": d.get("theme_title"),
                       "integration": q.get("integration") or {}})
    if d.get("judgment"):
        design["judgment"] = d["judgment"]
    if d.get("cognitive"):
        design["cognitive"] = d["cognitive"]
    if d.get("action"):
        design["student_action"] = d["action"]
    qid = store.create(
        chapter=d["chapter"], title=q.get("title") or "(无标题)",
        statement=q.get("statement") or "", requirements=reqs,
        solution=q.get("solution") or "", design=design, source="pipeline",
        model=d.get("model") or ai_helper.MODEL, status="draft", delivery=q.get("delivery") or "",
        anchors=anchors, checks=q.get("checks") or [], ui=meta.get("ui") or {},
        content_sha=sha)
    d["imported"] = {"qid": qid, "sha": sha, "ts": time.time()}
    d["closed"] = True
    d["closed_at"] = time.time()
    pipeline.save_draft(did, d)
    return jsonify({"ok": True, "id": qid, "url": url_for("question", qid=qid)})


@app.post("/api/questions")
def api_create():
    body = request.get_json(silent=True) or {}
    code = (body.get("chapter") or "").strip()
    if not chapters.get(code):
        return jsonify({"error": i18n.t("章节不存在")}), 400
    q = body.get("question") or {}
    title = (q.get("title") or "").strip()
    stmt = (q.get("statement") or "").strip()
    if not title or not stmt:
        return jsonify({"error": i18n.t("标题和题面不能为空")}), 400
    reqs = q.get("requirements") or []
    if isinstance(reqs, str):
        reqs = [x.strip() for x in reqs.splitlines() if x.strip()]
    qid = store.create(code, title, stmt, reqs, q.get("solution") or "",
                       q.get("design") or {}, source=body.get("source") or "ai",
                       model=body.get("model") or "", status="draft",
                       delivery=q.get("delivery") or "")
    return jsonify({"ok": True, "id": qid, "url": url_for("question", qid=qid)})


@app.post("/api/followups/<fid>/edit")
def api_followup_edit(fid: str):
    """编辑已生成的纸面 Follow-up（题面/答案/rubric）。"""
    f = store.get_followup(fid)
    if not f:
        return jsonify({"error": i18n.t("Follow-up 不存在")}), 404
    parent = store.get(f.get("parent_question_id") or "")
    if not parent:
        return jsonify({"error": i18n.t("父题不存在")}), 404
    body = request.get_json(silent=True) or {}
    title = str(body.get("title") if body.get("title") is not None else f.get("title") or "").strip()
    statement = str(body.get("statement") if body.get("statement") is not None else f.get("statement") or "").strip()
    delivery = str(body.get("delivery") if body.get("delivery") is not None else f.get("delivery") or "").strip()
    solution = str(body.get("solution") if body.get("solution") is not None else f.get("solution") or "").strip()
    rubric = body.get("rubric") if isinstance(body.get("rubric"), list) else f.get("rubric") or []
    design = f.get("design") or {}
    check = {"title": title, "statement": statement, "delivery": delivery,
             "solution": solution, "rubric": rubric, "design": design}
    issues = pipeline.check_followup(check, parent, f.get("relation_type") or "follow_up")
    if issues:
        return jsonify({"error": i18n.t("Follow-up 修改没过检查：") + "；".join(issues[:3]),
                        "issues": issues}), 400
    if not store.update_followup(fid, title, statement, delivery, solution, rubric):
        return jsonify({"error": i18n.t("保存失败")}), 500
    return jsonify(_followup_response(fid, parent))


@app.post("/api/questions/<qid>/status")
def api_status(qid: str):
    body = request.get_json(silent=True) or {}
    ok = store.set_status(qid, body.get("status") or "")
    if not ok:
        return jsonify({"error": i18n.t("状态非法或题目不存在")}), 400
    return jsonify({"ok": True, "status": body.get("status")})


@app.post("/api/questions/<qid>/delete")
def api_delete(qid: str):
    if not store.delete(qid):
        return jsonify({"error": i18n.t("题目不存在")}), 404
    return jsonify({"ok": True})


@app.post("/questions/new")
def create_manual():
    code = (request.form.get("chapter") or "").strip()
    if not chapters.get(code):
        abort(400)
    title = (request.form.get("title") or "").strip()
    stmt = (request.form.get("statement") or "").strip()
    if not title or not stmt:
        return render_template("new_question.html", chapters=chapters.CHAPTERS,
                               c=chapters.get(code), error="标题和题面不能为空"), 400
    reqs = [x.strip() for x in (request.form.get("requirements") or "").splitlines() if x.strip()]
    qid = store.create(code, title, stmt, reqs, (request.form.get("solution") or "").strip(),
                       {}, source="manual", status="draft",
                       delivery=(request.form.get("delivery") or "").strip())
    return redirect(url_for("question", qid=qid))


@app.get("/export/dataset")
def export_dataset():
    """一键导出分析数据集：跑 scripts/export_data.py，把最新的 zip 发回去。"""
    import subprocess
    script = ROOT / "scripts" / "export_data.py"
    subprocess.run([sys.executable, str(script)], check=True, timeout=120,
                   stdout=subprocess.DEVNULL)
    zips = sorted((ROOT / "exports").glob("*.zip"))
    if not zips:
        abort(500)
    return send_file(zips[-1], as_attachment=True)


# ------------------------------------------------------------------ 产线人审
@app.get("/gen/review")
def gen_review_list():
    got = review_mod.list_artifacts()
    return render_template("gen_review_list.html", items=got["items"], hidden=got["hidden"])


@app.get("/gen/review/<name>")
def gen_review_page(name: str):
    d = review_mod.load(name)
    if not d:
        abort(404)
    d["_name"] = name
    vm = review_mod.analyze(d)
    q = dict(vm["question"])
    q["statement_html"] = md.render(q.get("statement") or "")
    q["solution_html"] = md.render(q.get("solution") or "")
    vm["question"] = q
    return render_template("gen_review.html", vm=vm, q=q, name=name)


@app.post("/api/gen/review/<name>")
def api_gen_review(name: str):
    body = request.get_json(force=True, silent=True) or {}
    status = body.get("status")
    if status not in ("approved", "rejected"):
        return jsonify({"ok": False, "error": i18n.t("status 只能是 approved / rejected")}), 400
    note = (body.get("note") or "").strip()[:500]
    if status == "rejected" and not note:
        return jsonify({"ok": False, "error": i18n.t("打回要写理由")}), 400
    import time as _time
    payload = {"status": status, "checks": body.get("checks") or [], "note": note, "ts": _time.time()}
    if not review_mod.save_review(name, payload):
        return jsonify({"ok": False, "error": i18n.t("产物不存在")}), 404
    if status == "approved":
        got = review_mod.import_artifact(name)
        if not got.get("ok"):
            return jsonify({"ok": False, "error": got.get("error") or "入库失败"}), 500
        return jsonify({"ok": True, "qid": got["qid"], "already": got.get("already", False)})
    return jsonify({"ok": True})


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "chapters": [c["code"] for c in chapters.SITE_CHAPTERS],
                    "questions": store.counts(), "db": str(store.DB),
                    "model": ai_helper.MODEL, "has_key": bool(ai_helper._key())})


def main():
    # 本机开发默认只监听 127.0.0.1；搬到服务器上给别人用时设 MATH_HOST=0.0.0.0
    app.run(host=os.environ.get("MATH_HOST", "127.0.0.1"),
            port=int(os.environ.get("MATH_PORT", "5055")), debug=False, threaded=True)


if __name__ == "__main__":
    main()

