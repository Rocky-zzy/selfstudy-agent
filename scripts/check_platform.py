"""Standalone regression checks on synthetic accounts, run with python scripts/check_platform.py."""
import inspect
import os
import secrets
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


def main():
    root = Path(__file__).resolve().parents[1]
    (root / "work").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root / "work", prefix="platform-check-"))
    os.environ.update(MATH_DATA=str(folder), MATH_DB=str(folder / "check.db"), MATH_AI="stub",
                      MATH_URL_PREFIX="/math", MATH_GRADING_WORKER="0", MATH_PAPER_WORKER="0",
                      MATH_SECRET=secrets.token_urlsafe(),
                      MATH_SSO_CLIENT_SECRET=secrets.token_urlsafe(), MATH_HTTPS="0",
                      MATH_BOOTSTRAP_TEACHER_PASSWORD=secrets.token_urlsafe())
    sys.path.insert(0, str(root / "platform"))
    import shared_login
    import work_store as store
    from app import app

    assert store.DB.resolve() == folder / "check.db"
    app.testing = True
    seen = set()
    for rule in app.url_map.iter_rules():
        handler = app.view_functions[rule.endpoint]
        inspect.signature(handler).bind(**dict.fromkeys(rule.arguments))
        for method in rule.methods - {"OPTIONS", "HEAD"}:
            key = method, rule.rule
            assert key not in seen, key
            seen.add(key)
    assert app.view_functions["api_gen_save"].__name__ == "api_gen_save"

    student = store.ensure_student("20001234")
    teacher = store.get_teacher_by_username("teacher1")
    # Simulate an unmounted WSGI server. DispatcherMiddleware adds the prefix itself.
    app.config["APPLICATION_ROOT"] = "/"
    client = app.test_client()
    # A bookmarked teacher page should survive a sign-in. A student login cannot target it.
    target = "/math/teacher/paper-grading/usage/?lang=zh"
    login = client.get(target)
    assert login.status_code == 302 and urlsplit(login.location).path == "/math/login"
    assert parse_qs(urlsplit(login.location).query) == {"next": [target], "role": ["teacher"]}
    form = client.get(login.location)
    assert b'name="username"' in form.data and f'name="next" value="{target}"'.encode() in form.data
    denied = client.get("/math/login", query_string={"role": "student", "next": target})
    assert b'name="student_id"' in denied.data and b'name="next" value="/math/"' in denied.data
    assert b'name="student_id"' in client.get("/math/", follow_redirects=True).data
    assert b'name="next" value="/math/student/review"' in client.get(
        "/math/student/review", follow_redirects=True).data
    signed_in = client.post("/math/login/teacher", data={
        "username": "teacher1", "password": os.environ["MATH_BOOTSTRAP_TEACHER_PASSWORD"], "next": target})
    assert signed_in.status_code == 302 and signed_in.location == target
    assert client.get(target).status_code == 200
    client = app.test_client()
    callback = "/math/sso/callback"
    ticket = secrets.token_urlsafe(40)
    for role, account in (("student", student), ("teacher", teacher)):
        assert store.bind_federated_identity(shared_login.SSO_ISSUER, role, role, account["id"],
                                             provision_sso_session=role == "student")
        identity = dict(issuer=shared_login.SSO_ISSUER, identity_id=role, role=role,
                        common_session_id=secrets.token_urlsafe(), active=True)
        with patch.object(shared_login, "_portal_sso_post", return_value=identity) as portal:
            r = client.post(callback, data={"ticket": ticket})
            assert r.status_code == 303 and r.location == "/math/", (r.status_code,r.location)
            assert "Path=/math/" in r.headers["Set-Cookie"]
            assert client.get("/math/").status_code == 200
            assert client.get("/math/logout").status_code == 405
            assert client.post("/math/logout").status_code == 403
            url = "/math/api/" + role + "/ai"
            assert client.post(url, json={"base_url": "https://example.invalid", "api_key": "test"}).status_code == 200
            assert client.post(url, json={"base_url": "https://other.invalid"}).status_code == 400
            assert client.post(url, json={"clear": True}).json["cleared"]
            if role == "student":
                assert client.post("/math/api/teacher/ai", json={"clear": True}).status_code == 403
                portal.return_value = {"active": False}
                assert client.get("/math/api/attempts/test/messages").status_code == 401
            else:
                with client.session_transaction(path="/math/") as session:
                    token = session["shared_logout_token"]
                portal.side_effect = lambda path, data, identity=identity: {"ok": True} if path == "revoke-session" else identity
                assert client.post("/math/logout", data={"logout_token": token}).location == "/"
        with patch.object(shared_login, "_portal_sso_post", return_value=None):
            assert client.post(callback, data={"ticket": ticket}).status_code == 401

    runs = [store.add_ai_run("example", "revision", "completed", [], 0, "", "", "", "test", "test",
                             accepted=accepted) for accepted in (True, False)]
    assert store.latest_ai_run("revision")["id"] == runs[1]
    assert store.latest_ai_run("revision", accepted_only=True)["id"] == runs[0]
    print("PASS", len(seen), "route signatures, simulated SSO, role separation, model settings and grading history")


if __name__ == "__main__":
    main()
