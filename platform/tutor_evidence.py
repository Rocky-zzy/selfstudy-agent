"""Match Tutor conversations to saved student work, without inferring causation."""
from __future__ import annotations

import difflib
import json
import re


MAX_QUOTE = 1000
_LABEL = r"(?:[0-9]{1,2}|[a-hA-H]|[一二三四五六七八九十])"
_ASK_PART = re.compile(
    rf"第\s*[（(]?\s*({_LABEL})\s*[）)]?\s*(?:小?问|小题)"
    rf"|\b(?:part|subquestion)\s*[（(]?\s*({_LABEL})\s*[）)]?(?!\w)", re.I)
_PART_MARK = re.compile(rf"[（(]({_LABEL})[）)]|\b({_LABEL})[.)]\s+")
_DRAFT_PART = re.compile(
    rf"^[ \t]*(?:\#{{1,6}}[ \t]*)?(?:[（(]({_LABEL})[）)]|({_LABEL})[.)][ \t]+"
    rf"|(?:part|subquestion)[ \t]+[（(]?[ \t]*({_LABEL})(?!\w)[ \t]*[）)]?"
    rf"|第[ \t]*[（(]?[ \t]*({_LABEL})[ \t]*[）)]?[ \t]*(?:小?问|小题))",
    re.I | re.M)
_CHINESE_NUMBERS = dict(zip("一二三四五六七八九十", "123456789")) | {"十": "10"}


def reply_id(value):
    return value if type(value) is int and 0 < value < 2**63 else None


def _label(match):
    label = next(x for x in match.groups() if x is not None).lower()
    return _CHINESE_NUMBERS.get(label, label)


def question_scope(selection, draft, message, statement):
    """Keep explicit source text or a single plainly named, numbered subquestion."""
    if isinstance(selection, dict):
        quote = selection.get("quote")
        index = selection.get("index")
        if isinstance(quote, str) and 0 < len(quote) <= MAX_QUOTE and quote.strip():
            if type(index) is not int or index < 0 or not draft.startswith(quote, index):
                index = draft.find(quote) if draft.count(quote) == 1 else -1
            if index >= 0:
                return {"kind": "selection", "quote": quote, "index": index}
    parts = {_label(m) for m in _ASK_PART.finditer(message)}
    if len(parts) == 1:
        part = next(iter(parts))
        plain_statement = re.sub(r"\$\$.*?\$\$|\$[^$\n]*\$", "", statement, flags=re.S)
        if part in {_label(m) for m in _PART_MARK.finditer(plain_statement)} | {
                _label(m) for m in _ASK_PART.finditer(plain_statement)}:
            return {"kind": "part", "label": part}
    return {"kind": "whole"}


def selection_reference(scope, draft, message_id, round_no):
    """Return the exact cited text and a small amount of nearby text to relocate it."""
    if scope.get("kind") != "selection":
        return None
    quote, start = scope["quote"], scope["index"]
    if not draft.startswith(quote, start):
        return None
    end = start + len(quote)
    return {"quote": quote, "round": round_no, "message_id": message_id,
            "before": draft[max(0, start - 12):start], "after": draft[end:end + 12],
            "unique": draft.find(quote) == draft.rfind(quote)}


def _section(text, label):
    marks = list(_DRAFT_PART.finditer(text))
    matches = [i for i, mark in enumerate(marks) if _label(mark) == label]
    if len(matches) != 1:
        return None
    i = matches[0]
    end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
    start = marks[i].end()
    while start < end and text[start] in " \t:：.、":
        start += 1
    return start, start + len(text[start:end].rstrip())


def _corresponding_span(before, after, span):
    """Map an excerpt only when its boundaries have matching context.

    Insertions outside the selection are excluded. A change spanning the boundary
    cannot safely be separated from another step.
    """
    start, end = span
    if before == after:
        return span
    if (before.count(before[start:end]) == 1 and after.count(before[start:end]) == 1
            and before[start:end]):
        offset = after.index(before[start:end])
        return offset, offset + end - start
    # Recognize a rewritten equation by the stable text on its line. Matching
    # individual LaTeX characters can jump to another equation added later.
    if re.fullmatch(r"⟦[^⟧\n]*⟧", before[start:end]):
        left = before[before.rfind("\n", 0, start) + 1:start]
        line_end = before.find("\n", end)
        right = before[end:line_end if line_end >= 0 else len(before)]
        if (left + right).strip():
            pattern = re.compile(r"^" + re.escape(left) + r"(⟦[^⟧\n]*⟧)" + re.escape(right) + r"$", re.M)
            old = list(pattern.finditer(before))
            new = list(pattern.finditer(after))
            if len(old) == len(new) == 1 and old[0].span(1) == span:
                return new[0].span(1)
    # Long prose is still available in the full history. Keep local alignment
    # bounded, especially for drafts containing very repetitive input.
    if len(before) + len(after) > 14000:
        return None
    matcher = difflib.SequenceMatcher(None, before, after, autojunk=True)
    limits = [None, None]
    for tag, i, j, k, l in matcher.get_opcodes():
        if i == j:
            continue
        if i <= start < j:
            limits[0] = k + start - i if tag == "equal" else (k if start == i else None)
        if i < end <= j:
            limits[1] = l - (j - end) if tag == "equal" else (l if end == j else None)
        if tag != "equal" and i == 0 and j == len(before) and (k != l or span != (i, j)):
            return None
    if None in limits or limits[0] > limits[1]:
        return None
    if re.fullmatch(r"⟦[^⟧\n]*⟧", before[start:end]) and not re.fullmatch(
            r"⟦[^⟧\n]*⟧|", after[slice(*limits)]):
        return None
    return tuple(limits)


def _round_evidence(round_, observations, snaps):
    ask = round_.get("ask")
    if not ask:
        return "historical"
    scope = ask.get("scope") or {}
    kind = scope.get("kind")
    before = snaps.get(ask.get("snapshot_id"))
    if before is None:
        return "historical"
    before_text = before["text"]
    if kind == "selection":
        start = scope["index"]
        span = start, start + len(scope["quote"])
    elif kind == "part":
        span = _section(before_text, scope["label"])
        if span is None:
            round_["draft"] = before_text
            return "no_section"
    else:
        round_["draft"] = before_text
        return "whole"
    round_["original"] = before_text[slice(*span)]
    reply = round_.get("reply_event") or {}
    if not round_.get("reply") or reply.get("stub") or reply.get("error"):
        return "no_reply"
    seen = round_.get("seen")
    if seen is None:
        return "not_displayed"
    baseline = snaps.get(seen.get("snapshot_id"))
    if baseline is None:
        return "not_displayed"

    def read_span(snapshot):
        text = snapshot["text"]
        mapped = (_section(text, scope["label"]) if kind == "part"
                  else _corresponding_span(before_text, text, span))
        return text[slice(*mapped)] if mapped is not None else None

    previous = read_span(baseline)
    if previous is None:
        return "unclear"
    if previous != round_["original"]:
        round_["at_reply"] = previous
    round_["changes"] = changes = []
    observed = False
    uncertain = False
    for event, snapshot, after_reply in observations:
        if snapshot["id"] <= baseline["id"] or event["seq"] <= seen["seq"]:
            continue
        value = read_span(snapshot)
        if value is None:
            uncertain = True
            continue
        observed = True
        next_scope = (event.get("details") or {}).get("scope") or {}
        if event["type"] == "ASK_AI" and after_reply == round_["reply"]["id"]:
            if (scope == next_scope or
                    (kind == "selection" and next_scope.get("kind") == "selection"
                     and value == next_scope["quote"] and
                     snapshot["text"].count(next_scope["quote"]) == 1)):
                round_["followed_up"] = True
        if value != previous:
            changes.append({"before": previous, "after": value, "ts": snapshot["ts"],
                            "kind": event["type"], "later_reply": after_reply != round_["reply"]["id"]})
            previous = value
    if changes:
        return "changed"
    if uncertain:
        return "unclear"
    return "unchanged" if observed else "no_later_draft"


def rounds(messages, events, snapshots, dispositions):
    snaps = {s["id"]: s for s in snapshots}
    asks, replies, seen = {}, {}, {}
    observations = []
    for event in events:
        kind = event["type"]
        if kind not in {"ASK_AI", "AI_REPLY", "AI_SEEN", "MAKE_ATTEMPT", "REVISE_ANSWER", "SUBMIT"}:
            continue
        payload = json.loads(event["payload"])
        if kind == "ASK_AI" and payload.get("user_message_id"):
            asks[payload["user_message_id"]] = payload
        if kind == "AI_REPLY" and payload.get("message_id"):
            replies[payload["message_id"]] = payload
        if kind == "AI_SEEN":
            seen[payload["message_id"]] = {**payload, "seq": event["seq"]}
        snapshot = snaps.get(payload.get("snapshot_id"))
        if snapshot and kind != "AI_REPLY":
            observations.append(({**event, "details": payload}, snapshot,
                                 reply_id(payload.get("after_reply_id"))))

    out, by_question = [], {}
    for message in messages:
        mid = message["id"]
        if message["role"] == "user":
            round_ = {"question": message, "ask": asks.get(mid), "number": len(by_question) + 1}
            out.append(round_)
            by_question[mid] = round_
        elif message["role"] == "assistant":
            event = replies.get(mid) or {}
            round_ = by_question.get(event.get("user_message_id"))
            if not round_ and not event.get("user_message_id") and out and not out[-1].get("ask"):
                round_ = out[-1] if not out[-1].get("reply") else None
            if not round_:
                round_ = {}
                out.append(round_)
            round_.update(reply=message, reply_event=event, seen=seen.get(mid),
                          disposition=dispositions.get(mid))

    def visible_replies(mid):
        # Follow what the work page actually displayed. Parallel tabs can receive
        # replies in a different order from the order in which they were saved.
        chain = set()
        while mid in seen and mid not in chain:
            chain.add(mid)
            mid = reply_id(seen[mid].get("after_reply_id"))
        return chain

    by_reply = {}
    for row in sorted(observations, key=lambda row: row[1]["id"]):
        for mid in visible_replies(row[2]):
            by_reply.setdefault(mid, []).append(row)
    for round_ in out:
        mid = (round_.get("reply") or {}).get("id")
        round_["status"] = _round_evidence(round_, by_reply.get(mid, []), snaps)
    return out
