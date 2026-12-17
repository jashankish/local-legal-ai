// Key dates as an iCalendar file: a port of rag/ics.py, held to it by tools/selftest.mjs.

const REMINDER_DAYS = 14;
const SUMMARY_CHARS = 80;
const encoder = new TextEncoder();

const escapeText = (text) => text.replaceAll("\\", "\\\\").replaceAll(";", "\\;")
  .replaceAll(",", "\\,").replaceAll("\n", "\\n");

/** Lines may be at most 75 octets; continuations start with a space. */
function fold(line) {
  const pieces = [];
  let current = "";
  let size = 0;
  let limit = 75;
  for (const char of line) {
    const width = encoder.encode(char).length;
    if (size + width > limit) {
      pieces.push(current);
      current = "";
      size = 0;
      limit = 74;
    }
    current += char;
    size += width;
  }
  pieces.push(current);
  return pieces.join("\r\n ");
}

function identity(entry) {
  let value = 0xcbf29ce484222325n;
  for (const byte of encoder.encode(`${entry.document_id}|${entry.date}|${entry.text}`)) {
    value = BigInt.asUintN(64, (value ^ BigInt(byte)) * 0x100000001b3n);
  }
  return `${value.toString(16).padStart(16, "0")}@local-legal-ai`;
}

const compact = (date) => date.toISOString().slice(0, 10).replaceAll("-", "");

export function toIcs(entries, calendarName, stamp = new Date()) {
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Local Legal AI//Key dates//EN",
    "CALSCALE:GREGORIAN", `X-WR-CALNAME:${escapeText(calendarName)}`];
  const dtstamp = `${stamp.toISOString().slice(0, 19).replace(/[-:]/g, "")}Z`;
  const seen = new Set();
  for (const entry of entries) {
    const uid = identity(entry);
    if (seen.has(uid)) continue;
    seen.add(uid);
    const day = new Date(`${entry.date}T00:00:00Z`);
    const next = new Date(day.getTime() + 86400000);
    let short = entry.text;
    if ([...short].length > SUMMARY_CHARS) {
      const cut = [...short].slice(0, SUMMARY_CHARS).join("");
      short = `${cut.includes(" ") ? cut.slice(0, cut.lastIndexOf(" ")) : cut}…`;
    }
    const where = [entry.filename, entry.section].filter(Boolean).join(" · ");
    lines.push(
      "BEGIN:VEVENT",
      `UID:${uid}`,
      `DTSTAMP:${dtstamp}`,
      `DTSTART;VALUE=DATE:${compact(day)}`,
      `DTEND;VALUE=DATE:${compact(next)}`,
      `SUMMARY:${escapeText(short)}`,
      `DESCRIPTION:${escapeText(`${entry.text}\n${where}`)}`,
      "TRANSP:TRANSPARENT",
      "BEGIN:VALARM",
      "ACTION:DISPLAY",
      `DESCRIPTION:${escapeText(short)}`,
      `TRIGGER:-P${REMINDER_DAYS}D`,
      "END:VALARM",
      "END:VEVENT",
    );
  }
  lines.push("END:VCALENDAR");
  return lines.map((line) => `${fold(line)}\r\n`).join("");
}
