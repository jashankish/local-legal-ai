"""Ratings on answers: which questions the library answers badly.

One rating per question, given by the person who asked it. The question is
copied alongside the rating so a low-rated answer can still be examined after
usage analytics have been cleaned up.
"""

from datetime import datetime
from typing import Any, Dict, Optional

from backend import store

RATINGS = {"helpful": 1.0, "unhelpful": -1.0}
MAX_NOTE = 1000


def save(query_id: str, username: str, rating: str, note: Optional[str], question: str) -> Dict[str, Any]:
    """Record or replace the rating of one answer."""
    record = {"query_id": query_id, "username": username, "rating": rating,
              "note": (note or "").strip()[:MAX_NOTE] or None, "question": question,
              "rated_at": datetime.utcnow().isoformat(timespec="seconds")}
    columns = list(record)
    store.execute(
        f"INSERT INTO answer_feedback ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))}) "
        "ON CONFLICT(query_id) DO UPDATE SET rating=excluded.rating, note=excluded.note, "
        "rated_at=excluded.rated_at",
        list(record.values()),
    )
    return record


def summary(limit: int = 50) -> Dict[str, Any]:
    """Totals, and the most recent unhelpful answers for review."""
    counts = {row["rating"]: row["n"] for row in
              store.query("SELECT rating, COUNT(*) AS n FROM answer_feedback GROUP BY rating")}
    unhelpful = store.query("SELECT * FROM answer_feedback WHERE rating = 'unhelpful' "
                            "ORDER BY rated_at DESC, query_id LIMIT ?", (limit,))
    return {"helpful": counts.get("helpful", 0), "unhelpful": counts.get("unhelpful", 0),
            "needs_review": unhelpful}
