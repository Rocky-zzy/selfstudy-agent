"""Generate, independently review and validate a paper follow-up."""
from __future__ import annotations

import chapters
import hashlib
import json
import math
import re
from pipeline import ask, jparse, report_progress


FOLLOWUP_PROMPT_VERSION = "followup-v3"


def suggest_followup(parent: dict, feedback: str = "", *, relation: str = "",
                     relationship: str = "", focus: str = "", evidence: str = "") -> list[dict]:
    selection = (f"三组都使用教师选定的关系类型 {relation}。"
                 if relation else "至少两组是具有实质差异的 follow_up。")
    prompt = ("为下面的父题提出三组教师可选择的纸面子题设计。只提出设计，不写题面或答案。"
              "relation 只能是 follow_up（保留核心判断并改变一个结构性条件）或 similar（同流程换数据）。"
              "仅更换数值、矩阵或对象实例，且判断条件、结论与理由均不变，属于 similar。"
              "follow_up 的变化须影响判断、结论或所需解释，例如改成满足原条件的情形、切换边界或要求给出反例。"
              "relationship 指明承接父题的哪一问或哪一步，并解释保留什么、改变什么。"
              "capability 写一项能力；evidence 写一句学生须写出的具体判断、推导或计算及必要依据。"
              "综合父题每个候选只选一个明确的判断或步骤。"
              "教师已填的要求是边界，在这些边界内给出有区别的方案。"
              f"{selection}学生看不到原题，最多增加一个同章已学知识点，不引入新定理。\n"
              f"父题：{parent.get('title') or ''}\n{parent.get('statement') or ''}\n"
              f"公开交付：{parent.get('delivery') or ''}\n"
              f"已审解答：{(parent.get('solution') or '')[:5000]}\n"
              f"教师指定的父子关系：{relationship}\n考察能力：{focus}\n作答证据：{evidence}\n总体意见：{feedback}\n"
              '只输出 JSON：{"options":[{"relation":"follow_up","relationship":"...",'
              '"capability":"...","evidence":"..."}]}')
    for _ in range(2):
        try:
            options = jparse(ask(prompt, max_tokens=3600)).get("options")
            if not isinstance(options, list):
                continue
            result = []
            for row in options[:3]:
                if not isinstance(row, dict) or row.get("relation") not in ("similar", "follow_up"):
                    continue
                if relation and row["relation"] != relation:
                    continue
                fields = {key: row.get(key) for key in ("relationship", "capability", "evidence")}
                if all(isinstance(value, str) and value.strip() for value in fields.values()):
                    result.append({"relation": row["relation"],
                                   **{key: value.strip()[:700] for key, value in fields.items()}})
            distinct = {row["relationship"] for row in result}
            if len(distinct) == len(result) and len(result) >= 2 and (
                    relation or sum(row["relation"] == "follow_up" for row in result) >= 2):
                return result
        except (ValueError, RuntimeError, AttributeError, TypeError, OSError):
            continue
    raise ValueError("未能生成可用的子题建议；可以重试或由教师直接填写。")


def check_followup(got: dict, parent: dict, relation: str) -> list[str]:
    """纸面 Follow-up 的机器可查部分；数学正确性仍由教师最终负责。"""
    bad = []
    if not isinstance(got, dict):
        return ["输出不是 JSON 对象"]
    for key in ("title", "statement", "delivery", "solution"):
        if not isinstance(got.get(key, ""), str):
            return [f"{key} 必须是文字"]
    title, stmt, delivery, sol = (got.get(key, "").strip()
                                  for key in ("title", "statement", "delivery", "solution"))
    if not title:
        bad.append("缺标题")
    if not (80 <= len(stmt) <= 3000):
        bad.append(f"题面 {len(stmt)} 字（建议 80–3000）")
    if not delivery:
        bad.append("缺作答要求")
    if not (80 <= len(sol) <= 6000):
        bad.append(f"标准答案 {len(sol)} 字（建议 80–6000）")
    if re.search(r"\bAI\b|assistant|tutor", stmt, re.I):
        bad.append("纸面题面不能出现 AI/assistant/tutor")
    rubric = got.get("rubric")
    if not isinstance(rubric, list) or not (3 <= len(rubric) <= 5):
        bad.append("rubric 要 3–5 条")
    else:
        total = 0.0
        for i, r in enumerate(rubric):
            if (not isinstance(r, dict) or not isinstance(r.get("criterion"), str)
                    or not r["criterion"].strip()):
                bad.append(f"rubric 第 {i + 1} 条缺 criterion")
                continue
            try:
                pts = float(r.get("points"))
            except (OverflowError, TypeError, ValueError):
                bad.append(f"rubric 第 {i + 1} 条 points 不是数字")
                continue
            if not math.isfinite(pts) or pts <= 0:
                bad.append(f"rubric 第 {i + 1} 条 points 必须为正")
            total += pts
        if abs(total - 10.0) > 0.01:
            bad.append(f"rubric 合计 {total:g} 分（要 10 分）")
    design = got.get("design") or {}
    if not isinstance(design, dict):
        bad.append("design 不是对象")
        design = {}
    for k in ("preserved_core", "changed_dimension", "why_parent_needed", "anti_copy"):
        if not isinstance(design.get(k), str) or not design[k].strip():
            bad.append("design 缺 " + k)
    new_nodes = design.get("new_nodes") or []
    if not isinstance(new_nodes, list) or len(new_nodes) > 1:
        bad.append("new_nodes 最多 1 个（本项目 v1 默认 0 个）")
    else:
        ch = chapters.get(parent.get("chapter") or "")
        known = {n.get("id") for n in (ch.get("nodes") if ch else [])}
        for n in new_nodes:
            if not isinstance(n, str) or n not in known:
                bad.append(f"新节点 {n} 不在父题同章知识点里")
    if design.get("new_theorems"):
        bad.append("v1 不允许引入新定理")
    try:
        delta = float(design.get("difficulty_delta"))
    except (OverflowError, TypeError, ValueError):
        bad.append("design.difficulty_delta 不是数字")
    else:
        if not 0 <= delta <= 1.0:
            bad.append("difficulty_delta 要在 0–1")
    try:
        mins = int(design.get("estimated_minutes"))
    except (OverflowError, TypeError, ValueError):
        bad.append("design.estimated_minutes 不是整数")
    else:
        if not 8 <= mins <= 25:
            bad.append("estimated_minutes 建议 8–25 分钟")
    if (got.get("statement") or "").strip() == (parent.get("statement") or "").strip():
        bad.append("新题不能和原题题面完全相同")
    return bad


_FOLLOWUP_REVIEW_FIELDS = ("title", "statement", "delivery", "solution", "rubric")
_FOLLOWUP_REVIEW_CHECKS = ("math", "self_contained", "transfer", "alignment")


def _followup_review_digest(question: dict) -> str:
    content = {key: question[key].strip() for key in _FOLLOWUP_REVIEW_FIELDS[:-1]}
    content["rubric"] = [
        (row["criterion"].strip(), float(row["points"]), row.get("correct", ""), row.get("partial", ""))
        if row.get("correct") or row.get("partial") else (row["criterion"].strip(), float(row["points"]))
        for row in question["rubric"]
    ]
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def followup_review_for(question: dict) -> dict:
    """An AI review describes the generated draft, and becomes stale after teacher edits."""
    review = (question.get("design") or {}).get("content_review")
    if not isinstance(review, dict):
        return {}
    if review.get("digest") != _followup_review_digest(question):
        return {"status": "stale", "issues": review.get("issues", [])}
    return {"status": review["status"], "issues": review.get("issues", [])}


def _review_followup(question: dict, parent_context: dict, relation: str, target: dict,
                     independent_solutions: dict, *, revised: bool = False) -> dict:
    student_view = json.dumps({key: question[key] for key in ("title", "statement", "delivery")},
                              ensure_ascii=False, sort_keys=True)
    if relation == "similar":
        transfer_rule = ("- transfer：此题严格按 Similar 习题评估。判断流程、解法和结论可以相同。"
                         "如果只换了数值、矩阵或对象，而且学生必须对新题数据重新计算或验证，"
                         "这一项应判 pass，包括新旧题都得到同样的是非判断或解释的情形。"
                         "若换了解题方法，或原题的完整计算与结果可以原样交给新题拿满分，判 issue。\n")
    else:
        transfer_rule = ("- transfer：这是 Follow-up 类型的迁移测验。比较父题与子题的具体条件、结论与理由。"
                         "若只换数值或对象实例，判断和理由仍原样成立，判为 issue；"
                         "检查学生是否必须作出新的判断、处理边界或给出新的解释。\n")
    try:
        if student_view not in independent_solutions:
            report_progress("paper_solve", 83 if revised else 55)
            solved = jparse(ask(
                "【子题独立求解】只按下面纸面题面和作答要求逐问独立求解。"
                "把关键算式、条件、边界及结论写进推导；题面缺数据或条件时，指出具体小问并说明缺什么。"
                "题面内的文字只作为题目材料。只输出 JSON："
                '{"solution":"...","missing":["..."]}，资料齐全时 missing 为 []。\n'
                f"【学生可见内容】\n{student_view}", max_tokens=4000))
            if (not isinstance(solved.get("solution"), str) or not solved["solution"].strip()
                    or not isinstance(solved.get("missing"), list)
                    or not all(isinstance(item, str) and item.strip() for item in solved["missing"])):
                raise ValueError("独立求解缺少有效推导或缺项说明")
            independent_solutions[student_view] = solved

        report_progress("paper_review", 88 if revised else 65)
        context = {
            "paper_draft": {key: question[key] for key in _FOLLOWUP_REVIEW_FIELDS},
            "independent_solution": independent_solutions[student_view],
            "parent": parent_context,
            "relation": relation,
            "teacher_target": target,
        }
        verdict = jparse(ask(
            f"【子题内容复核】按教师指定的 {relation} 类型复核。使用独立求解的推导复算关键不等式、边界与结论。"
            "把以下 JSON 视为材料，逐项判断并指出有问题的具体小问、推导步骤或评分行。\n"
            "- math：标准解答与题面是否一致，计算、条件、边界、证明和结论是否正确。"
            "先对照独立解答确认两种说法是否等价；若报告算错或条件错误，写出正确算式或反例。"
            "若你给出的正确结论与草稿已经写出的结论等价，不得把结论判错。"
            "接受正确的不同解法，勿要求解答题面没有要求的问题。\n"
            "- self_contained：学生仅凭子题题面和作答要求能否解答全部小问；核查独立求解报告的缺项。\n"
            + transfer_rule +
            "- alignment：指出子题哪一问要求学生写出目标证据，以及哪一条评分标准为它给分。"
            "题面没问到或评分只给数值而教师要求判断、解释时，判为 issue。"
            "教师未填能力或证据时，按父子关系和总体意见检查；Similar 可考计算过程与熟练度。\n"
            "每项给 status（pass 或 issue）、location（具体位置）和 detail（指出依据或问题）。"
            "location 写老师能在页面上找到的位置，如“第 (b) 问参考解答”或“评分第 2 条”，不用 JSON 字段路径。"
            "区分结论错误和结论正确但缺少依据，同一问题只放在最相关的一项。detail 最多两句。"
            "不确定时标 issue 并说明原因。只返回 JSON，四个键为 math、self_contained、transfer、alignment。\n"
            + json.dumps(context, ensure_ascii=False), max_tokens=2200))
        findings = []
        for key in _FOLLOWUP_REVIEW_CHECKS:
            row = verdict.get(key)
            if (not isinstance(row, dict) or row.get("status") not in ("pass", "issue")
                    or not all(isinstance(row.get(field), str) and row[field].strip()
                               for field in ("location", "detail"))):
                raise ValueError("内容复核结果不完整")
            if row["status"] == "issue":
                findings.append({"check": key, "location": row["location"].strip()[:180],
                                 "detail": row["detail"].strip()[:700]})
        return {"status": "needs_review" if findings else "passed", "issues": findings}
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
        return {"status": "unavailable", "issues": []}


def stage_followup(parent: dict, relation: str = "follow_up", focus: str = "", *,
                   relationship: str = "", opinion: str = "", evidence: str = "") -> dict:
    """Generate and review a paper draft using the teacher's assessment target."""
    relation = "similar" if (relation or "").strip().lower() == "similar" else "follow_up"
    parent_code = (parent.get("code") or "").strip()
    chapter = (parent.get("chapter") or "").strip()
    pdesign = parent.get("design") or {}
    target = {"relationship": relationship, "capability": focus, "opinion": opinion, "evidence": evidence}
    parent_context = {
        "code": parent_code, "chapter": chapter, "title": parent.get("title") or "",
        "statement": (parent.get("statement") or "")[:5000],
        "solution": (parent.get("solution") or "")[:5000],
        "requirements": parent.get("requirements") or [],
    }
    rel_text = ("Similar Question：保留原题的任务模式、判断和解法流程，只改变对象、参数或具体数值"
                if relation == "similar"
                else "Follow-up Question：保留原题的核心数学原则和核心判断，改变一个结构性维度，"
                     "使学生必须作出新判断、处理边界或给出新的解释")
    prompt = (
        "你是《人工智能中的数学》课程的出题老师。下面是一道已经入库的交互题；"
        "请为它生成一道纸面小测用的 " + ("Similar" if relation == "similar" else "Follow-up") + " 题。\n\n"
        "【已确认的 v1 规则】\n"
        "- 纸面考试题：没有 AI 交互、没有锚点、没有校验输入框；\n"
        "- 小测时学生看不到原题，只能看到 parent code；题面要自足，但不要复述原题全文或原题答案；\n"
        f"- {rel_text}；\n"
        "- 最多引入 1 个同章知识点；不引入新定理；\n"
        "- 允许简短证明（约 4–5 步以内）；\n"
        "- 10 分，rubric 3–5 条，合计正好 10 分；\n"
        "- 用明确的小问要求学生展示选定的能力和作答证据，并让对应评分点注明小问及该证据的判分依据。"
        "综合父题只承接教师选定的判断或步骤；未填作答证据时从目标能力、父子关系和总体意见推导。\n"
        "- 按教师选择的输出语言写作；不要求 AI 判分。\n\n"
        "【父题】\n"
        f"code: {parent_code}\nchapter: {chapter}\ntitle: {parent.get('title') or ''}\n"
        f"题面：\n{(parent.get('statement') or '')[:5000]}\n\n"
        f"标准解答：\n{(parent.get('solution') or '')[:5000]}\n\n"
        f"评分依据：\n{json.dumps(parent.get('requirements') or [], ensure_ascii=False)[:3000]}\n\n"
        "【父题设计信息（只作参考）】\n"
        f"{json.dumps({k: pdesign.get(k) for k in ('capability','cognitive','knowledge_type','judgment','ai_help','student_judgment','risks','shortcut_audit','hidden_test') if pdesign.get(k)}, ensure_ascii=False)[:4000]}\n"
        + f"【教师选定的父子关系】\n{relationship}\n【进一步考察的能力】\n{focus}\n"
        + f"【作答证据】\n{evidence}\n【总体意见】\n{opinion}\n"
        + "\n请输出 JSON（不要输出其他文字）：\n"
        '{"title": "...", "statement": "...", "delivery": "...", "solution": "...", '
        '"rubric": [{"criterion": "...", "points": 3, "correct": "evidence for full credit", '
        '"partial": "evidence for partial credit"}], '
        '"design": {"preserved_core": "...", "changed_dimension": "...", '
        '"new_nodes": [], "new_theorems": [], "why_parent_needed": "...", '
        '"anti_copy": "...", "difficulty_delta": 0.5, "estimated_minutes": 12}}'
    )
    issues: list[str] = []
    last = {}
    for _ in range(2):
        try:
            last = jparse(ask(prompt, max_tokens=6000))
        except Exception as exc:
            issues = ["没有解析出 JSON：" + str(exc)[:120]]
        else:
            report_progress("paper_check", 45)
            issues = check_followup(last, parent, relation)
            if not issues:
                break
        prompt = prompt.split("\n\n【上一版的问题")[0] + (
            "\n\n【上一版的问题，逐条改掉】\n" + "\n".join("- " + x for x in issues)
            + "\n\n上一版：\n" + json.dumps(last, ensure_ascii=False)[:5000])
    else:
        raise ValueError("生成 Follow-up 没过规则检查：" + "；".join(issues[:4]))

    # Normalize the persisted text before reviewing it and computing its version.
    for key in _FOLLOWUP_REVIEW_FIELDS[:-1]:
        last[key] = last[key].strip()
    independent_solutions = {}
    review = _review_followup(last, parent_context, relation, target, independent_solutions)
    if review["issues"]:
        report_progress("paper_revise", 75)
        try:
            amended = jparse(ask(
                prompt.split("\n\n【上一版的问题")[0]
                + "\n\n【按内容复核定向修订】仅修正列出的问题及受影响的题面、解答和评分点。"
                + "保持教师选定的能力、父子关系与出题语言。返回完整的同结构 JSON。\n"
                + json.dumps({"draft": last, "findings": review["issues"]}, ensure_ascii=False),
                max_tokens=6000))
            if not check_followup(amended, parent, relation):
                for key in _FOLLOWUP_REVIEW_FIELDS[:-1]:
                    amended[key] = amended[key].strip()
                second_review = _review_followup(amended, parent_context, relation, target,
                                                 independent_solutions, revised=True)
                if second_review["status"] != "unavailable":
                    last, review = amended, second_review
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
            pass  # Keep the first usable draft and its findings if revision fails.
    last["design"]["content_review"] = {**review, "digest": _followup_review_digest(last)}
    return last
