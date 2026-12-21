"""Check learning evidence on a fresh synthetic class. Run with python scripts/check_learning.py."""
from copy import deepcopy
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch


def check_catalog(tasks, rubrics):
    questions = rubrics.load()["questions"]
    for rubric in questions:
        key = rubric["id"].removeprefix("rubric-")
        if key not in tasks.BY_RUBRIC:
            assert key == "TUTOR-TEST2-v1", f"Review the mapping for {key}"
            continue
        targets = tasks.BY_RUBRIC[key]
        assert [i["id"] for i in rubric["answer_items"]] == [f"a{i+1}" for i in range(len(targets))]
        for node, task in targets:
            for en in (True, False):
                description = tasks.describe(node, task, en)
                assert description["topic"] and description["hint"] and description["skill"] in tasks.GOALS
                example = tasks.quick_check(description, en)
                assert example["question"] and example["reason"] and isinstance(example["correct"], bool)
    assert len(tasks.BY_RUBRIC) == len(questions) - 1
    assert set(tasks.HINTS) == {p for targets in tasks.BY_RUBRIC.values() for p in targets}
    print("PASS", len(tasks.BY_RUBRIC), "rubrics,", len(tasks.HINTS), "node/task pairs,", len(tasks.CHECKS), "checks")


def check_teacher_links(client, student_id):
    import course_store
    import learning
    import learning_links
    import library_review
    import learning_tasks as tasks
    import library_store as library
    import rubrics
    import store
    import student_review
    import work_store as w

    own = {"title": "A new problem", "code": "L03-NEW", "manual_anchors": [],
           "answer_items": [{"id": "claim", "label": "Justify the claim", "points": 3,
                             "correct": "General argument", "partial": "Only a specific example"}]}
    qid = store.upsert_question("L03-NEW", "L03", "A new problem", "Prove the proposed projection is closest.",
                                [], solution="Use orthogonality.", design={"library_rubric": own})
    q = store.get(qid)
    frozen = rubrics.frozen(own)
    assert not tasks.bindings(frozen, q)
    route = "/math/teacher/library/item/" + qid
    opt = learning_links.options(q, library.binding(q), None, True)
    assert opt["linked"] == 0 and opt["version"] in client.get(route).text
    form = dict(version=library.fingerprint(q), action="approve", link_version=opt["version"],
                topic_0="orthogonal_projection", action_0="scope")
    for invalid in ({"topic_0": ""}, {"action_0": ""}, {"topic_0": "fake"}, {"action_0": "C6"}):
        assert client.post(route, data=form | invalid).status_code == 422
    with course_store.connection() as db:
        assert not library.current_review(db, q)
    assert client.post(route, data=form).status_code == 302
    aid = library.create_assignment("Evidence links", ["L01"], [qid])
    released = library.released(qid, aid)
    assert tasks.bindings(frozen, released) == {"claim": ("orthogonal_projection", "scope")}
    assert not tasks.bindings(frozen, dict(released, statement="Another problem"))
    assert not tasks.bindings(dict(frozen, title="Changed rubric"), released)
    assert library.binding(q)["hash"] == library.binding(released)["hash"]
    assert client.post(route, data=form | {"action_0": "verify"}).status_code == 422
    with course_store.connection() as db:
        review = library.current_review(db, q)
    updated = learning_links.options(q, library.binding(q), review, True)
    assert updated["linked"] == 1
    cleared = dict(form, link_version=updated["version"], topic_0="", action_0="")
    assert client.post(route, data=cleared).status_code == 302
    new_aid = library.create_assignment("Later release", ["L01"], [qid])
    assert not tasks.bindings(frozen, library.released(qid, new_aid))
    assert tasks.bindings(frozen, library.released(qid, aid)) == {"claim": ("orthogonal_projection", "scope")}
    binding = library.binding(released)
    attempt = w.open_attempt(student_id, aid, qid)["id"]
    rev = w.save_submission(attempt, {}, {}, "Two examples.", {}, [], 0, True, released, frozen,
                            binding["version"], binding["hash"], {}, binding["policy"])
    w.set_item_grade(rev, "answer", "claim", "partial", "An example does not prove it.", "teacher1")
    w.set_interaction_grade(attempt, 2.5, grader="teacher1")
    assert not learning.detail(student_review.assessment(attempt, student_id), True)
    assert library_review.run_one(model=lambda prompt, data: {"checked": [1], "issues": []}) == "graded"
    step = learning.detail(student_review.assessment(attempt, student_id), True)
    assert step["focus"]["teacher_link"] and step["focus"]["task"] == "scope"
    assert step["focus"]["hint"] == tasks.ACTION_HINTS["scope"][1] and not step["check"]
    print("PASS custom rubric, invalid links, stale approval, old vs new release, actual student evidence")


def main():
    root = Path(__file__).resolve().parents[1]
    (root / "work").mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=root / "work", prefix="learning-check-"))
    password = secrets.token_urlsafe()
    os.environ.update(MATH_DATA=str(folder), MATH_DB=str(folder / "learning.db"), MATH_AI="stub",
                      MATH_URL_PREFIX="/math", MATH_HTTPS="0", MATH_LANG="en", MATH_STUDENT_DEMO="1",
                      MATH_GRADING_WORKER="0", MATH_SECRET=secrets.token_urlsafe(),
                      MATH_BOOTSTRAP_TEACHER_PASSWORD=password)
    sys.path.insert(0, str(root / "platform"))
    from app import app
    import course_grades as grades
    import course_store as course
    import grading
    import learning
    import learning_tasks as tasks
    import review_store
    import rubrics
    import store
    import student_review as review
    import work_store as w
    from web_runtime import _preview

    app.testing = True
    app.config["APPLICATION_ROOT"] = "/"
    assert w.DB.resolve() == folder / "learning.db"
    check_catalog(tasks, rubrics)
    fixtures = root / "outputs/dsh/grading-question-sources.json"
    if fixtures.exists():
        sources = json.loads(fixtures.read_text(encoding="utf-8"))
        sample = sources["local"] + sources["deployed"]
        for q in sample:
            reference = rubrics.find_for_question(q)["rubric"]
            assert tasks.bindings(rubrics.frozen(reference), q), q["code"]
        print("PASS historical content matches", len(sample))
    assert _preview({"statement": "Check $x_1$ and $z^2$. What next?"}) == "Check $x_1$ and $z^2$."
    assert _preview({"statement": "$$z=2$$", "anchors": [{"label": "Estimate"}]}) == "Estimate"

    course.roster_import("L01", "00000001,Lin\n00000002,Sam\n00000003,Alex\n00000004,Kay", True)
    course.roster_import("L02", "00000005,Reese", True)
    with course.connection() as db:
        lin, sam, alex, kay, reese = (row[0] for row in db.execute(
            "SELECT student_id FROM course_roster ORDER BY number"))

    # Synthetic stems use actual system rubrics, with test-only fingerprints in memory.
    catalog = deepcopy(rubrics.load())
    questions = {}
    for number, (code, rid) in enumerate([("L03-P1", "L03-P1-v4"), ("L07-P2", "L07-P2-v2")], 1):
        qid = store.upsert_question(code, code[:3], "Step " + code, "Test " + code, [], solution="not-public")
        q = store.get(qid)
        questions[code] = q
        ref = next(r for r in catalog["questions"] if r["id"] == "rubric-" + rid)
        ref["question_fingerprints"] = [next(iter(rubrics.question_fingerprints(q)))]
        store.save_assignment("hw" + str(number), "Homework " + str(number), [(qid, "")], [code[:3]], seq=number)
        course.set_assignment_scope("hw" + str(number), ["L01", "L02"])

    def submit(who, homework, code, decisions, *, seen=False, accepted=True, text="This is the submitted argument."):
        q = questions[code]
        binding = rubrics.find_for_question(q)
        aid = w.open_attempt(who, homework, q["id"])["id"]
        if seen:
            w.log_event(aid, "ASK_AI", {"user_message_id": 24, "round": 1})
            w.log_event(aid, "AI_REPLY", {"message_id": 26, "user_message_id": 24, "model": "fixture"})
            w.log_event(aid, "ASK_AI", {"user_message_id": 27, "round": 2})
            w.log_event(aid, "AI_REPLY", {"message_id": 28, "user_message_id": 27, "model": "fixture"})
            w.log_event(aid, "AI_SEEN", {"message_id": 28})
            for choice in ("unsure", "conflicts"):
                w.log_event(aid, "TUTOR_CHECK_NOTE", {"message_id": 28, "judgment": choice})
        else:
            w.log_event(aid, "AI_REPLY", {"message_id": 8, "stub": True})
            w.log_event(aid, "AI_SEEN", {"message_id": 8})
        frozen = rubrics.frozen(binding["rubric"])
        rev = w.save_submission(aid, {}, {}, text, {}, [], 0, True, q, frozen, binding["version"],
                                binding["hash"], {}, binding["policy"])
        items = [dict(kind="answer", id=row["id"], verdict=verdict, reason="Synthetic feedback",
                      evidence={"quote": text, "source": "text"})
                 for row, verdict in zip(frozen["answer_items"], decisions)]
        w.add_ai_run(aid, rev, "completed", items, 2.5, "", "", "", "fixture", "fixture", accepted=accepted)
        w.set_interaction_grade(aid, 2.5, grader="fixture")
        return aid, rev

    with patch.object(rubrics, "load", return_value=catalog):
        correct = ["correct"] * 3
        attempt, rev = submit(lin, "hw1", "L03-P1", ["correct", "partial", "correct"], seen=True)
        later, _ = submit(lin, "hw2", "L07-P2", correct)
        practice, _ = submit(lin, "", "L03-P1", ["wrong", "partial", "correct"], text="Practice-only sentence.")
        sam_attempt, sam_rev = submit(sam, "hw1", "L03-P1", correct)
        w.set_item_grade(sam_rev, "answer", "a2", "wrong", "Teacher decision", "teacher1")
        submit(alex, "hw1", "L03-P1", ["correct", "missing", "uncertain"])
        rejected, _ = submit(kay, "hw1", "L03-P1", correct, accepted=False)
        submit(reese, "hw1", "L03-P1", correct, text="Second-class-only sentence.")
        w.log_event(attempt, "TUTOR_CHECK_NOTE", {"message_id": 28, "judgment": "supports"})
        rows = []
        review.list_rows(lin, collect=lambda fb: rows.append(learning.student_row(fb)))
        plan = learning.student_plan(rows, True)
        assert len(plan["priorities"]) == 2 and all(p["count"] == 1 for p in plan["priorities"])
        assert next(p for p in plan["priorities"] if p["task"] == "scope")["other"] is None
        formal = [r for r in rows if r["source"] == "assignment"]
        one = learning.student_plan(formal, True)
        assert len(one["priorities"]) == 1 and one["changes"][0]["aid"] == later
        detail = learning.detail(review.assessment(attempt, lin), True)
        assert detail["seen"] and detail["notes"] == ["conflicts"]
        assert not learning.detail(review.assessment(later, lin), True)["seen"]
        assert not learning.detail(review.assessment(rejected, kay), True)
        assert detail["focus"]["point"] == "a2" and detail["check"]["correct"] is False
        assert not review.assessment(attempt, sam)
        final = grading.compute_final(attempt)
        original = w.get_revision(rev)
        assert tasks.observations(dict(original, question_code="OLD"), final)
        assert not tasks.observations(dict(original, question_json="{}"), final)
        assert not tasks.observations(dict(original, id="different-revision"), final)
        assert not tasks.observations(original, dict(final, job_status="running"))
        custom = json.loads(original["rubric_json"])
        custom["answer_items"][0]["correct"] += " teacher edit"
        assert not tasks.observations(original, final, custom)
        bad_quote = deepcopy(final)
        bad_quote["body"]["items"][1]["evidence"]["quote"] = "not in the submission"
        assert not tasks.observations(original, bad_quote)[1]["quote"]
        print("PASS evidence, private practice, duplicate tasks, late or simulated tutor events and rubric mismatch")


        with course.connection(write=True) as db:
            snap = dict(id="child", code="Follow-up", title="A transfer question", points=10,
                        parent_question_id=questions["L03-P1"]["id"], assignment_id="hw1", parent_code="L03-P1")
            db.execute("INSERT INTO course_quizzes VALUES('quiz1','Quiz 1','2026-12-07',?,'',1)", ('["L01"]',))
            db.execute("INSERT INTO course_quiz_items VALUES('quiz1',1,?)", (json.dumps(snap),))
            db.executemany("INSERT INTO course_participants VALUES('quiz','quiz1',?,'L01')", [(lin,), (sam,)])
            db.execute("INSERT INTO course_quiz_marks VALUES('quiz1',?,1,0,'teacher1',2)", (lin,))

        data = grades.records("L01", with_evidence=True)
        report = learning.teacher_report(data, True)
        assert report["submitted"] == 5 and report["used"] == 4
        lead = report["lead"]
        assert lead["point"] == "a2" and lead["judged"] == 2 and lead["gaps"] == 2 and lead["counts"]["missing"] == 1
        override = next(r for r in lead["students"] if r["sid"] == sam)
        assert override["source"] == "teacher" and not override["quote"] and override["verdict"] == "wrong"
        assert [r["aid"] for r in report["notes"]] == [attempt]
        check = report["notes"][0]
        assert (check["turn"], check["message"], check["judgment"]) == (2, 28, "conflicts")
        assert len(report["pairs"]) == 1 and report["pairs"][0]["total"] == 2
        assert report["pairs"][0]["valid"] == 1
        assert not any(token in str(report) for token in (reese, practice, "Practice-only", "Second-class-only"))
        topic = learning.teacher_report(data, False, by_topic=True)["lead"]
        assert topic["key"] == topic["node"] and topic["ref"] == lead["ref"]
        order = [a["id"] for a in report["assignments"]]
        assert report["timeline"] and order.index("hw1") < order.index("hw2")
        assert report["pairs"][0]["pair"]["parent_possible"] == 3
        assert grades.records.__wrapped__("L01", with_evidence=True) == data
        assert grades.records("L01")["totals"] == data["totals"]
        assert review.list_rows(lin) == review.list_rows.__wrapped__(lin)
        try:
            with w.grade_snapshot(), w.grade_snapshot():
                assert w._grade_db.get().execute("PRAGMA query_only").fetchone()[0] == 1
                raise ValueError("Test reset")
        except ValueError as exc:
            assert str(exc) == "Test reset"
        assert w._grade_db.get() is None
        print("PASS teacher counts, missing, teacher override, zero vs absent, class filters and snapshot parity")

        student, teacher = app.test_client(), app.test_client()
        url = "/math/teacher/scores/evidence?class=L01"
        assert student.get(url).status_code in (302, 403, 404)
        assert student.post("/math/login/student", data={"student_id": "L01-00000001"}).status_code == 302
        assert student.get(url).status_code in (302, 403, 404)
        for prefix in ("/math/student/review/", "/math/api/student/review/"):
            assert student.get(prefix + sam_attempt).status_code in (403, 404)
            assert student.get(prefix + attempt).status_code == 200
        for path in ("/math/api/student/review/" + attempt, f"/math/api/attempts/{attempt}/feedback"):
            response = student.get(path)
            assert response.status_code == 200
            assert not any(b in response.data for b in (b"observations", b"rubric_json", b"question_fingerprints"))
            # Existing policy shows a reference solution only on the submitted review detail.
            assert ("not-public" in response.text) == path.startswith("/math/api/student/review/")
        assert teacher.post("/math/login/teacher", data={"username": "teacher1", "password": password}).status_code == 302
        assert teacher.get(url + "&student=" + reese).status_code == 404
        for query in ("&row=scope&column=hw1", "&by=topic", "&student=" + lin):
            page = teacher.get(url + query)
            assert page.status_code == 200 and b"criterion-a2" in page.data
            assert not any(s in page.text for s in (reese, practice, "Practice-only", "Second-class-only"))
        assert teacher.post("/math/teacher/language", json={"language": "zh"}).status_code == 204
        assert "复核这一项" in teacher.get(url + "&by=topic").text
        print("PASS teacher and student access, data minimisation, language and mounted routes")

        check_teacher_links(teacher, lin)
        before = review.assessment(attempt, lin)
        review_store.create_correction_with_job(lin, attempt, rev, before["assessment_hash"], {}, "checked",
                                                status="passed", result={})
        after = review.assessment(attempt, lin)
        assert not learning.detail(after, True)["focus"]
        assert learning.student_plan([learning.student_row(after)], True)["changes"][0]["prior"] is None
        assert review.assessment(practice, lin)["status"] == "needs_fix"
        w.set_item_grade(rev, "answer", "a2", "wrong", "Updated decision", "teacher1")
        revised = review.assessment(attempt, lin)
        assert not revised.get("current_correction") and learning.detail(revised, True)["focus"]["source"] == "teacher"
        assert revised["issues"][0]["reason"] == "Updated decision" and not revised["issues"][0]["evidence"]["quote"]
        w.set_item_grade(rev, "answer", "a2", "partial", "", "teacher1")
        revised = review.assessment(attempt, lin)
        assert revised["issues"][0]["reason"] != "Synthetic feedback" and not revised["issues"][0]["evidence"]["quote"]
        assert revised["assessment_hash"] == before["assessment_hash"]  # Preserve the historical hash input.
        w.set_item_grade(rev, "answer", "a2", "wrong", "Updated decision", "teacher1")
        revised = review.assessment(attempt, lin)
        w.set_teacher_review(w.get_submission(later)["revision_id"], "partial", "Total only", 1.5, "teacher1")
        assert not learning.detail(review.assessment(later, lin), True)
        with course.connection(write=True) as db:
            db.execute("INSERT INTO library_managed_assignments VALUES('hw1')")
            position = db.execute("SELECT position FROM assignment_items WHERE assignment_id='hw1'").fetchone()[0]
            db.execute("INSERT INTO library_assessment_reviews VALUES('hw1',?,'ref','disputed',0,'[]','{}',2)", (lin,))
        assert not learning.detail(revised, True)
        with course.connection(write=True) as db:
            db.execute("UPDATE library_assessment_reviews SET status='graded'")
        assert learning.detail(revised, True)["focus"]
        with course.connection(write=True) as db:
            db.execute("UPDATE library_assessment_reviews SET result=?",
                       (json.dumps({"decisions": {str(position): {"score": 4}}}),))
        assert not learning.detail(revised, True)
        print("PASS correction, regrading, total-only overrides and whole-paper disputes")


if __name__ == "__main__":
    main()
