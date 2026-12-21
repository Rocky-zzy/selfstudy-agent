"""Flask instance, prefix, session accessors and shared request helpers."""
from __future__ import annotations

import math
import os
import re
import secrets
from datetime import timedelta
from pathlib import Path

import i18n
import md
import work_store
from flask import request, session
from werkzeug.exceptions import NotFound
from werkzeug.middleware.dispatcher import DispatcherMiddleware

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent


app = i18n.LocalizedFlask(__name__, template_folder=str(APP_DIR / "templates"),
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
        if environ["PATH_INFO"] == "/api/health" and not os.environ.get("MATH_SSO_CLIENT_SECRET"):
            return flask_wsgi(environ, start_response)
        return NotFound()(environ, start_response)

    app.wsgi_app = DispatcherMiddleware(outside_mount, {mount_path: flask_wsgi})


TRYOUT_PREFIX = "__tryout__:"


def report_error(exc: Exception) -> str:
    """Log the failing handler and location without recording request data or credentials."""
    import traceback
    reference = secrets.token_hex(6)
    app.logger.error("error_id=%s endpoint=%s type=%s\n%s", reference, request.endpoint,
                     type(exc).__name__, "".join(traceback.format_tb(exc.__traceback__)))
    return reference


def _teacher_tryout_sid(username: str = "") -> str:
    """教师试做使用独立身份，不建 students 行，也不会混进学生统计。"""
    username = (username or session.get("teacher_username") or "").strip().lower()
    return TRYOUT_PREFIX + username


def _is_tryout_attempt(attempt) -> bool:
    return bool(attempt and str(attempt.get("student_id") or "").startswith(TRYOUT_PREFIX))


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


def _qs(q: dict) -> dict:
    q = dict(q)
    q["statement_html"] = md.render(q.get("statement") or "", draft_prose=True)
    q["solution_html"] = md.render(q.get("solution") or "", draft_prose=True)
    q["preview"] = _preview(q)
    return q


def _preview(q: dict) -> str:
    """Use an intact introductory sentence, or public answer labels when it needs a display equation."""
    statement = (q.get("statement") or "").strip()
    lead = ""
    for i, part in enumerate(re.split("(" + md.MATH + ")", statement, flags=re.S)):
        if i % 2:
            if part.startswith(("$$", r"\[")) or len(part) > 65:
                break
            lead += part
        else:
            sentence = re.search(r"[。！？!?]|\.(?=\s|$)", part)
            lead += part[:sentence.end()] if sentence else part
            if sentence:
                if len(lead) <= 165:
                    return re.sub(r"\s+", " ", lead.replace("**", "").lstrip("# ")).strip()
                break
        if len(lead) > 165:
            break
    labels = [it["label"] for it in q.get("anchors") or [] if isinstance(it, dict) and it.get("label")]
    return " · ".join(labels[:2]) if labels else ""
