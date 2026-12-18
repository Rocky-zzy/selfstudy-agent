"""Traditional questions, deterministic scoring and public answer fields."""
from decimal import Decimal, InvalidOperation, localcontext
import math
import json
import re
import unicodedata

from library_store import points, rubric_items

NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,3})?")


def normalize(raw):
    return unicodedata.normalize("NFKC", str(raw or "")).replace("−", "-").strip()


def number(raw):
    parts = normalize(raw).split("/")
    if len(parts) not in (1, 2) or any(not NUMBER.fullmatch(p.strip()) or len(p) > 100 for p in parts):
        return None
    try:
        with localcontext() as ctx:
            ctx.prec = 80
            return Decimal(parts[0].strip()) / (Decimal(parts[1].strip()) if len(parts) == 2 else 1)
    except (InvalidOperation, ArithmeticError):
        return None


def validate(config, maximum):
    maximum = points(maximum)
    kind = config["kind"]
    if kind == "choice":
        options = config.get("options") or []
        keys = config.get("correct") or []
        if not 2 <= len(options) <= 12 or not keys or len(set(keys)) != len(keys) or (
                not all(type(key) is int and 1 <= key <= len(options) for key in keys)):
            raise ValueError("选择题须有 2–12 个选项和有效且不重复的答案编号")
    elif kind == "fill":
        blanks = config.get("blanks") or []
        if not 1 <= len(blanks) <= 12:
            raise ValueError("填空题须有 1–12 个空")
        for blank in blanks:
            if not blank["label"] or not blank["accepted"] or any(not normalize(x) for x in blank["accepted"]):
                raise ValueError("每空须填写标签和可接受答案")
            tol = blank.get("tolerance")
            if tol is not None and (not isinstance(tol, (float, int)) or not math.isfinite(tol) or tol < 0
                                    or any(number(x) is None for x in blank["accepted"])):
                raise ValueError("数值容差须大于等于零，设置容差时参考答案须为数字或分数")
    elif kind in ("short", "paper"):
        rubric_items(config.get("rubric"), maximum)
    else:
        raise ValueError("题型无效")


def config_from_form(form, kind):
    if kind == "choice":
        try:
            correct = [int(x) for x in re.split(r"[\s,，]+", form.get("correct", "").strip()) if x]
        except ValueError:
            raise ValueError("正确选项请使用编号") from None
        return {"kind": kind, "options": [x.strip() for x in form.get("options", "").splitlines() if x.strip()],
                "correct": correct}
    if kind == "fill":
        blanks = []
        for line in form.get("blanks", "").splitlines():
            if not line.strip():
                continue
            row = [x.strip() for x in line.split("｜")]
            if len(row) not in (2, 3):
                raise ValueError("每空一行，格式为 标签｜答案（多个用分号）｜可选数值容差")
            try:
                tolerance = float(row[2]) if len(row) == 3 and row[2] else None
            except ValueError:
                raise ValueError("数值容差格式有误") from None
            blanks.append({"label": row[0], "accepted": re.split("[;；]", row[1]), "tolerance": tolerance})
        return {"kind": kind, "blanks": blanks}
    if "rubric_json" in form:
        try:
            rubric = json.loads(form["rubric_json"])
        except (ValueError, TypeError):
            raise ValueError("Invalid grading rubric.") from None
        if rubric == []:
            return {"kind": kind, "rubric": []}
        return {"kind": kind, "rubric": rubric_items(rubric)}
    rubric = []
    for line in form.get("rubric", "").splitlines():
        if not line.strip():
            continue
        row = [x.strip() for x in line.split("｜", 3)]
        if len(row) < 2:
            raise ValueError("每条评分点一行，格式为 分值｜评分点｜完整得分条件｜部分得分条件")
        rubric.append(dict(zip(("points", "label", "correct", "partial"), row)))
    return {"kind": kind, "rubric": rubric_items(rubric) if rubric else []}


def paper_rubric(config, maximum):
    if config["kind"] == "choice":
        correct = "、".join(str(key) for key in config["correct"])
        return [{"label": "选项 " + correct, "points": maximum}]
    return [{"label": blank["label"] + "　" + " / ".join(blank["accepted"]),
             "points": maximum / len(config["blanks"])} for blank in config["blanks"]]


def submission(q, data, required=True):
    config = q["design"]["traditional"]
    kind = config["kind"]
    maximum = q["points"]
    if kind == "choice":
        raw = data.get("choices", [])
        if not isinstance(raw, list) or any(type(i) is not int or not 1 <= i <= len(config["options"]) for i in raw):
            raise ValueError("选项无效")
        if required and not raw:
            raise ValueError("请先选择答案")
        chosen = sorted(set(raw))
        score = maximum if set(chosen) == set(config["correct"]) else 0
        return {"choices": chosen}, "", {"choice": {"score": score}}, score
    if kind == "fill":
        raw = data.get("entries", [])
        if not isinstance(raw, list) or len(raw) != len(config["blanks"]) or any(
                not isinstance(x, str) or len(x) > 500 for x in raw):
            raise ValueError("填空答案格式无效")
        if required and not any(x.strip() for x in raw):
            raise ValueError("请至少填写一处答案")
        marks = {}
        for index, (answer, blank) in enumerate(zip(raw, config["blanks"]), 1):
            n = number(answer)
            tolerance = blank["tolerance"]
            ok = any(normalize(answer) == normalize(ref) or (
                tolerance is not None and n is not None and abs(n - number(ref)) <= Decimal(str(tolerance)))
                for ref in blank["accepted"])
            marks[str(index)] = {"score": maximum / len(raw) if ok else 0}
        return {"entries": raw}, "", marks, round(sum(item["score"] for item in marks.values()), 8)
    if kind != "short":
        raise ValueError("本题不支持线上作答")
    text = data.get("text", "")
    if not isinstance(text, str) or len(text) > 12000 or (required and not text.strip()):
        raise ValueError("请填写作答，最多 12000 字")
    return {}, text, {}, 0
