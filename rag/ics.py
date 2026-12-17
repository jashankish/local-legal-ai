"""Key dates as an iCalendar file (RFC 5545), for any calendar application.

Each date becomes an all-day event with a reminder two weeks before. The event
identity depends only on the document, date and wording, so importing the file
again updates events instead of duplicating them.

web/js/engine/ics.js is a port; tools/selftest.mjs holds the two together.
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

REMINDER_DAYS = 14
SUMMARY_CHARS = 80


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines may be at most 75 octets; continuations start with a space."""
    pieces, current, size, limit = [], "", 0, 75
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            pieces.append(current)
            current, size, limit = "", 0, 74
        current += char
        size += width
    pieces.append(current)
    return "\r\n ".join(pieces)


def _identity(entry: Dict[str, Any]) -> str:
    """FNV-1a, so the browser port can compute the same value without a crypto API."""
    value = 0xcbf29ce484222325
    for byte in f"{entry['document_id']}|{entry['date']}|{entry['text']}".encode("utf-8"):
        value = ((value ^ byte) * 0x100000001b3) % (1 << 64)
    return f"{value:016x}@local-legal-ai"


def to_ics(entries: Iterable[Dict[str, Any]], calendar_name: str, stamp: Optional[datetime] = None) -> str:
    stamp = stamp or datetime.now(timezone.utc)
    lines: List[str] = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Local Legal AI//Key dates//EN",
                        "CALSCALE:GREGORIAN", f"X-WR-CALNAME:{_escape(calendar_name)}"]
    seen = set()
    for entry in entries:
        identity = _identity(entry)
        if identity in seen:
            continue
        seen.add(identity)
        day = date.fromisoformat(entry["date"])
        text = entry["text"]
        short = text if len(text) <= SUMMARY_CHARS else text[:SUMMARY_CHARS].rsplit(" ", 1)[0] + "…"
        where = " · ".join(part for part in (entry.get("filename"), entry.get("section")) if part)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{identity}",
            f"DTSTAMP:{stamp.strftime('%Y%m%dT%H%M%SZ')}",
            f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_escape(short)}",
            f"DESCRIPTION:{_escape(text + chr(10) + where)}",
            "TRANSP:TRANSPARENT",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_escape(short)}",
            f"TRIGGER:-P{REMINDER_DAYS}D",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(_fold(line) + "\r\n" for line in lines)
