"""Keyword (BM25) ranking to sit beside the vector search.

The embedding model is small, and misses clauses that plainly answer a question
("how quickly must a breach be reported?"). Keyword ranking finds those; the
vector search finds paraphrases that share no words. The two rankings are
combined by reciprocal rank fusion. Tokens, stemming and synonyms follow
web/js/engine/retrieval.js.

The index is held in memory and rebuilt after documents change.
"""

import math
import re
import threading
from collections import Counter
from typing import Any, Dict, List, Optional

STOP_WORDS = frozenset((
    "a an the and or but if then than that this these those of in on at to for from by with without "
    "is are was were be been being am do does did doing have has had having will would shall should "
    "may might must can could as it its it's they them their there here what which who whom whose "
    "when where why how all any both each few more most other some such no nor not only own same so "
    "too very s t just don now i you he she we us our your my me").split())

# Plain-English words and the contract words that answer them.
SYNONYMS = {
    "cost": "fee fees price payment", "pay": "payment fee invoice retainer", "salary": "compensation base pay",
    "cancel": "terminate termination", "quit": "terminate termination resign",
    "end": "terminate termination expiration", "break": "terminate breach",
    "secret": "confidential confidentiality", "nda": "confidential confidentiality disclosure",
    "rent": "rent lease base", "late": "late overdue default", "sue": "dispute arbitration claim liability",
    "law": "governing governed jurisdiction", "fired": "terminated termination cause severance",
    "notice": "notice written days", "renew": "renewal renews successive term",
    "owner": "landlord licensor company", "bonus": "bonus compensation incentive",
    "report": "notify notice", "reported": "notify notice", "vacation": "paid time off leave",
}
_SUFFIXES = ("ations", "ation", "ated", "ates", "ate", "ments", "ment", "ities", "ity", "ing", "ies", "es", "ed", "s")

K1, B = 1.5, 0.75
# Extra weight when the question names the document, category or heading itself.
TITLE_BOOST = 0.6
RRF_K = 60
# The keyword ranking counts double: at equal weight a clause only it finds
# stays behind several the embedding model merely half-likes.
KEYWORD_WEIGHT = 2.0


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[:-len(suffix)]
    return word


def tokenize(text: str) -> List[str]:
    words = re.findall(r"[a-z][a-z'-]+", (text or "").lower())
    return [_stem(w) for w in words if len(w) > 2 and w not in STOP_WORDS]


_EXPANSIONS = {_stem(key): [_stem(v) for v in values.split()] for key, values in SYNONYMS.items()}


def matches(metadata: Dict[str, Any], where: Optional[Dict[str, Any]]) -> bool:
    """The subset of ChromaDB's `where` language the app can apply itself."""
    for key, wanted in (where or {}).items():
        if key == "$and":
            ok = all(matches(metadata, part) for part in wanted)
        elif key == "$or":
            ok = any(matches(metadata, part) for part in wanted)
        elif key.startswith("$"):
            raise ValueError(f"Unsupported filter operator {key}")
        elif isinstance(wanted, dict):
            operators = {"$eq": lambda a, b: a == b, "$ne": lambda a, b: a != b,
                         "$in": lambda a, b: a in b, "$nin": lambda a, b: a not in b}
            if not set(wanted) <= set(operators):
                raise ValueError(f"Unsupported filter operator in {wanted}")
            ok = all(operators[op](metadata.get(key), value) for op, value in wanted.items())
        else:
            ok = metadata.get(key) == wanted
        if not ok:
            return False
    return True


class KeywordIndex:
    def __init__(self, ids: List[str], documents: List[str], metadatas: List[Dict[str, Any]]):
        self.ids, self.documents = ids, documents
        self.metadatas = [m or {} for m in metadatas]
        self.counts, self.titles = [], []
        frequency: Counter = Counter()
        for text, metadata in zip(documents, self.metadatas):
            # Every agreement has a governing-law clause: the title, category and
            # heading are what let a question name the one it means.
            context = " ".join(str(metadata.get(k) or "") for k in ("source", "category", "section_title"))
            self.titles.append(set(tokenize(context.replace("_", " "))))
            counts = Counter(tokenize(f"{context.replace('_', ' ')} {text}"))
            self.counts.append(counts)
            frequency.update(counts.keys())
        self.lengths = [sum(c.values()) for c in self.counts]
        self.average = (sum(self.lengths) / len(self.lengths)) if self.lengths else 1.0
        total = len(self.counts)
        self.idf = {term: math.log(1 + (total - n + 0.5) / (n + 0.5)) for term, n in frequency.items()}

    def search(self, question: str, limit: int, where: Optional[Dict[str, Any]] = None) -> List[int]:
        """Positions of the best-matching passages, best first."""
        terms = tokenize(question)
        weights = {term: 1.0 for term in terms}
        for term in terms:
            for synonym in _EXPANSIONS.get(term, []):
                weights.setdefault(synonym, 0.5)
        scored = []
        for position, counts in enumerate(self.counts):
            score = 0.0
            for term, weight in weights.items():
                tf = counts.get(term)
                if tf:
                    norm = K1 * (1 - B + B * self.lengths[position] / self.average)
                    score += weight * self.idf[term] * tf * (K1 + 1) / (tf + norm)
                    if term in self.titles[position]:
                        score += TITLE_BOOST * weight * self.idf[term]
            if score > 0 and matches(self.metadatas[position], where):
                scored.append((-score, self.ids[position], position))
        return [position for _, _, position in sorted(scored)[:limit]]


_lock = threading.Lock()
_generation = 0
_cached = (None, None)  # (key, index)


def invalidate() -> None:
    """Call after passages are added, removed or re-tagged."""
    global _generation
    with _lock:
        _generation += 1


def index_for(collection) -> KeywordIndex:
    global _cached
    with _lock:
        key = (id(collection), _generation, collection.count())
        if _cached[0] != key:
            stored = collection.get(include=["documents", "metadatas"])
            _cached = (key, KeywordIndex(stored.get("ids", []), stored.get("documents", []),
                                         stored.get("metadatas", [])))
        return _cached[1]


def fuse(*rankings: List[str], weights: Optional[List[float]] = None) -> List[str]:
    """Reciprocal rank fusion: ids near the top of either list come first."""
    scores: Dict[str, float] = {}
    for number, ranking in enumerate(rankings):
        weight = weights[number] if weights else 1.0
        for rank, item in enumerate(ranking):
            scores[item] = scores.get(item, 0.0) + weight / (RRF_K + rank + 1)
    return sorted(scores, key=lambda item: -scores[item])
