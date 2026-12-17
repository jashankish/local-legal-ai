"""Client matters: the engagement a document belongs to.

Matters organise, they do not restrict: every signed-in user can see every
matter and its documents. A matter tags documents (in the registry and on each
indexed passage) so the library can be filtered and a question can be limited
to one engagement.
"""

import re
import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from backend import store

STATUSES = ("open", "closed")
# References name inbox folders (inbox/matters/<reference>/), so keep them path-safe.
REFERENCE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
MAX_LENGTHS = {"name": 120, "client": 120, "notes": 2000}

_SELECT = ("SELECT m.*, COUNT(d.document_id) AS document_count "
           "FROM matters m LEFT JOIN documents d ON d.matter_id = m.matter_id ")


class MatterError(ValueError):
    """A request the matter records cannot satisfy; `status_code` is the HTTP equivalent."""

    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _clean(field: str, value: Optional[str], required: bool = False) -> Optional[str]:
    value = (value or "").strip()
    if not value:
        if required:
            raise MatterError(f"Matter {field} is required")
        return None
    if len(value) > MAX_LENGTHS[field]:
        raise MatterError(f"Matter {field} is limited to {MAX_LENGTHS[field]} characters")
    return value


def _check_reference(reference: str, matter_id: Optional[str] = None) -> str:
    if not REFERENCE_PATTERN.fullmatch(reference):
        raise MatterError("Reference must be 1-40 letters, digits, '.', '_' or '-', "
                          "starting with a letter or digit")
    clash = store.query_one("SELECT matter_id FROM matters WHERE lower(reference) = lower(?)", (reference,))
    if clash and clash["matter_id"] != matter_id:
        raise MatterError(f"Another matter already uses the reference {reference}", 409)
    return reference


def _next_reference() -> str:
    numbers = [int(row["reference"][2:]) for row in store.query("SELECT reference FROM matters")
               if re.fullmatch(r"(?i)M-\d+", row["reference"])]
    return f"M-{max(numbers, default=0) + 1:04d}"


def create(name: str, client: Optional[str] = None, reference: Optional[str] = None,
           notes: Optional[str] = None, opened_date: Optional[str] = None,
           created_by: Optional[str] = None) -> Dict[str, Any]:
    reference = (reference or "").strip()
    if opened_date:
        try:
            opened_date = date.fromisoformat(opened_date).isoformat()
        except ValueError:
            raise MatterError("Opened date must be YYYY-MM-DD")
    matter_id = uuid.uuid4().hex[:12]
    store.execute(
        "INSERT INTO matters (matter_id, name, client, reference, status, opened_date, notes, "
        "created_by, created_at) VALUES (?, ?, ?, ?, 'open', ?, ?, ?, ?)",
        (matter_id, _clean("name", name, required=True), _clean("client", client),
         _check_reference(reference) if reference else _next_reference(),
         opened_date or date.today().isoformat(), _clean("notes", notes),
         created_by, datetime.utcnow().isoformat()),
    )
    return require(matter_id)


def update(matter_id: str, changes: Dict[str, Any]) -> Dict[str, Any]:
    """Apply the given fields; anything absent or None is left as it was."""
    require(matter_id)
    values: Dict[str, Any] = {}
    for field in ("name", "client", "notes"):
        if changes.get(field) is not None:
            values[field] = _clean(field, changes[field], required=field == "name")
    if changes.get("reference") is not None:
        values["reference"] = _check_reference(changes["reference"].strip(), matter_id)
    if changes.get("status") is not None:
        if changes["status"] not in STATUSES:
            raise MatterError(f"Status must be one of: {', '.join(STATUSES)}")
        values["status"] = changes["status"]
    if values:
        assignments = ", ".join(f"{field} = ?" for field in values)
        store.execute(f"UPDATE matters SET {assignments} WHERE matter_id = ?",
                      [*values.values(), matter_id])
    return require(matter_id)


def remove(matter_id: str) -> Dict[str, Any]:
    matter = require(matter_id)
    if matter["document_count"]:
        raise MatterError(f"{matter['reference']} still has {matter['document_count']} document(s). "
                          "Move or delete them first, or close the matter instead.", 409)
    store.execute("DELETE FROM matters WHERE matter_id = ?", (matter_id,))
    return matter


def get(matter_id: str) -> Optional[Dict[str, Any]]:
    return store.query_one(_SELECT + "WHERE m.matter_id = ? GROUP BY m.matter_id", (matter_id,))


def require(matter_id: str) -> Dict[str, Any]:
    matter = get(matter_id)
    if matter is None:
        raise MatterError("Matter not found", 404)
    return matter


def require_open(matter_id: str) -> Dict[str, Any]:
    """For filing documents: closed matters accept nothing new."""
    matter = require(matter_id)
    if matter["status"] != "open":
        raise MatterError(f"Matter {matter['reference']} is closed; reopen it to add documents")
    return matter


def find_by_reference(reference: str) -> Optional[Dict[str, Any]]:
    return store.query_one(_SELECT + "WHERE lower(m.reference) = lower(?) GROUP BY m.matter_id",
                           (reference,))


def all_matters() -> List[Dict[str, Any]]:
    """Open matters first, then by reference."""
    return store.query(_SELECT + "GROUP BY m.matter_id "
                       "ORDER BY m.status != 'open', lower(m.reference)")
