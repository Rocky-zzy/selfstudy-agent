# -*- coding: utf-8 -*-
"""AI 批改 v5 的隔离测试（不导入 app，不发付费模型请求）。

运行：python platform/test_grading_v5.py
测试目录固定在 workspace 的 outputs/dsh 下（DSH 沙箱无法在系统临时目录建库），
结束后删除；不触碰 data/ 正式或调试库。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
TEST_DIR = ROOT / "outputs" / "dsh" / ("grading-test-" + uuid.uuid4().hex[:8])
os.makedirs(TEST_DIR, exist_ok=True)
os.environ["MATH_DATA"] = str(TEST_DIR)
os.environ["MATH_DB"] = str(TEST_DIR / "question_bank.db")
os.environ["MATH_RUBRIC_PATH"] = str(TEST_DIR / "rubrics.json")
os.environ["MATH_GRADING_WORKER"] = "0"
os.environ["MATH_BOOTSTRAP_TEACHER_PASSWORD"] = "grading-fixture-password"
os.environ["MATH_GRADING_MAX_ATTEMPTS"] = "2"
sys.path.insert(0, str(ROOT / "platform"))

import ai_helper          # noqa: E402
import ai_review          # noqa: E402
import grading            # noqa: E402
import grading_queue      # noqa: E402
import rubrics            # noqa: E402
import store              # noqa: E402
import work_store         # noqa: E402

QID = ""
QID2 = ""
RUBRIC = {}
AID = ""
STU = ""
TEXT = "由 f(x)=0 得 x=(1-2s-3t,s,t)，可取 s=t=0。零向量不在原像，因此不是子空间。"
ANCHORS = {"k1": "限制行空间可唯一恢复，例如加两条独立相容约束。"}


def _write_rubric(q: dict) -> None:
    fp = sorted(rubrics.question_fingerprints(q, rubrics.DEFAULT_FINGERPRINT_FIELDS))[0]
    data = {
        "version": "test-rubric-v1",
        "fingerprint_fields": list(rubrics.DEFAULT_FINGERPRINT_FIELDS),
        "policy": {"partial_ratio": 0.5,
                   "instructions": ["只看题面、标准解答和交付要求；不因学生答案改 rubric。"]},
        "questions": [{
            "id": "rubric-test-1", "code": q["code"], "title": q["title"],
            "question_fingerprints": [fp],
            "answer_items": [
                {"id": "a1", "label": "一般形式", "points": 1.5,
                 "correct": "给出 x0+ker(W)。", "partial": "知道核方向但不完整。"},
                {"id": "a2", "label": "子空间依据", "points": 1.5,
                 "correct": "指出零向量不在原像。", "partial": "结论对但依据不全。"},
            ],
            "manual_anchors": [
                {"key": "k1", "correct": "给出有效唯一恢复方案。",
                 "partial": "方案方向对但约束不足。"},
            ],
        }],
    }
    (TEST_DIR / "rubrics.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def setUpModule():
    global QID, QID2, RUBRIC, AID, STU
    store.init()
    work_store.init()
    QID = store.create(chapter="L01", title="Test fixed rubric", statement="Test statement",
                       requirements=["r1"], solution="Test solution",
                       anchors=[{"key": "k1", "label": "恢复方案", "type": "text"}],
                       checks=[], code="TST-P1", status="active")
    q = store.get(QID)
    _write_rubric(q)
    RUBRIC = rubrics.load(force=True)
    # 同 code 但内容不同：不能套旧 rubric
    QID2 = store.create(chapter="L01", title="Test fixed rubric changed",
                        statement="Changed statement", requirements=["r1"],
                        solution="Changed solution", anchors=[], checks=[],
                        code="TST-P1", status="active")
    STU = work_store.ensure_student("90000001")["id"]


def tearDownModule():
    try:
        shutil.rmtree(TEST_DIR, ignore_errors=True)
    except Exception:
        pass


def new_attempt():
    sid = work_store.ensure_student("9%07d" % (int(time.time() * 1000) % 10_000_000 + randomish()))["id"]
    a = work_store.open_attempt(sid, "asg-test", QID)
    return a["id"]


_counter = 0


def randomish() -> int:
    global _counter
    _counter += 1
    return _counter


def submit(aid: str, text: str = TEXT, anchors: dict | None = None,
           qid: str = "", verdict: dict | None = None, checks: dict | None = None,
           policy: dict | None = None):
    q = store.get(qid or QID)
    b = rubrics.find_for_question(q)
    rubric = rubrics.frozen(b["rubric"]) if b.get("ok") else {}
    rev = work_store.save_submission(
        aid, {"blocks": [{"t": "p", "kids": [{"s": text}]}]},
        anchors if anchors is not None else dict(ANCHORS), text,
        verdict if verdict is not None else {"k1": {"ok": None, "detail": "语义判定"}},
        [], 0, lock=False, question=q, rubric=rubric,
        rubric_version=(b.get("version") or "") if b.get("ok") else "",
        rubric_hash=(b.get("hash") or "") if b.get("ok") else "",
        checks=checks or {}, policy=policy if policy is not None else
        ((b.get("policy") or {}) if b.get("ok") else {}))
    return rev


def body_items(a1="correct", a2="correct"):
    return [
        {"kind": "answer", "id": "a1", "verdict": a1,
         "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"},
         "reason": "给出两自由参数的一般形式，符合这一项。"},
        {"kind": "answer", "id": "a2", "verdict": a2,
         "evidence": {"source": "text", "quote": "零向量不在原像"},
         "reason": "点明零向量条件，依据完整。"},
    ]


def manual_item(verdict="correct"):
    return {"kind": "manual", "id": "k1", "verdict": verdict,
            "evidence": {"source": "anchor:k1", "quote": "限制行空间"},
            "reason": "锚点给出了有效恢复方案。"}


def add_run(rev: str, items=None, status="completed", aid: str = ""):
    a = aid or work_store.get_revision(rev)["attempt_id"]
    items = items if items is not None else body_items() + [manual_item()]
    work_store.add_ai_run(a, rev, status, items, 3.0, "完成。", "{}", "",
                          "stub", "test", "test-rubric-v1", "h")
    return items


def set_interaction(aid: str, pts=3.0):
    work_store.set_interaction_grade(aid, pts, "ok", [], "teacher")


class RubricValidationTest(unittest.TestCase):
    def test_fixed_items_and_sum(self):
        self.assertEqual(RUBRIC["version"], "test-rubric-v1")

        def bad(mutator):
            d = json.loads(json.dumps(RUBRIC))
            mutator(d["questions"][0])
            with self.assertRaises(rubrics.RubricError):
                rubrics.validate(d)

        bad(lambda r: r["answer_items"][1].__setitem__("id", "a1"))
        bad(lambda r: r["answer_items"][1].__setitem__("points", 1.0))  # 合计 2.5
        bad(lambda r: r["answer_items"].append(dict(r["answer_items"][0], id="a3")))
        bad(lambda r: r["answer_items"][0].__setitem__("correct", ""))

    def test_missing_and_extra_ids(self):
        r = rubrics.frozen(RUBRIC["questions"][0])
        missing = {"summary": "", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "一般形式正确。"}]}
        got = grading.validate_ai_payload(missing, r, TEXT, ANCHORS)
        self.assertEqual(got["status"], "needs_review")
        self.assertTrue(any(x["id"] == "a2" and x["verdict"] == "uncertain" for x in got["items"]))
        extra = {"summary": "", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "一般形式正确。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据完整。"},
            {"id": "zzz", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x"}, "reason": "多余项。"},
            {"kind": "manual", "id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效。"}]}
        got2 = grading.validate_ai_payload(extra, r, TEXT, ANCHORS)
        self.assertEqual(got2["status"], "needs_review")
        self.assertTrue(all(x["verdict"] == "uncertain" for x in got2["items"]))
        dup = {"summary": "", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "重复项。"},
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "重复项。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据完整。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效。"}]}
        got3 = grading.validate_ai_payload(dup, r, TEXT, ANCHORS)
        self.assertEqual(got3["status"], "needs_review")
        self.assertTrue(all(x["verdict"] == "uncertain" for x in got3["items"]))


class EvidenceTest(unittest.TestCase):
    def _run_model(self, payload, text=TEXT, anchors=None):
        content = json.dumps(payload, ensure_ascii=False)
        resp = {"choices": [{"message": {"content": content}}], "model": "stub"}
        with patch.object(ai_helper, "_key", return_value="test"), \
                patch.object(ai_helper, "_post", return_value=resp):
            return ai_review.review(store.get(QID), text, anchors or dict(ANCHORS),
                                    {"k1": {"ok": None}}, rubrics.frozen(RUBRIC["questions"][0]),
                                    RUBRIC["policy"])

    def test_policy_and_equiv_instructions_reach_prompt(self):
        q = store.get(QID)
        ctx = ai_review._context(q, TEXT, ANCHORS, {}, rubrics.frozen(RUBRIC["questions"][0]),
                                 RUBRIC["policy"])
        self.assertIn("评分政策", ctx)
        self.assertIn("不因学生答案改 rubric", ctx)
        self.assertIn("等价", ai_review.SYSTEM)
        self.assertIn("自选参数", ai_review.SYSTEM)

    def test_initial_and_correction_send_complete_frozen_student_evidence(self):
        q = store.get(QID)
        q.update(delivery="四位小数或分数均可",
                 anchors=[{"key": "other"}, *q["anchors"]])
        rubric = {"manual_anchors": [{"key": "k1", "correct": "给出有效方案"}]}
        anchors = {"other": "x" * 2300, "k1": "学生给出的完整恢复方案"}
        payload = {"items": [{"id": "k1", "verdict": "correct",
                             "evidence": {"source": "anchor:k1", "quote": anchors["k1"]}}]}
        response = {"choices": [{"message": {"content": json.dumps(payload)}}]}
        with patch.object(ai_helper, "_key", return_value="test"), \
                patch.object(ai_helper, "_post", return_value=response) as post:
            initial = ai_review.review(q, TEXT, anchors, {}, rubric)
            corrected = ai_review.review_correction(q, TEXT, "补充说明", anchors, {}, rubric)
            for call in post.call_args_list:
                context = call.args[0]["messages"][1]["content"]
                self.assertIn("【公开交付要求】\n四位小数或分数均可", context)
                self.assertIn("【教师评分依据】\n1. r1", context)
                self.assertIn(anchors["k1"], context)
            self.assertEqual(initial["status"], "completed")
            self.assertEqual(corrected["status"], "completed")
            anchors["k1"] = "x" * ai_review.MAX_CONTEXT_CHARS
            post.reset_mock()
            self.assertEqual(ai_review.review(q, TEXT, anchors, {}, rubric)["status"], "needs_review")
            self.assertEqual(ai_review.review_correction(q, TEXT, "补充说明", anchors, {},
                                                         rubric)["status"], "needs_review")
            post.assert_not_called()

    def test_missing_manual_anchor_requires_empty_value(self):
        rubric = {"manual_anchors": [{"key": "k1"}]}
        payload = {"items": [{"id": "k1", "verdict": "missing", "evidence": {}}]}
        blank = grading.validate_ai_payload(payload, rubric, "", {})
        filled = grading.validate_ai_payload(payload, rubric, "", ANCHORS)
        self.assertEqual(blank["status"], "completed")
        self.assertEqual(blank["items"][0]["verdict"], "missing")
        self.assertEqual(filled["status"], "needs_review")
        self.assertEqual(filled["items"][0]["verdict"], "uncertain")

    def test_hallucinated_quote(self):
        payload = {"summary": "测试", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "这句话不在学生原文里"}, "reason": "证据引用幻觉。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据完整。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效方案。"}]}
        res = self._run_model(payload)
        self.assertEqual(res["status"], "needs_review")
        self.assertEqual(next(x for x in res["items"] if x["id"] == "a1")["verdict"], "uncertain")
        self.assertLess(res["body_score"] or 0, 3.0)

    def test_body_item_cannot_cite_anchor(self):
        payload = {"summary": "", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "拿锚点反推论证。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据完整。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效方案。"}]}
        res = self._run_model(payload)
        self.assertEqual(res["status"], "needs_review")
        self.assertEqual(next(x for x in res["items"] if x["id"] == "a1")["verdict"], "uncertain")

    def test_model_score_field_rejected(self):
        payload = {"summary": "", "items": [
            {"id": "a1", "verdict": "correct", "score": 1.5,
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "自定分值。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据完整。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效方案。"}]}
        res = self._run_model(payload)
        self.assertEqual(res["status"], "needs_review")
        self.assertTrue(all(x["verdict"] == "uncertain" for x in res["items"]))


class CanonicalFinalTest(unittest.TestCase):
    def test_manual_correct_wrong_partial_uncertain(self):
        cases = [("correct", 10.0, 4.0, "completed"),
                 ("wrong", 6.0, 0.0, "completed"),
                 ("partial", 8.0, 2.0, "completed"),
                 ("uncertain", None, 0.0, "needs_review")]
        for verdict, total, anchor, status in cases:
            with self.subTest(verdict=verdict):
                aid = new_attempt()
                rev = submit(aid)
                add_run(rev, body_items() + [manual_item(verdict)], aid=aid)
                set_interaction(aid)
                fin = grading.compute_final(aid)
                self.assertEqual(fin["total"], total)
                self.assertEqual(fin["anchor"]["known"], anchor)
                self.assertEqual(fin["status"], status)
                self.assertEqual(fin["complete"], total is not None)

    def test_weights_program_computed_and_teacher_override(self):
        aid = new_attempt()
        rev = submit(aid)
        add_run(rev, body_items("partial", "wrong") + [manual_item("correct")], aid=aid)
        set_interaction(aid, 0)
        fin = grading.compute_final(aid)
        self.assertEqual(fin["body"]["known"], 0.8)  # 1.5*0.5 + 0
        self.assertEqual(fin["total"], 4.8)
        work_store.set_item_grade(rev, "answer", "a2", "correct", "教师改判", "teacher")
        fin2 = grading.compute_final(aid)
        self.assertEqual(fin2["body"]["known"], 2.2)
        self.assertEqual(fin2["total"], 6.2)

    def test_teacher_overall_answer_closes_failed_job(self):
        aid = new_attempt()
        rev = submit(aid)
        grading_queue.enqueue(aid, rev)
        claimed = grading_queue.claim_next("verify-wide")
        grading_queue.finish(claimed, "failed", "network failure", retry=False)
        work_store.set_answer_review(aid, "ok", "Teacher overall", 3, "reviewer",
                                     expected_revision_id=rev)
        work_store.set_item_grade(rev, "manual", "k1", "correct", "Teacher resolved",
                                  "reviewer")
        work_store.set_interaction_grade(aid, 3, "", [], "reviewer",
                                         expected_revision_id=rev)
        fin = grading.compute_final(aid)
        self.assertTrue(fin["complete"])
        self.assertEqual(fin["total"], 10.0)
        self.assertEqual(fin["status"], "completed")
        self.assertTrue(fin["body"].get("teacher_overall"))
        self.assertEqual(fin["body"]["items"], [])

    def test_old_interaction_does_not_revive_after_resubmit(self):
        aid = new_attempt()
        rev1 = submit(aid)
        work_store.set_interaction_grade(aid, 2, "旧交互", [], "teacher",
                                         expected_revision_id=rev1)
        rev2 = submit(aid, text="第二次")
        self.assertFalse(grading.compute_final(aid)["interaction"]["complete"])
        work_store.set_answer_review(aid, "partial", "整份复核", 2, "teacher",
                                     expected_revision_id=rev2)
        fin = grading.compute_final(aid)
        self.assertFalse(fin["interaction"]["complete"])
        self.assertIsNone(fin["interaction"]["points"])
        with self.assertRaises(work_store.RevisionConflict):
            work_store.set_interaction_grade(aid, 3, "旧tab", [], "teacher",
                                             expected_revision_id=rev1)

    def test_teacher_can_close_ai_needs_review_with_only_uncertain_override(self):
        aid = new_attempt()
        rev = submit(aid)
        items = body_items("uncertain", "correct") + [manual_item()]
        add_run(rev, items, status="needs_review", aid=aid)
        set_interaction(aid)
        self.assertFalse(grading.compute_final(aid)["complete"])
        work_store.set_item_grade(rev, "answer", "a1", "correct", "教师补齐", "teacher")
        fin = grading.compute_final(aid)
        self.assertTrue(fin["complete"])
        self.assertEqual(fin["total"], 10.0)

    def test_teacher_all_can_close_failed_ai(self):
        aid = new_attempt()
        rev = submit(aid)
        add_run(rev, [], status="failed", aid=aid)
        set_interaction(aid)
        for i, v in (("a1", "correct"), ("a2", "correct")):
            work_store.set_item_grade(rev, "answer", i, v, "人工裁决", "teacher")
        work_store.set_item_grade(rev, "manual", "k1", "correct", "人工裁决", "teacher")
        fin = grading.compute_final(aid)
        self.assertTrue(fin["complete"])
        self.assertEqual(fin["total"], 10.0)

    def test_structural_invalid_all_uncertain_requires_all_teacher(self):
        aid = new_attempt()
        rev = submit(aid)
        items = [
            {"kind": "answer", "id": "a1", "verdict": "uncertain", "evidence": {}, "reason": "结构非法"},
            {"kind": "answer", "id": "a2", "verdict": "uncertain", "evidence": {}, "reason": "结构非法"},
            {"kind": "manual", "id": "k1", "verdict": "uncertain", "evidence": {}, "reason": "结构非法"},
        ]
        add_run(rev, items, status="needs_review", aid=aid)
        set_interaction(aid)
        work_store.set_item_grade(rev, "answer", "a1", "correct", "修一项", "teacher")
        self.assertFalse(grading.compute_final(aid)["complete"])
        work_store.set_item_grade(rev, "answer", "a2", "correct", "修二项", "teacher")
        work_store.set_item_grade(rev, "manual", "k1", "correct", "修三项", "teacher")
        self.assertTrue(grading.compute_final(aid)["complete"])

    def test_frozen_policy_used_after_global_change(self):
        aid = new_attempt()
        rev = submit(aid, policy={"partial_ratio": 0.25})
        add_run(rev, body_items("partial", "correct") + [manual_item()], aid=aid)
        set_interaction(aid)
        fin = grading.compute_final(aid)
        # 1.5*0.25 + 1.5 = 1.875 -> 1.9；不能用当前全局 0.5。
        self.assertEqual(fin["body"]["known"], 1.9)
        self.assertEqual(fin["total"], 8.9)

    def test_pending_not_zero_and_same_canonical(self):
        aid = new_attempt()
        rev = submit(aid, verdict={"k1": {"ok": True, "detail": "机器对"}})
        set_interaction(aid)
        fin = grading.compute_final(aid, include_items=True)
        self.assertIsNone(fin["total"])
        self.assertEqual(fin["known"], 7.0)  # 锚点 4 + 交互 3，正文未完成
        self.assertEqual(fin["status"], "pending")
        fin2 = grading.compute_final(aid, include_items=False)
        self.assertEqual((fin["known"], fin["total"], fin["complete"]),
                         (fin2["known"], fin2["total"], fin2["complete"]))

    def test_no_rubric_mismatch(self):
        aid = new_attempt()
        q2 = store.get(QID2)
        rev = submit(aid, qid=QID2, text="changed", anchors={})
        self.assertEqual(work_store.get_revision(rev)["rubric_json"], "{}")
        fin = grading.compute_final(aid, q2)
        self.assertIn("rubric_version_mismatch", fin["reasons"])
        self.assertEqual(fin["status"], "needs_review")
        self.assertFalse(fin["complete"])


class ModelFailureTest(unittest.TestCase):
    def test_timeout_invalid_empty_and_overlong(self):
        r = rubrics.frozen(RUBRIC["questions"][0])
        q = store.get(QID)
        for exc in (TimeoutError("timeout"),):
            with patch.object(ai_helper, "_key", return_value="test"), \
                    patch.object(ai_helper, "_post", side_effect=exc):
                res = ai_review.review(q, TEXT, ANCHORS, {}, r, RUBRIC["policy"])
                self.assertEqual(res["status"], "failed")
                self.assertIsNone(res["body_score"])
        for content in ("不是 JSON", "", "```json\n{}\n```"):
            resp = {"choices": [{"message": {"content": content}}], "model": "stub"}
            with patch.object(ai_helper, "_key", return_value="test"), \
                    patch.object(ai_helper, "_post", return_value=resp):
                res = ai_review.review(q, TEXT, ANCHORS, {}, r, RUBRIC["policy"])
                self.assertEqual(res["status"], "failed")
        with patch.object(ai_helper, "_key", return_value="test"), \
                patch.object(ai_helper, "_post") as post:
            res = ai_review.review(q, "x" * (ai_review.MAX_TEXT_CHARS + 1), ANCHORS, {}, r,
                                   RUBRIC["policy"])
            self.assertEqual(res["status"], "needs_review")
            post.assert_not_called()

    def test_no_key_is_failed(self):
        with patch.object(ai_helper, "_key", return_value=""):
            res = ai_review.review(store.get(QID), TEXT, ANCHORS, {}, rubrics.frozen(RUBRIC["questions"][0]))
            self.assertEqual(res["status"], "failed")


class QueueTest(unittest.TestCase):
    def setUp(self):
        c = work_store.conn()
        c.execute("DELETE FROM grading_jobs")
        c.commit()
        c.close()

    def _success_fn(self):
        def fn(q, text, anchors, mech, rubric, policy):
            return {"status": "completed", "items": body_items() + [manual_item()],
                    "summary": "完成。", "raw": "{}", "error": "", "model": "stub",
                    "prompt_version": "test"}
        return fn

    def test_retry_then_batch_backfill(self):
        aid = new_attempt()
        rev = submit(aid)
        set_interaction(aid)
        job = grading_queue.enqueue(aid, rev)
        self.assertTrue(job["id"])

        def fail(*a, **k):
            raise TimeoutError("boom")

        out = grading_queue.run_once(fail)
        self.assertIn(out["failed"], (1,))
        j = work_store.latest_job_for_revision(rev)
        self.assertEqual(j["status"], "failed")
        self.assertEqual(j["attempts"], 2)
        fin = grading.compute_final(aid)
        self.assertEqual(fin["status"], "failed")
        self.assertIsNone(fin["total"])

        grading_queue.enqueue(aid, rev, force=True)
        out2 = grading_queue.run_once(self._success_fn())
        self.assertIn(out2["completed"], (1,))
        fin2 = grading.compute_final(aid)
        self.assertTrue(fin2["complete"])
        self.assertEqual(fin2["total"], 10.0)

    def test_queue_with_real_ai_parser_stub(self):
        aid = new_attempt()
        rev = submit(aid, text="x=(1-2s-3t,s,t)，零向量不在原像。")
        set_interaction(aid)
        grading_queue.enqueue(aid, rev)
        payload = {"summary": "按固定项完成。", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"},
             "reason": "给出一般形式，证据在正文中。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"},
             "reason": "点明零向量，依据完整。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"},
             "reason": "锚点给出有效恢复方案。"}]}
        resp = {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "model": "stub"}
        with patch.object(ai_helper, "_key", return_value="test"), \
                patch.object(ai_helper, "_post", return_value=resp):
            out = grading_queue.run_once()
        self.assertEqual(out["completed"], 1)
        fin = grading.compute_final(aid)
        self.assertTrue(fin["complete"])
        self.assertEqual(fin["total"], 10.0)

    def test_job_uses_frozen_question_and_accepts_run_atomically(self):
        aid = new_attempt()
        rev = submit(aid, text="冻结文本")
        grading_queue.enqueue(aid, rev)
        job = grading_queue.claim_next("w-frozen", lease_seconds=30)
        seen = {}

        def fn(q, text, anchors, mech, rubric, policy):
            seen["statement"] = q.get("statement")
            seen["text"] = text
            return {"status": "completed", "items": body_items() + [manual_item()],
                    "summary": "ok", "raw": "{}", "error": "", "model": "stub",
                    "prompt_version": "test"}

        with patch.object(store, "get", side_effect=AssertionError("store.get used")):
            out = grading_queue.process_job(job, fn)
        self.assertEqual(out, "completed")
        self.assertEqual(seen["statement"], "Test statement")
        self.assertIsNotNone(work_store.latest_ai_run(rev))
        self.assertEqual(work_store.latest_ai_run(rev)["accepted"], 1)

    def test_pending_rerun_blocks_old_completed_items(self):
        aid = new_attempt()
        rev = submit(aid)
        add_run(rev, body_items() + [manual_item()], aid=aid)
        set_interaction(aid)
        self.assertTrue(grading.compute_final(aid)["complete"])
        grading_queue.enqueue(aid, rev, force=True)
        fin = grading.compute_final(aid)
        self.assertFalse(fin["complete"])
        self.assertIsNone(fin["total"])
        self.assertEqual(fin["status"], "pending")

    def test_unknown_items_via_queue_stay_needs_review(self):
        aid = new_attempt()
        rev = submit(aid, text="x=(1-2s-3t,s,t)，零向量不在原像。")
        set_interaction(aid)
        payload = {"summary": "ok", "items": [
            {"id": "a1", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x=(1-2s-3t,s,t)"}, "reason": "一般形式。"},
            {"id": "a2", "verdict": "correct",
             "evidence": {"source": "text", "quote": "零向量不在原像"}, "reason": "依据。"},
            {"id": "zzz", "verdict": "correct",
             "evidence": {"source": "text", "quote": "x"}, "reason": "多余。"},
            {"id": "k1", "verdict": "correct",
             "evidence": {"source": "anchor:k1", "quote": "限制行空间"}, "reason": "有效。"}]}
        resp = {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}],
                "model": "stub"}
        grading_queue.enqueue(aid, rev)
        with patch.object(ai_helper, "_key", return_value="test"), \
                patch.object(ai_helper, "_post", return_value=resp):
            grading_queue.run_once()
        fin = grading.compute_final(aid)
        self.assertFalse(fin["complete"])
        self.assertEqual(fin["status"], "needs_review")

    def test_worker_fork_reset_clears_dead_started_state(self):
        self.assertGreater(grading_queue.LEASE_SECONDS, ai_review.REVIEW_TIMEOUT)
        old_pid = grading_queue._pid
        try:
            grading_queue._started = True
            grading_queue._pid = -1
            grading_queue._reset_after_fork()
            self.assertFalse(grading_queue._started)
            self.assertEqual(grading_queue._pid, os.getpid())
        finally:
            grading_queue._started = False
            grading_queue._pid = old_pid

    def test_claim_lease_and_restart(self):
        aid = new_attempt()
        rev = submit(aid)
        grading_queue.enqueue(aid, rev)
        a = grading_queue.claim_next("w1", lease_seconds=30)
        self.assertTrue(a)
        self.assertIsNone(grading_queue.claim_next("w2", lease_seconds=30))
        # 模拟进程崩溃：lease 过期后另一个 worker 可恢复
        c = work_store.conn()
        c.execute("UPDATE grading_jobs SET lease_until=0 WHERE id=?", (a["id"],))
        c.commit()
        c.close()
        b = grading_queue.claim_next("w2", lease_seconds=30)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(b["attempts"], 2)

    def test_stale_old_revision_cannot_overwrite(self):
        aid = new_attempt()
        rev1 = submit(aid)
        grading_queue.enqueue(aid, rev1)
        a = grading_queue.claim_next("w1", lease_seconds=30)
        rev2 = submit(aid, text="第二次提交")
        self.assertNotEqual(rev1, rev2)
        out = grading_queue.finish(a, "completed")
        self.assertEqual(out, "stale")
        self.assertEqual(work_store.latest_job_for_revision(rev1)["status"], "stale")
        self.assertIsNone(work_store.latest_ai_run(rev1))
        fin = grading.compute_final(aid)
        self.assertEqual(fin["revision_id"], rev2)
        self.assertNotEqual(fin["status"], "completed")

    def test_resubmit_invalidates_old_teacher_and_rerun_confirmation(self):
        aid = new_attempt()
        rev1 = submit(aid)
        add_run(rev1, body_items() + [manual_item()], aid=aid)
        set_interaction(aid)
        work_store.set_item_grade(rev1, "answer", "a2", "wrong", "旧改判", "teacher")
        work_store.set_answer_review(aid, "ok", "判得准", None, "teacher")
        self.assertEqual(grading.compute_final(aid)["total"], 8.5)
        rev2 = submit(aid, text="重交")
        fin = grading.compute_final(aid)
        self.assertEqual(fin["revision_id"], rev2)
        self.assertEqual(fin["body"]["known"], 0.0)
        self.assertFalse(fin["interaction"]["complete"])
        self.assertIsNone(fin["total"])
        self.assertEqual(fin["review_status"], "")
        grading_queue.enqueue(aid, rev2, force=True)
        self.assertEqual((work_store.get_teacher_review(rev2) or {}).get("status", ""), "")


class TeacherApiBoundaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        A.app.config.update(TESTING=True)
        cls.client = A.app.test_client()
        cls.client.post("/login/teacher", data={"username": "teacher1",
                          "password": "grading-fixture-password"})
        cls.aid = new_attempt()
        cls.rev = submit(cls.aid)
        add_run(cls.rev, body_items() + [manual_item()], aid=cls.aid)
        set_interaction(cls.aid)

    def test_old_tab_revision_rejected_and_nan_rejected(self):
        r = self.client.post("/api/teacher/attempts/%s/item_grade" % self.aid,
                             json={"kind": "answer", "item_id": "a1", "verdict": "correct",
                                   "revision_id": "rev_old"})
        self.assertEqual(r.status_code, 409)
        r = self.client.post("/api/teacher/attempts/%s/answer_review" % self.aid,
                             json={"status": "ok", "revision_id": "rev_old"})
        self.assertEqual(r.status_code, 409)
        r = self.client.post("/api/teacher/attempts/%s/interaction" % self.aid,
                             json={"points": "NaN", "revision_id": self.rev})
        self.assertEqual(r.status_code, 400)
        r = self.client.post("/api/teacher/attempts/%s/interaction" % self.aid,
                             json={"points": 0, "revision_id": self.rev})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["points"], 0)
        r = self.client.post("/api/teacher/attempts/%s/answer_review" % self.aid,
                             json={"status": "partial", "answer_points": 0,
                                   "revision_id": self.rev})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.get_json()["grading"]["body"] or {}).get("known"), 0.0)

    def test_body_points_scale_including_zero(self):
        r = rubrics.frozen(RUBRIC["questions"][0])
        items = body_items() + [manual_item()]
        b5 = grading.body_from_items(r, items, RUBRIC["policy"], 5)
        self.assertEqual((b5["known"], b5["max"]), (5.0, 5.0))
        b0 = grading.body_from_items(r, items, RUBRIC["policy"], 0)
        self.assertEqual((b0["known"], b0["max"]), (0.0, 0.0))

    def test_batch_does_not_rerun_completed_ai_for_interaction_pending(self):
        store.save_assignment("asg-batch-test", "Batch test", [(QID, "l01")],
                              chapters=["L01"])
        sid = work_store.ensure_student("90000888")["id"]
        aid = work_store.open_attempt(sid, "asg-batch-test", QID)["id"]
        rev = submit(aid)
        add_run(rev, body_items() + [manual_item()], aid=aid)
        r = self.client.post("/api/teacher/assignments/asg-batch-test/review_missing")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["queued"], 0)


class ViewConsistencyTest(unittest.TestCase):
    """详情 / 列表 / CSV 都读同一个 canonical final。环境仍是隔离 DB。"""

    @classmethod
    def setUpClass(cls):
        import app as A  # 隔离 env 已设；app 不会碰本地 data/
        A.app.config.update(TESTING=True)
        cls.A = A
        cls.client = A.app.test_client()
        cls.client.post("/login/teacher", data={"username": "teacher1",
                          "password": "grading-fixture-password"})
        store.save_assignment("asg-view-test", "View consistency",
                              [(QID, "l01")], chapters=["L01"])
        sid = work_store.ensure_student("90000999")["id"]
        cls.aid = work_store.open_attempt(sid, "asg-view-test", QID)["id"]
        cls.rev = submit(cls.aid, text="零向量不在原像；x=(1-2s-3t,s,t)。")
        add_run(cls.rev, body_items() + [manual_item()], aid=cls.aid)
        set_interaction(cls.aid)
        cls.fin = grading.compute_final(cls.aid)

    def test_detail_list_csv_same_total(self):
        self.assertTrue(self.fin["complete"])
        self.assertEqual(self.fin["total"], 10.0)
        r = self.client.get("/submissions/" + self.aid)
        self.assertEqual(r.status_code, 200)
        self.assertIn("10.0", r.get_data(as_text=True))
        r = self.client.get("/grading/asg-view-test")
        self.assertEqual(r.status_code, 200)
        self.assertIn("10.0", r.get_data(as_text=True))
        r = self.client.get("/grading/asg-view-test/export.csv")
        self.assertEqual(r.status_code, 200)
        import csv
        import io
        rows = list(csv.DictReader(io.StringIO(r.get_data(as_text=True).lstrip("\ufeff"))))
        row = next(x for x in rows if x["合计"] == "10.0")
        self.assertEqual(row["批改状态"], "completed")
        self.assertEqual(row["是否完整"], "是")
        self.assertEqual(row["已知分"], "10.0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
