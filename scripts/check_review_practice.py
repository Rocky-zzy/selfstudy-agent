"""Exercise the student's private review choices with synthetic submissions and no model."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch


def main():
    root = Path(__file__).resolve().parents[1]
    (root / "work").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root / "work", prefix="review-practice-"))
    password = secrets.token_urlsafe()
    os.environ.update(MATH_DATA=str(folder), MATH_DB=str(folder / "test.db"), MATH_AI="stub",
                      MATH_URL_PREFIX="/math", MATH_HTTPS="0", MATH_LANG="en", MATH_STUDENT_DEMO="1",
                      MATH_GRADING_WORKER="0", MATH_PAPER_WORKER="0", MATH_SECRET=secrets.token_urlsafe(),
                      MATH_BOOTSTRAP_TEACHER_PASSWORD=password)
    sys.path.insert(0, str(root / "platform"))
    from app import app
    import course_store as course
    import learning
    import review_store as marks
    import rubrics
    import store
    import student_review as review
    import work_store as w

    app.testing = True
    app.config["APPLICATION_ROOT"] = "/"
    assert w.DB.resolve() == folder / "test.db"
    course.roster_import("L01", "00000001,Lin\n00000002,Sam", True)
    with course.connection() as db:
        lin, sam = (r[0] for r in db.execute("SELECT student_id FROM course_roster ORDER BY number"))

    def student(number):
        c = app.test_client()
        res = c.post("/math/login/student", data={"student_id": "L01-%08d" % number})
        assert res.status_code == 302
        return c

    def official_state():
        with closing(w.conn()) as c:
            return {table: [tuple(r) for r in c.execute(f"SELECT * FROM {table}")] for table in (
                "submissions", "submission_revisions", "attempts", "grades", "item_grades", "teacher_reviews",
                "ai_review_runs", "grading_jobs", "review_corrections", "review_correction_jobs",
                "messages", "snapshots", "check_runs", "pg_published", "pg_jobs", "pg_calls")}

    def make_question(code, solution):
        qid = store.upsert_question(code, code[:3], "Question " + code, "Prompt " + code + " $x^2$",
                                    ["PRIVATEREQUIREMENT"], solution=solution, delivery="Explain your steps.")
        return store.get(qid)

    q = make_question("L03-P1", "PRIVATESOLUTION")
    second = make_question("L07-P2", "")
    store.save_assignment("hw", "Homework", [(q["id"], "")], ["L03"], seq=1)
    course.set_assignment_scope("hw", ["L01"])
    catalog = deepcopy(rubrics.load())
    for question, key in [(q, "L03-P1-v4"), (second, "L07-P2-v2")]:
        ref = next(r for r in catalog["questions"] if r["id"] == "rubric-" + key)
        ref["question_fingerprints"] = [next(iter(rubrics.question_fingerprints(question)))]

    def submit(owner, question, homework="", wrong=False):
        binding = rubrics.find_for_question(question)
        aid = w.open_attempt(owner, homework, question["id"])["id"]
        rubric = rubrics.frozen(binding["rubric"])
        rev = w.save_submission(aid, {}, {}, "PRIVATEORIGINAL ⟦x^2⟧", {}, [], 0, False, question, rubric,
                                binding["version"], binding["hash"], {}, binding["policy"])
        items = [dict(kind="answer", id=item["id"], verdict="partial" if wrong and n == 1 else "correct",
                      reason="PRIVATEREASON", evidence={"quote": "PRIVATEORIGINAL", "source": "text"})
                 for n, item in enumerate(rubric["answer_items"])]
        w.add_ai_run(aid, rev, "completed", items, 2.5, "", "", "", "fixture", "fixture")
        return aid, rev

    root_api = "/math/api/student/review/"
    root_page = "/math/student/review"
    client, other, anon, teacher = student(1), student(2), app.test_client(), app.test_client()
    assert teacher.post("/math/login/teacher", data=dict(username="teacher1", password=password)).status_code == 302
    with patch.object(rubrics, "load", return_value=catalog):
        aid, rev = submit(lin, q, "hw", True)
        good, good_rev = submit(lin, second)
        submit(sam, q, "hw")
        old = w.open_attempt(lin, "historical", q["id"])["id"]
        with closing(w.conn()) as db, db:
            db.execute("UPDATE attempts SET status='submitted' WHERE id=?", (old,))
            db.execute("INSERT INTO submissions(attempt_id,ts) VALUES(?,1)", (old,))
        blank = w.open_attempt(lin, "", q["id"])["id"]
        traditional = w.open_attempt(lin, "plain", q["id"])["id"]
        w.save_submission(traditional, {}, {}, "legacy", {}, [], question=dict(q, design={"traditional": {"kind": "choice"}}))
        missing = w.open_attempt(lin, "missing", q["id"])["id"]
        w.save_submission(missing, {}, {}, "old", {}, [], question={})
        attempted = w.open_attempt("__tryout__:teacher1", "", q["id"])["id"]
        w.save_submission(attempted, {}, {}, "tryout", {}, [], question=q)
        marks.set_note(lin, aid, "PRIVATENOTE")
        marks.save_draft(lin, aid, {"reason": "PRIVATECORRECTION"}, rev, review.assessment_hash(aid))
        prior_mark = marks.get_mark(lin, aid)
        marks.init()
        marks.init()
        before = official_state()
        row = review.list_rows(lin)["rows"][0]
        assert row["attempt_id"] == aid and row["later_key"]
        choices = review.list_rows(lin, "bookmark")["choices"]
        assert {item["attempt_id"] for item in choices} == {aid, good}
        assert not review.list_rows(lin, "passed")["rows"]
        assert client.get(root_page + "/" + old).status_code == 200
        for bad in (old, blank, traditional, missing, attempted):
            assert client.get(root_page + "/" + bad + "/practice").status_code == 404
            for action in ("scratch", "compare"):
                assert client.get(root_api + bad + "/practice/" + action + "?revision=" + rev).status_code == 404
            assert client.post(root_api + bad + "/practice/later", json={}).status_code == 404
        assert client.post(root_api + traditional + "/bookmark", json={"bookmark": True}).status_code == 404
        assert client.post(root_api + blank + "/bookmark", json={"bookmark": True}).status_code == 400
        for who, status in ((other, 404), (anon, 401), (teacher, 403)):
            assert who.get(root_page + "/" + aid + "/practice").status_code == (302 if who == anon else 404)
            for action in ("scratch", "compare"):
                assert who.get(root_api + aid + "/practice/" + action + "?revision=" + rev).status_code == status
            for action in ("practice/scratch", "practice/later", "bookmark"):
                assert who.post(root_api + aid + "/" + action, json={"bookmark": True}).status_code == status
        print("PASS ownership, role checks, legacy fallback, missing prompt and non-interactive exclusion")

        api = root_api + aid + "/practice/"
        page = root_page + "/" + aid + "/practice"
        def mark(target, flag):
            r = client.post(root_api + target + "/bookmark", json={"bookmark": flag})
            assert r.status_code == 200 and r.json["bookmark"] == flag
        mark(good, True)
        mark(aid, True)
        assert review.list_rows(lin, "bookmark", "practice")["counts"]["bookmark"] == 1
        assert review.list_rows(lin, "bookmark", chapter="L07")["rows"][0]["attempt_id"] == good
        assert review.list_rows(lin, "passed")["counts"]["passed"] == 1
        saved_list = client.get(root_page + "?status=bookmark").text
        assert "PRIVATEREASON" not in saved_list
        for target in (aid, good):
            # Clicking a saved title should never reveal the previous answer.
            row_html = saved_list.split('data-row="' + target + '"', 1)[1].split('</article>', 1)[0]
            assert ("/" + target + "/practice?") in row_html.split('href="', 1)[1].split('"', 1)[0]
            assert ("/" + target + "?") in row_html
        assert client.post(root_api + good + "/bookmark", json=[]).status_code == 400
        mark(good, False)
        assert review.list_rows(lin, "passed")["counts"]["passed"] == 0
        key = row["later_key"]
        data = dict(revision=rev, version=0, key=key, later=True)
        assert client.post(api + "later", json=data).status_code == 200
        assert client.post(api + "later", json=data).status_code == 409
        assert client.post(api + "later", json=dict(data, version=1, later="false")).status_code == 400
        assert client.post(api + "later", json=dict(data, version=1, key="stale")).status_code == 409
        evidence = []
        hidden = review.list_rows(lin, "later", collect=lambda fb: evidence.append(learning.student_row(fb)))
        assert hidden["rows"][0]["status"] == "needs_fix" and hidden["counts"]["open"] == 0
        assert not any(x["attempt_id"] == aid for x in evidence)
        assert not learning.student_plan(evidence, True)["priorities"]
        assert review.list_rows(lin, "bookmark")["counts"]["bookmark"] == 1
        assert review.assessment(aid, lin)["status"] == "needs_fix"
        assert review.list_rows(lin, "all")["counts"]["later"] == 1
        print("PASS voluntary inclusion, removable bookmarks, filters, deferral, unchanged verdict and recommendations")

        draft = dict(revision=rev, version=0, text="PRIVATESCRATCH <b> $x^2$ ")
        for bad in ("", " ", 3, {}, "x" * (review.MAX_SCRATCH+1), "x\x00"):
            assert client.post(api + "scratch", json=dict(draft, text=bad)).status_code == 400
        for invalid in ([], {}, dict(draft, version=True), dict(draft, version=-1)):
            assert client.post(api + "scratch", json=invalid).status_code == 400
        assert client.post(api + "scratch", json=draft).json == dict(ok=True, version=1)
        assert client.post(api + "scratch", json=dict(draft, text="stale")).status_code == 409
        for lang in ("zh", "en"):
            r = client.get(page + "?lang=" + lang)
            assert r.status_code == 200 and "no-store" in r.headers["Cache-Control"]
            assert "Prompt L03-P1" in r.text and "PRIVATE" not in r.text and "rubric-" not in r.text
            assert 'id="restoreScratch"' in r.text
        restored = client.get(api + "scratch?revision=" + rev)
        assert restored.json == dict(ok=True, version=1, text=draft["text"])
        comparison = client.get(api + "compare?revision=" + rev)
        assert set(comparison.json) == {"ok", "text", "solution_html", "anchors"}
        assert "PRIVATESOLUTION" in comparison.text and comparison.json["text"] == r"PRIVATEORIGINAL \(x^2\)"
        assert "⟦x^2⟧" in client.get(root_api + aid).json["original_text"]
        assert r"\(x^2\)" in client.get(root_page + "/" + aid).text
        assert not client.get(root_api + good + "/practice/compare?revision=" + good_rev).json["solution_html"]
        assert client.get(api + "compare?revision=old").status_code == 409
        assert client.post(api + "later", json=dict(data, version=1, later=False)).status_code == 200
        assert review.list_rows(lin)["counts"]["open"] == 1
        def concurrent_save(text):
            return student(1).post(api + "scratch", json=dict(draft, version=1, text=text)).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(concurrent_save, ("Window A", "Window B"))) == [200, 409]
        saved = client.get(api + "scratch?revision=" + rev).json
        assert saved["text"] in ("Window A", "Window B") and saved["version"] == 2
        now_mark = marks.get_mark(lin, aid)
        for k in ("note", "draft_json", "draft_revision_id", "draft_assessment_hash"):
            assert now_mark[k] == prior_mark[k]
        assert official_state() == before
        print("PASS prompt-only response, reveal, private scratchpad, concurrent saves and 16 unchanged official tables")

        def set_aside():
            row = next(r for r in review.list_rows(lin)["rows"] if r["attempt_id"] == aid)
            payload = dict(revision=rev, version=row["later_version"], key=row["later_key"], later=True)
            assert client.post(api + "later", json=payload).status_code == 200
            assert review.list_rows(lin)["counts"]["later"] == 1
        set_aside()
        w.set_interaction_grade(aid, 2.5, grader="fixture")
        assert review.list_rows(lin)["counts"]["later"] == 1
        w.set_item_grade(rev, "answer", "a2", "partial", "", "teacher1")
        assert review.list_rows(lin)["counts"]["open"] == 1
        set_aside()
        w.set_item_grade(rev, "answer", "a2", "wrong", "Changed", "teacher1")
        assert review.list_rows(lin)["counts"]["open"] == 1
        set_aside()
        marks.create_correction_with_job(lin, aid, rev, review.assessment_hash(aid), {}, "fixture",
                                         status="needs_fix", result={})
        assert review.list_rows(lin)["counts"]["open"] == 1
        set_aside()
        again, new_rev = submit(lin, q, "hw", True)
        assert again == aid and rev != new_rev
        assert review.list_rows(lin)["counts"]["later"] == 0
        for action in ("scratch", "compare"):
            assert client.get(api + action + "?revision=" + rev).status_code == 409
        assert client.post(api + "scratch", json=dict(draft, version=2)).status_code == 409
        assert client.post(api + "later", json=data).status_code == 409
        assert client.get(api + "scratch?revision=" + new_rev).json == dict(ok=True, text="", version=0)
        assert marks.practice_state(lin, aid, rev, read_text=True)["scratch"] == saved["text"]
        print("PASS interaction-only update, teacher re-evaluation, new correction, submission and stale tabs")


if __name__ == "__main__":
    main()
