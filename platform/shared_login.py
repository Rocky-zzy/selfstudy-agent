"""Joint portal session validation and one-time ticket exchange. Only enabled by the Math bridge configuration."""
import json
import os
import re
import secrets
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener
from urllib.request import Request as UrlRequest

import i18n
import work_store
from flask import abort, redirect, request, session, url_for
from web_runtime import app

_RAW_SSO_PORTAL_ORIGIN = os.environ.get("MATH_SSO_PORTAL_ORIGIN", "http://127.0.0.1:18000").rstrip("/")
_SSO_PORTAL_MATCH = re.fullmatch(r"http://127\.0\.0\.1:(\d{1,5})", _RAW_SSO_PORTAL_ORIGIN)
if not _SSO_PORTAL_MATCH or not 1 <= int(_SSO_PORTAL_MATCH.group(1)) <= 65535:
    raise ValueError("MATH_SSO_PORTAL_ORIGIN must be a local loopback HTTP origin with a valid port")
SSO_PORTAL_ORIGIN = _RAW_SSO_PORTAL_ORIGIN
SSO_ISSUER = "education-agent-discrete"


class _NoPortalRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _portal_sso_post(path: str, payload: dict) -> dict | None:
    """Call the discrete portal over loopback; never send bridge secrets to a browser URL."""
    secret = os.environ.get("MATH_SSO_CLIENT_SECRET", "")
    if not secret or path not in {"redeem", "session-status", "revoke-session"}:
        return None
    body = json.dumps(payload).encode("utf-8")
    req = UrlRequest(
        SSO_PORTAL_ORIGIN + "/api/auth/math/" + path,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + secret},
        method="POST",
    )
    try:
        with build_opener(ProxyHandler({}), _NoPortalRedirect()).open(req, timeout=3) as response:
            raw = response.read(16385)
            if response.status != 200 or len(raw) > 16384:
                return None
            result = json.loads(raw.decode("utf-8"))
            return result if isinstance(result, dict) else None
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        return None


def valid_session():
    shared = _portal_sso_post("session-status", {"common_session_id": session["common_session_id"]})
    return (shared and shared.get("active") is True
            and shared.get("identity_id") == session.get("shared_identity_id")
            and shared.get("role") == session.get("role"))


def redeem(_login_page):
    # A click on the same shared origin is expected; cross-site browser forms are not.
    if request.headers.get("Sec-Fetch-Site") in {"cross-site", "same-site"}:
        abort(403)
    # A failed account switch must not leave the previous Math identity active.
    old_bridge = session.get("common_session_id")
    session.clear()
    if old_bridge:
        _portal_sso_post("revoke-session", {"common_session_id": old_bridge})
    ticket = (request.form.get("ticket") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{40,100}", ticket):
        return _login_page("student", i18n.t("共同登录凭证无效或已过期。")), 401
    identity = _portal_sso_post("redeem", {"ticket": ticket})
    if not identity:
        return _login_page("student", i18n.t("共同登录凭证无效或已过期。")), 401
    issuer = identity.get("issuer")
    identity_id = identity.get("identity_id")
    role = identity.get("role")
    common_session_id = identity.get("common_session_id")
    if (issuer != SSO_ISSUER
            or not isinstance(identity_id, str) or not identity_id.strip()
            or not isinstance(role, str) or role not in {"student", "teacher"}
            or not isinstance(common_session_id, str) or not common_session_id.strip()):
        return _login_page("student", i18n.t("共同登录身份信息无效。")), 401
    local_id = work_store.federated_account(issuer, identity_id, role)
    if not local_id:
        return _login_page(role, i18n.t("此测试身份尚未绑定题库账号，请联系项目组。")), 403

    session.clear()
    session.permanent = True
    session["role"] = role
    session["common_session_id"] = common_session_id
    session["shared_identity_id"] = identity_id
    session["shared_logout_token"] = secrets.token_urlsafe(32)
    if role == "student":
        student = work_store.get_student_by_id(local_id)
        if not student:
            session.clear()
            return _login_page("student", i18n.t("关联的题库学生账号不存在。")), 403
        session["student_id"] = student["id"]
        session["student_external_id"] = student["external_id"]
        session["student_session_key"] = student.get("session_key") or ""
        if not work_store.valid_student_session(
                student["id"], session["student_session_key"], app.config["STUDENT_DEMO_LOGIN"]):
            session.clear()
            return _login_page("student", i18n.t("该学生账号尚未配置可用会话，请联系项目组。")), 403
    else:
        teacher = work_store.get_teacher_by_id(local_id)
        if not teacher:
            session.clear()
            return _login_page("teacher", i18n.t("关联的题库教师账号不存在。")), 403
        session["teacher_id"] = teacher["id"]
        session["teacher_username"] = teacher["username"]
    return redirect(url_for("index"), code=303)


def logout():
    common_session_id = session.get("common_session_id")
    if common_session_id:
        if request.method != "POST":
            abort(405)
        supplied = request.form.get("logout_token") or ""
        expected = session.get("shared_logout_token") or ""
        if not expected or not supplied.isascii() or not secrets.compare_digest(expected, supplied):
            abort(403)
        result = _portal_sso_post("revoke-session", {"common_session_id": common_session_id})
        if not result or result.get("ok") is not True:
            # Never report a common session as revoked when the portal couldn't confirm.
            return ("Math logout could not be confirmed. Retry or sign out at the shared homepage.",
                    503, {"Content-Type": "text/plain; charset=utf-8"})
    session.clear()
    return redirect("/" if common_session_id else url_for("login"), code=303 if common_session_id else 302)
