"""Teaching interpretations of specific frozen rubric criteria. No scoring rules live here."""
from functools import lru_cache
from hashlib import sha256
import json

import bank_en
import chapters
import rubrics
from learning_prompts import ACTION_HINTS, CHECKS, HINTS


# The course goals are broad. Each row below names one observable task within a goal.
GOALS = {
    "C1": ("数学建模", "Mathematical modelling"),
    "C2": ("结构与表征", "Structures and representations"),
    "C3": ("推理与条件", "Reasoning and conditions"),
    "C4": ("检验与反思", "Verification and critique"),
    "C5": ("方法选择与评价", "Choosing and evaluating methods"),
    "C6": ("与助教协作", "Working with the tutor"),
}

# Each prompt asks for a specific check, without claiming to know why a step was missed.
TASKS = {
    "model": ("C1", "把任务要求写成数学条件", "Translate the goal into a mathematical condition"),
    "represent": ("C2", "联系两种表示", "Connect two representations"),
    "order": ("C2", "辨清矩阵作用的顺序", "Track the order of matrix operations"),
    "meaning": ("C2", "解释运算结果的含义", "Interpret a calculation"),
    "condition": ("C3", "核对适用条件", "Check the assumptions"),
    "scope": ("C3", "区分特例与一般结论", "Distinguish an example from a proof"),
    "logic": ("C3", "判断推理方向", "Check the direction of an implication"),
    "verify": ("C4", "用另一条路径核对", "Check by a second route"),
    "counter": ("C4", "构造并核对反例", "Build and check a counterexample"),
    "audit": ("C4", "找出推导中失效的一步", "Identify an unsupported step"),
    "choose": ("C5", "按目标选择方法", "Choose a method for the objective"),
    "compare": ("C5", "解释比较结果", "Explain why a comparison changes"),
}

# Keys are versioned rubric IDs, never the current question code alone. The tuples
# follow a1, a2, ... in grading_rubrics.json. Only identical task mappings share a row.
BY_RUBRIC = {
    "L01-P1-v1": (("kernel_image", "represent"), ("subspace", "condition"), ("rank", "logic")),
    "L01-P2-v1": (("linear_mapping", "condition"), ("affine_space", "condition"), ("affine_mapping", "counter")),
    "L01-P3-v1": (("basis_change", "order"), ("basis_change", "verify"), ("basis_change", "condition")),
    "L01-P4-v1": (("affine_mapping", "meaning"), ("distance", "counter"), ("orthogonal_matrix", "condition")),
    "L01-P4-v2": (("distance", "counter"), ("affine_mapping", "meaning"), ("orthogonal_matrix", "condition")),
    "L01-P5-v1": (("subspace", "condition"), ("linear_independence", "verify"), ("rank", "scope")),
    "L02-P1-v1": (("positive_definite_matrix", "condition"), ("induced_norm", "compare"), ("norm", "model")),
    "L02-P1-v2": (("positive_definite_matrix", "counter"), ("positive_definite_matrix", "condition"), ("induced_norm", "compare")),
    "L02-P2-v1": (("inner_product", "condition"), ("inner_product_matrix", "verify"), ("positive_definite_matrix", "logic")),
    "L03-P1-v1": (("projection_matrix", "condition"), ("orthogonal_projection", "scope"), ("projection_matrix", "audit")),
    "L03-P2-v1": (("linear_independence", "meaning"), ("gram_schmidt", "represent"), ("gram_schmidt", "verify")),
    "L03-P3-v1": (("affine_mapping", "meaning"), ("orthogonal_matrix", "scope"), ("distance", "logic")),
    "L03-P4-v1": (("projection_matrix", "condition"), ("orthogonal_projection", "represent"), ("orthogonality", "meaning")),
    "L04-P1-v1": (("svd", "choose"), ("eckart_young", "logic"), ("low_rank_approximation", "choose")),
    "L04-P2-v1": (("spd_positive_eigenvalues", "condition"), ("cholesky", "order"), ("cholesky", "audit")),
    "L05-P1-v1": (("gradient", "represent"), ("step_size", "choose"), ("linear_approximation", "condition")),
    "L05-P2-v1": (("chain_rule_partial", "order"), ("jacobian", "audit"), ("linear_approximation", "meaning")),
    "L06-P1-v1": (("outer_product", "order"), ("weight_gradient", "audit"), ("training_procedure", "verify")),
    "L06-P1-v2": (("outer_product", "order"), ("training_procedure", "verify"), ("weight_gradient", "verify")),
    "L06-P2-v1": (("backprop_recursion", "order"), ("vanishing_gradient", "condition"), ("vanishing_gradient", "compare")),
    "L06-P2-v2": (("backprop_recursion", "order"), ("vanishing_gradient", "meaning"), ("vanishing_gradient", "compare")),
    "L07-P1-v1": (("lp_dual", "condition"), ("weak_duality", "logic"), ("weak_duality", "verify")),
    "L07-P2-v1": (("convex_function", "verify"), ("convex_function", "counter"), ("convex_function", "scope")),
    "L08-P1-v1": (("covariance", "audit"), ("independence", "audit"), ("independence", "counter"), ("independence", "logic")),
    "L08-P2-v1": (("expectation", "represent"), ("covariance", "order"), ("affine_transform", "meaning")),
    "L08-P3-v1": (("gaussian_conditional", "represent"), ("gaussian_conditional", "order"), ("gaussian_conditional", "condition")),
    "L09-P1-v1": (("cross_entropy", "represent"), ("cross_entropy", "compare"), ("kl_divergence", "verify")),
    "L09-P2-v1": (("kl_divergence", "condition"), ("js_divergence", "meaning"), ("wasserstein_distance", "choose")),
    "entropy-joint-mi-v1": (("entropy", "meaning"), ("conditional_entropy", "represent"), ("mutual_information", "choose")),
    "L09-P1-v2": (("joint_entropy", "represent"), ("mutual_information", "represent"), ("entropy", "meaning")),
    "L09-P2-v2": (("cross_entropy", "compare"), ("cross_entropy", "represent"), ("entropy", "verify")),
    "L09-P3-v2": (("kl_divergence", "compare"), ("wasserstein_distance", "model"), ("js_divergence", "choose")),
}
for _old, _new in {
    "L01-P1-v1": ("L01-P1-v2",), "L01-P2-v1": ("L01-P2-v2",), "L01-P3-v1": ("L01-P3-v2",),
    "L03-P1-v1": ("L03-P1-v2", "L03-P1-v3", "L03-P1-v4"), "L03-P2-v1": ("L03-P2-v2", "L03-P2-v3"),
    "L04-P1-v1": ("L04-P1-v2",), "L04-P2-v1": ("L04-P2-v2",), "L05-P1-v1": ("L05-P1-v2",),
    "L05-P2-v1": ("L05-P2-v2",), "L06-P1-v2": ("L06-P1-v3",), "L07-P1-v1": ("L07-P1-v2",),
    "L07-P2-v1": ("L07-P2-v2",), "L08-P2-v1": ("L08-P1-v2",), "L08-P3-v1": ("L08-P2-v2",),
}.items():
    for _name in _new:
        BY_RUBRIC[_name] = BY_RUBRIC[_old]


@lru_cache(maxsize=1)
def graph():
    return {n["id"]: n for chapter in chapters.CHAPTERS for n in chapter["nodes"]}


def topic_name(node_id, en):
    title = bank_en.node_title(node_id) if en else chapters.NODE_TITLES_ZH.get(node_id)
    return title or graph()[node_id]["title"]


def describe(node_id, task, en, *, teacher_link=False):
    node = graph().get(node_id)
    if not node or task not in TASKS or (not teacher_link and (node_id, task) not in HINTS):
        return None
    skill, zh, eng = TASKS[task]
    # A prompt written for a particular problem may not fit one authored later.
    hint_zh, hint_en = ACTION_HINTS[task] if teacher_link else HINTS[node_id, task]
    title = topic_name(node_id, en)
    return dict(node=node_id, topic=title, task=task, action=eng if en else zh,
                skill=skill, goal=GOALS[skill][int(en)], hint=hint_en if en else hint_zh)


def system_links(frozen, question):
    """Match the complete historical snapshot. Codes can be reused or renumbered."""
    rid = frozen.get("id") or ""
    mapping = BY_RUBRIC.get(rid.removeprefix("rubric-"))
    if not mapping:
        return {}
    reference = rubrics.find_for_question(question).get("rubric")
    if not reference or rubrics.frozen(reference) != frozen:
        return {}
    return {f"a{i}": target for i, target in enumerate(mapping, 1)}


def link_version(frozen, question):
    """Keep the evidence links local to the approved content and its exact rubric."""
    key = [sorted(rubrics.question_fingerprints(question)), question.get("delivery"), frozen]
    return sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def bindings(frozen, question):
    binding = question.get("library_binding") or {}
    links = binding.get("learning_map") if isinstance(binding, dict) else None
    if links is None:
        return system_links(frozen, question)
    if not isinstance(links, dict) or links.get("version") != link_version(frozen, question):
        return {}
    pairs = links.get("pairs")
    if not isinstance(pairs, dict):
        return {}
    valid = {row["id"] for row in frozen.get("answer_items", [])}
    return {key: tuple(pair) for key, pair in pairs.items()
            if key in valid and isinstance(pair, (tuple, list)) and len(pair) == 2
            and all(isinstance(token, str) for token in pair) and pair[0] in graph() and pair[1] in TASKS}


def observations(rev, final, rubric=None):
    """Public evidence only. A score or a question-level tag never substitutes for a criterion."""
    if not rev or rev["id"] != final.get("revision_id") or not final.get("body", {}).get("items"):
        return []
    try:
        question = json.loads(rev.get("question_json") or "{}")
        if rubric is None:
            rubric = json.loads(rev["rubric_json"])
    except (TypeError, ValueError, KeyError):
        return []
    if not isinstance(rubric, dict) or not isinstance(question, dict) or not question:
        return []
    assignments = bindings(rubric, question)
    if not assignments:
        return []
    defaults = system_links(rubric, question) if (question.get("library_binding") or {}).get("learning_map") else assignments
    accepted = (final.get("ai_accepted") and final.get("ai_status") in {"completed", "needs_review"}
                and final.get("job_status") not in {"pending", "running", "failed", "stale"})
    facts = []
    for item in final["body"]["items"]:
        if item["id"] not in assignments or not (item.get("teacher") or accepted):
            continue
        if item["verdict"] not in {"correct", "partial", "wrong", "missing"}:
            continue
        # A teacher override can retain the old model's quote internally. Do not attribute it to them.
        quote = "" if item.get("teacher") else (item.get("evidence") or {}).get("quote") or ""
        if not isinstance(quote, str) or quote not in (rev.get("text") or "") or len(quote) > 300:
            quote = ""
        node, task = assignments[item["id"]]
        facts.append(dict(node=node, task=task, verdict=item["verdict"], quote=quote, label=item["label"],
                          rubric_id=rubric["id"], teacher_link=defaults.get(item["id"]) != (node, task),
                          source="teacher" if item.get("teacher") else "ai", point=item["id"]))
    return facts


def quick_check(fact, en):
    if fact.get("teacher_link"):
        return None
    node = fact["node"]
    example = CHECKS.get((node, fact["task"]), CHECKS.get(node))
    if not example:
        return None
    question, correct, reason = example
    return dict(question=question[int(en)], correct=correct, reason=reason[int(en)])
