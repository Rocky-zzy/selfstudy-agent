"""Optional criterion links for a teacher's approval of one saved question version."""
from hashlib import sha256
import json

import chapters
import learning_tasks as tasks
import rubrics


def _current(question, binding, review):
    frozen = rubrics.frozen(binding["rubric"])
    approved = json.loads(review["snapshot"]) if review else question
    pairs = tasks.bindings(frozen, approved)
    version = tasks.link_version(frozen, question)
    # A second editor must not replace another teacher's newer choices with a stale form.
    token = sha256(json.dumps([version, pairs], sort_keys=True).encode()).hexdigest()
    return frozen["answer_items"], pairs, version, token


def options(question, binding, review, en, form=None):
    if not binding.get("ok") or not tasks.graph():
        return None
    rows, current, _, token = _current(question, binding, review)
    form = form if form and form.get("link_version") == token else {}
    criteria = []
    for i, item in enumerate(rows):
        node, action = current.get(item["id"], ("", ""))
        label = rubrics.display_label(item["label"]) if en else item["label"]
        criteria.append(dict(label=label, node=form.get(f"topic_{i}", node),
                             action=form.get(f"action_{i}", action)))
    chapters_by_topic = []
    for chapter in sorted(chapters.CHAPTERS, key=lambda c: c["code"] != question.get("chapter")):
        code = chapter["code"]
        title = chapters.CHAPTER_LABELS[code]["en" if en else "cn"]
        topics = [(n["id"], tasks.topic_name(n["id"], en)) for n in chapter["nodes"]]
        chapters_by_topic.append((f"{code} · {title}", topics))
    actions = [(key, f"{goal} · {eng if en else zh}") for key, (goal, zh, eng) in tasks.TASKS.items()]
    return dict(criteria=criteria, chapters=chapters_by_topic, actions=actions, version=token,
                linked=len(current), retry=bool(form))


def attach(snapshot, review, form=None):
    """Only the review snapshot gets this metadata. The rubric and earlier releases stay intact."""
    binding = snapshot["library_binding"]
    items, current, version, token = _current(snapshot, binding, review)
    selected = current
    if form is not None:
        if form.get("link_version") != token:
            raise ValueError("评分点关联已更新，请刷新后重新核对")
        selected = {}
        for i, item in enumerate(items):
            node, task = form.get(f"topic_{i}"), form.get(f"action_{i}")
            if node == task == "":
                continue
            if node not in tasks.graph() or task not in tasks.TASKS:
                raise ValueError("每个评分点请同时选择知识点与任务，或两项都留空")
            selected[item["id"]] = (node, task)
    defaults = tasks.system_links(rubrics.frozen(binding["rubric"]), snapshot)
    if selected != defaults:
        snapshot["library_binding"] = dict(binding, learning_map={"version": version, "pairs": selected})
