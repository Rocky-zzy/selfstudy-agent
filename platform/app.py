"""Math for AI. Start with python platform/app.py."""
from __future__ import annotations

import os
import re
from urllib.parse import unquote, urlsplit

import ai_helper
import ai_settings  # noqa: F401
import chapters
import course_store
import course_views
import draft_views  # noqa: F401
import followup_views  # noqa: F401
import generation_views  # noqa: F401
import grading_queue
import grading_views  # noqa: F401

# Import each route module once. They use web_runtime, never this entry point.
import home_views  # noqa: F401
import i18n
import library_store
import library_views
import paper_queue
import paper_store
import paper_views
import pipeline
import review_views  # noqa: F401
import shared_login
import store
import tutor_views  # noqa: F401
import work_store
import work_views  # noqa: F401
from flask import (
    Response,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from web_runtime import APP_DIR, ASK_LIMIT, ASK_WARN_AT, _teacher_tryout_sid, app, report_error  # noqa: F401
from werkzeug.exceptions import HTTPException

app.register_blueprint(course_views.bp)
app.register_blueprint(library_views.bp)
app.register_blueprint(paper_views.bp)


@app.errorhandler(work_store.PublicationClosed)
def _publication_closed(_error):
    return jsonify({"ok": False, "error": "该练习或作业当前未开放"}), 404


# ============================================================ 登录与角色边界
# 学生 / 教师（开发者）使用两套入口和两套页面；不再有「切换角色」的 cookie。
# 教师端路径默认拒绝学生，学生端路径默认拒绝教师；新路由如果没归类，按教师端处理。
PUBLIC_PATHS = ("/login", "/logout", "/api/health", "/sso/callback")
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
    # 教师直达链接先显示教师表单，避免学生表单按角色过滤掉目标页。
    role = "teacher" if request.path.startswith("/teacher/") else None
    return redirect(url_for("login", next=request.script_root + nxt, role=role))


def _login_required(message):
    if session.get("role"):
        session.clear()
    if _wants_json():
        return jsonify({"ok": False, "need_login": True, "error": i18n.t(message)}), 401
    return _login_redirect()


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

    role = session.get("role")
    if role not in ("student", "teacher"):
        return _login_required("请先登录")
    if session.get("common_session_id") and not shared_login.valid_session():
        return _login_required("登录已过期，请重新登录")

    if role == "student":
        owner = session.get("student_id")
        if not owner or not work_store.valid_student_session(
                owner, session.get("student_session_key") or "", app.config["STUDENT_DEMO_LOGIN"]):
            return _login_required("登录已过期，请重新登录")
    else:
        username = session.get("teacher_username")
        teacher = work_store.get_teacher_by_username(username) if username else None
        if not teacher or teacher["id"] != session.get("teacher_id"):
            return _login_required("登录已过期，请重新登录")
        owner = _teacher_tryout_sid(username)

    if path.startswith("/api/attempts/"):
        aid = (request.view_args or {}).get("aid") or ""
        attempt = work_store.get_attempt(aid)
        if not attempt or attempt.get("student_id") != owner:
            return jsonify({"ok": False, "error": i18n.t("没有这份作答")}), 404
        if (role == "student" and request.endpoint not in ("api_attempt_feedback", "api_messages")
                and not library_store.allowed(attempt["question_id"], attempt["assignment_id"] or "", owner)):
            return jsonify({"ok": False, "error": "该练习或作业当前未开放"}), 404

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
    for queue in (grading_queue, paper_queue):
        try:
            queue.ensure_worker()
        except Exception:
            app.logger.exception("%s.ensure_worker failed", queue.__name__)
    return None


@app.after_request
def _private_response(response):
    if request.path == "/sso/callback":
        response.headers["Referrer-Policy"] = "no-referrer"
    if not request.path.startswith(("/assets/", "/static/")) and (
            session.get("role") or request.path in ("/logout", "/sso/callback") or request.path.startswith("/login")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.before_request
def _gen_ai_cfg():
    """出题相关 API 用教师配置的模型（没有配置就退回平台模型）。"""
    if request.path.startswith("/api/gen/") or request.endpoint in ("api_question_followup", "library.suggest_rubric"):
        pipeline.set_lang(None)
        try:
            pipeline.set_ai_cfg(work_store.get_teacher_ai())
        except Exception:
            app.logger.exception("reading teacher AI settings failed")
            pipeline.set_ai_cfg(None)

store.init()
store.seed_if_empty()
store.sync_seed_meta()
work_store.init()
course_store.init()
library_store.init()
paper_store.init()
if teacher_password := os.environ.get("MATH_BOOTSTRAP_TEACHER_PASSWORD"):
    work_store.ensure_default_teacher(password=teacher_password)

# 英文界面：题库内容也换成英文（只改写还是中文原样的行，老师改过的跳过）
if i18n.EN:
    try:
        import bank_en
        _en_rep = bank_en.apply_to_db()
        if _en_rep.get("questions") or _en_rep.get("assignments"):
            print("bank_en:", _en_rep)
    except Exception:
        app.logger.exception("English bank initialization failed")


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
    if p.suffix == ".js":
        return url_for("assets", name=name, lang=lang or i18n.language(), v=v)
    return url_for("assets", name=name, v=v)


# ------------------------------------------------------------------ 页面
@app.context_processor
def _inject_role():
    return {"auth_role": session.get("role") or "",
            "shared_logout_token": session.get("shared_logout_token") or "",
            "isolated_http_fixture": app.config.get("ISOLATED_HTTP_FIXTURE", False),
            "student_ext": session.get("student_external_id") or "",
            "teacher_username": session.get("teacher_username") or "",
            "LANG": i18n.language(), "EN": i18n.language() == "en", "ui": i18n.t,
            "validation_message": i18n.validation_message}


@app.errorhandler(500)
def _server_error(error):
    reference = report_error(error.original_exception or error)
    if _wants_json():
        return jsonify(ok=False, error=i18n.t("服务器错误"), error_id=reference), 500
    return render_template("error.html", code=500, name=error.name, error_id=reference), 500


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
    lang = request.args.get("lang") or ("en" if i18n.EN else "zh")
    if lang != "en" or path.suffix.lower() != ".js":
        return send_file(path)
    return Response(i18n.t(path.read_text(encoding="utf-8"), "en"),
                    mimetype="application/javascript; charset=utf-8")


@app.post("/teacher/language")
def teacher_language():
    lang = (request.get_json(silent=True) or {}).get("language")
    if lang not in ("en", "zh"):
        abort(400)
    response = Response(status=204)
    response.set_cookie(i18n.teacher_language_cookie(), lang, max_age=365 * 86400,
                        path=request.script_root + "/", httponly=True, samesite="Lax",
                        secure=app.config["SESSION_COOKIE_SECURE"])
    return response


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
    identifier = (request.form.get("student_id") or "").strip().upper()
    nxt = request.form.get("next") or ""
    if not re.fullmatch(r"(?:L[0-9]{2}-)?[0-9]{8}", identifier):
        message = "Enter an eight-digit ID or class-ID." if i18n.EN else "请输入八位学号或班级-学号。"
        return _login_page("student", message, student_id=identifier), 400
    sid = course_store.login_account(identifier)
    password = request.form.get("password") or ""
    stu = None
    if sid and len(password) <= 128:
        stu = work_store.authenticate_student(sid, password, demo=app.config["STUDENT_DEMO_LOGIN"])
    if not stu:
        message = ("Student ID or password is incorrect." if i18n.EN else "学号或密码不正确。")
        return _login_page("student", message, student_id=identifier), 401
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


if os.environ.get("MATH_SSO_CLIENT_SECRET"):
    @app.post("/sso/callback")
    def shared_login_callback():
        return shared_login.redeem(_login_page)


@app.route("/logout", methods=("GET", "POST") if os.environ.get("MATH_SSO_CLIENT_SECRET") else ("GET",))
def logout():
    if session.get("common_session_id"):
        return shared_login.logout()
    session.clear()
    return redirect(url_for("login"))




@app.get("/api/health")
def health():
    if app.config.get("ISOLATED_HTTP_FIXTURE") or os.environ.get("MATH_SSO_CLIENT_SECRET"):
        store.counts()
        return jsonify({"ok": True})
    return jsonify({"ok": True, "chapters": [c["code"] for c in chapters.SITE_CHAPTERS],
                    "questions": store.counts(), "db": str(store.DB),
                    "model": ai_helper.MODEL, "has_key": bool(ai_helper._key())})


def main():
    # 本机开发默认只监听 127.0.0.1；搬到服务器上给别人用时设 MATH_HOST=0.0.0.0
    app.run(host=os.environ.get("MATH_HOST", "127.0.0.1"),
            port=int(os.environ.get("MATH_PORT", "5055")), debug=False, threaded=True)


if __name__ == "__main__":
    main()
