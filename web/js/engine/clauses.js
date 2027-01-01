// Splitting a document into clauses: a port of rag/chunking.py, held to it by
// tools/selftest.mjs.

const NUMBER_WORDS = "One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Eleven|Twelve|Thirteen|Fourteen|"
  + "Fifteen|Sixteen|Seventeen|Eighteen|Nineteen|Twenty";
// "Schedule A", "Exhibit 2", "Annex B": attachments are not part of the clause above them.
const ATTACHMENTS = "(?:Schedule|SCHEDULE|Exhibit|EXHIBIT|Annex|ANNEX|Annexure|ANNEXURE|Appendix|APPENDIX|"
  + "Attachment|ATTACHMENT)\\s+(?:[A-Z]|\\d+|[IVXL]+)\\b";
const KEYWORDS = "(?:(?:Section|SECTION|Sec\\.?|SEC\\.?|Article|ARTICLE|Chapter|CHAPTER|Part|PART|Paragraph|PARAGRAPH|Clause|CLAUSE)\\s+(?:\\d+|[IVXL]+\\b|"
  + `(?:${NUMBER_WORDS}|${NUMBER_WORDS.toUpperCase()})\\b)|${ATTACHMENTS})`;
// What follows a heading's number: punctuation, the end of the line or a capitalised
// title. "Section 4 of the Manual" wrapped onto a new line is a cross-reference.
const HEADING_FOLLOWS = String.raw`(?=[ \t]*(?:[.:\-–—]|\n|$)|[ \t]+["“(A-Z])`;
// "1. SERVICES" or "2. Term and Termination" alone on its line: the heading above "1.1", "1.2"...
const TITLE_WORD = String.raw`[A-Z][A-Za-z&'’/,\-]*`;
const TITLE_PHRASE = String.raw`${TITLE_WORD}(?:[ \t]+(?:and|of|the|or|for|to|in|a|an|on|with|by|at|from|${TITLE_WORD})){0,7}[ \t]*`;
const OWN_LINE_TITLE = `${TITLE_PHRASE}(?=\\n)`;
const BOUNDARY = String.raw`\n\s*(?:${KEYWORDS}${HEADING_FOLLOWS}|\d+\.[ \t]+${OWN_LINE_TITLE}|`
  + String.raw`\d+\.\d+(?:\.\d+)*\.?(?=\s+["“A-Z])(?!\s+(?:Million|Billion|Thousand|Percent)\b))`;
const BARE_HEADING = new RegExp(`^\\s*(?:${KEYWORDS}[^\\n.;]{0,80}|\\d+\\.[ \\t]+${TITLE_PHRASE})$`);
const SUB_NUMBERED = /^\s*(\d+(?:\.\d+)+)\.?\s+(?=["“A-Z])(?:([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$))?/;
const NUMBERED = new RegExp(String.raw`^\s*(Section|Sec\.?|Article|Chapter|Part|Paragraph|Clause|Schedule|Exhibit|Annex|Annexure|Appendix|Attachment)\s+(\d+(?:\.\d+)*|[IVXL]+|${NUMBER_WORDS}|[A-Z])\b(?:\s*[.:\-–—]?\s*([A-Z][^.:\n]{1,60}?)\s*(?=[.:]|\n|$))?`, "i");
const PLAIN_NUMBERED = /^\s*(\d+(?:\.\d+)*)\.\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)/;
// "1) Term", "§ 2 Payment" and "II. FEES": other ways contracts number their headings.
const PAREN_NUMBERED = /^\s*(\(?\d+\))\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)/;
// "(a) Payment." - lettered clauses with a short title.
const LETTERED = /^\s*(\([a-z]\))\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)/;
const SIGN_NUMBERED = /^\s*§+\s*(\d+(?:\.\d+)*)\.?(?:\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$))?/;
const ROMAN_NUMBERED = /^\s*([IVXL]+)\.\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)/;
const MINOR = new Set(["a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"]);

// An unnumbered heading in capitals alone on its line: "PAYMENT OF RENT". The body starts on the
// next line: a capitalised line followed by a blank line is a title page.
const CAPS_LINE = /^[ \t]*([A-Z][A-Z&'’/,\- ]{3,60}?)[ \t]*\n(?=[ \t]*[^\s])/;
const CAPS_HEADING = String.raw`\n[ \t]*[A-Z][A-Z&'’/,\- ]{3,60}[ \t]*(?=\n[ \t]*[^\s])`;

// An unnumbered Title Case heading ("Payment Terms") alone on its line between a blank line and its body,
// as Word's Heading styles export. Three are needed before it counts: a lone capitalised line may be a name.
const TITLE_CASE_WORDS = String.raw`${TITLE_WORD}(?:[ \t]+(?:and|of|the|or|for|to|in|a|an|on|with|by|at|from|${TITLE_WORD})){0,5}`;
const TITLE_CASE_HEADING = String.raw`\n[ \t]*\n[ \t]*${TITLE_CASE_WORDS}[ \t]*(?=\n[ \t]*[^\s])`;
const TITLE_CASE_LINE = new RegExp(String.raw`^[ \t]*(${TITLE_CASE_WORDS})[ \t]*\n(?=[ \t]*[^\s])`);

function capsTitle(words) {
  return words.split(/\s+/).filter(Boolean).map((word, i) => {
    const lower = word.toLowerCase();
    return i && MINOR.has(lower) ? lower : word[0] + lower.slice(1);
  }).join(" ");
}

function isTitle(words) {
  const parts = words.match(/[A-Za-z]+/g) || [];
  return parts.length > 0 && parts.length <= 8
    && parts.every((word) => word[0] === word[0].toUpperCase() || MINOR.has(word));
}

/** The heading a clause opens with, as a citation would name it, or "". */
export function sectionTitle(text) {
  let section = text.trimStart();
  const newline = section.indexOf("\n");
  if (newline > 0 && BARE_HEADING.test(section.slice(0, newline)) && SUB_NUMBERED.test(section.slice(newline + 1))) {
    section = section.slice(newline + 1);
  }
  let match = SUB_NUMBERED.exec(section);
  if (match) return match[2] && isTitle(match[2]) ? `${match[1]} ${match[2]}` : match[1];
  match = NUMBERED.exec(section);
  if (match) {
    const [, kind, number, title] = match;
    const shown = /^[ivxl]+$/i.test(number) ? number.toUpperCase()
      : `${number[0].toUpperCase()}${number.slice(1).toLowerCase()}`;
    const label = `${kind[0].toUpperCase()}${kind.slice(1).toLowerCase()} ${shown}`;
    return title && isTitle(title) ? `${label}. ${title}` : label;
  }
  match = PLAIN_NUMBERED.exec(section);
  if (match && isTitle(match[2])) return `${match[1]}. ${match[2]}`;
  match = PAREN_NUMBERED.exec(section);
  if (match && isTitle(match[2])) {
    // "1) Term" is cited "1. Term"; "(1) Term" keeps its brackets.
    return match[1].startsWith("(") ? `${match[1]} ${match[2]}` : `${match[1].slice(0, -1)}. ${match[2]}`;
  }
  match = ROMAN_NUMBERED.exec(section);
  if (match && isTitle(match[2])) return `${match[1]}. ${match[2]}`;
  match = LETTERED.exec(section);
  if (match && isTitle(match[2])) return `${match[1]} ${match[2]}`;
  match = SIGN_NUMBERED.exec(section);
  if (match) return match[2] && isTitle(match[2]) ? `§ ${match[1]} ${match[2]}` : `§ ${match[1]}`;
  const caps = CAPS_LINE.exec(section);
  if (caps && caps[1].split(/\s+/).length <= 8 && !/^(WHEREAS|IN WITNESS)/.test(caps[1])) return capsTitle(caps[1]);
  const titleCase = TITLE_CASE_LINE.exec(section);
  if (titleCase) return titleCase[1];
  if (section.startsWith("WHEREAS")) return "Recitals";
  return section.startsWith("IN WITNESS WHEREOF") ? "Signatures" : "";
}

// Tried in order; the first that finds at least two headings is used.
const PATTERNS = [BOUNDARY, String.raw`\n\s*\d+\.\s+`,
  String.raw`\n\s*\d+\)\s+(?=[A-Z])`, String.raw`\n\s*§+\s*\d+`, String.raw`\n\s*[IVXL]+\.\s+(?=[A-Z])`,
  String.raw`\n\s*[A-Z]\.\s+`, String.raw`\n\s*\([a-z]\)\s+`,
  String.raw`\n\s*\(\d+\)\s+`, String.raw`\nWHEREAS,`, String.raw`\nNOW THEREFORE,`, String.raw`\nIN WITNESS WHEREOF,`, CAPS_HEADING,
  TITLE_CASE_HEADING];

/** Split text clause by clause. */
export function splitIntoClauses(text) {
  const clean = text.replace(/[ \t\r\f\v]+/g, " ").replace(/^ *#{1,6} +(?=\S)/gm, "")
    .replace(/\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*/g, "$1").replace(/\n\s*\n+/g, "\n\n").trim();
  let positions = [];
  for (const pattern of PATTERNS) {
    positions = [...clean.matchAll(new RegExp(pattern, "g"))].map((match) => match.index);
    if (positions.length >= (pattern === TITLE_CASE_HEADING ? 3 : 2)) break;
  }

  if (positions.length < 2) {
    // No clause structure: fall back to paragraphs, then to the whole text.
    const paragraphs = clean.split(/\n{2,}/).map((part) => part.trim()).filter(Boolean);
    return paragraphs.length ? paragraphs : [clean];
  }

  const sections = [];
  const preamble = clean.slice(0, positions[0]).trim();
  if (preamble) sections.push(preamble);
  positions.forEach((start, index) => {
    const end = index + 1 < positions.length ? positions[index + 1] : clean.length;
    const body = clean.slice(start, end).trim();
    if (body) sections.push(body);
  });

  // A heading with no text of its own belongs to the clause it introduces.
  const joined = [];
  let pending = "";
  for (const section of sections) {
    if (BARE_HEADING.test(section)) pending += `${section}\n`;
    else {
      joined.push(pending + section);
      pending = "";
    }
  }
  if (pending) joined.push(pending.trim());
  return joined;
}
