"""Compare two versions of a document clause by clause.

Clauses are matched by heading (so renumbering doesn't count as a change) and
then by wording. Each pair is unchanged, changed, added or removed; changed
clauses carry a word-level diff and the figures that differ, which is usually
what a reviewer is looking for first.
"""

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

from rag.legal_insights import DATE, DURATION, MONEY, PERCENT
from rag.obligations import _values, _without_heading

# Below this share of common words, two untitled or differently titled clauses are unrelated.
SIMILAR = 0.5


def _heading_name(title: Optional[str]) -> str:
    """"Section 8. Early Termination" -> "early termination", so renumbering still matches."""
    if not title:
        return ""
    return re.sub(r"^(?:(?:section|article|chapter|part|clause)\s+)?[\divxl.]+\.?\s*", "",
                  title.strip().lower())


def _prepare(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    prepared = []
    for section in sections:
        body = re.sub(r"\s+", " ", _without_heading(section["text"], section.get("title"))).strip()
        prepared.append({"title": section.get("title"), "name": _heading_name(section.get("title")),
                         "text": body, "words": body.split()})
    return prepared


def _score(before: Dict, after: Dict) -> Optional[float]:
    """How alike two clauses are, or None if they can't be the same clause."""
    same_name = bool(before["name"]) and before["name"] == after["name"]
    matcher = SequenceMatcher(None, before["words"], after["words"], autojunk=False)
    # quick_ratio is a cheap upper bound: most pairs are ruled out without a full diff.
    if not same_name and matcher.quick_ratio() < SIMILAR:
        return None
    ratio = matcher.ratio()
    return same_name + ratio if same_name or ratio >= SIMILAR else None


def _align(old: List[Dict], new: List[Dict]) -> Dict[int, int]:
    """Best one-to-one pairing {new index: old index}, strongest matches first."""
    candidates = []
    for i, before in enumerate(old):
        for j, after in enumerate(new):
            score = _score(before, after)
            if score is not None:
                candidates.append((score, -abs(i - j), i, j))
    pairs: Dict[int, int] = {}
    used = set()
    for _, _, i, j in sorted(candidates, reverse=True):
        if i not in used and j not in pairs:
            pairs[j] = i
            used.add(i)
    return pairs


def _segments(before: List[str], after: List[str]) -> List[Dict[str, str]]:
    """The new wording as runs of same / removed / added words."""
    runs = []
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag == "equal":
            runs.append({"op": "same", "text": " ".join(before[i1:i2])})
            continue
        if i2 > i1:
            runs.append({"op": "removed", "text": " ".join(before[i1:i2])})
        if j2 > j1:
            runs.append({"op": "added", "text": " ".join(after[j1:j2])})
    return runs


def _figure_changes(before: str, after: str) -> Dict[str, List[str]]:
    def figures(text):
        found: List[str] = []
        for pattern in (MONEY, PERCENT, DURATION, DATE):
            found += _values(pattern, text)
        return found

    old, new = figures(before), figures(after)
    return {"removed": [v for v in old if v not in new], "added": [v for v in new if v not in old]}


def compare(old_sections: List[Dict[str, Any]], new_sections: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Clause-level changes from `old_sections` to `new_sections`, in the new document's order."""
    old, new = _prepare(old_sections), _prepare(new_sections)
    pairs = _align(old, new)
    matched = {i: j for j, i in pairs.items()}

    def entry(status, before=None, after=None):
        old_text, new_text = (before or {}).get("text", ""), (after or {}).get("text", "")
        record = {
            "status": status,
            "old_title": (before or {}).get("title"),
            "new_title": (after or {}).get("title"),
            "old_text": old_text,
            "new_text": new_text,
        }
        if status == "changed":
            record["segments"] = _segments(before["words"], after["words"])
            record["figures"] = _figure_changes(old_text, new_text)
        return record

    changes = []
    removed = [i for i in range(len(old)) if i not in matched]
    for j, after in enumerate(new):
        i = pairs.get(j)
        if i is None:
            changes.append(entry("added", after=after))
            continue
        # Deleted clauses are shown where they used to sit: before the next survivor.
        while removed and removed[0] < i:
            changes.append(entry("removed", before=old[removed.pop(0)]))
        status = "unchanged" if old[i]["words"] == after["words"] else "changed"
        changes.append(entry(status, before=old[i], after=after))
    changes += [entry("removed", before=old[i]) for i in removed]

    summary = {status: sum(1 for c in changes if c["status"] == status)
               for status in ("changed", "added", "removed", "unchanged")}
    return {"summary": summary, "changes": changes}
