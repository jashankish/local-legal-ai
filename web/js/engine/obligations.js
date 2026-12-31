// Obligations and key dates: who must do what, by when, for how much.
//
// A port of rag/obligations.py so the demo builds the same table the product
// does, including for a document the visitor uploads. tools/selftest.mjs
// compares it row for row with the Python output in web/demo/obligations.json.

import { DATE, DURATION, GOVERNING_LAW, MONEY, ORG_SUFFIX, PERCENT } from "./insights.js";

const ROLES =
  "Landlord|Tenant|Client|Provider|Company|Employee|Employer|Licensor|Licensee|Buyer|Purchaser|" +
  "Seller|Lender|Borrower|Contractor|Consultant|Vendor|Supplier|Customer|Guarantor|Lessor|Lessee|" +
  "Recipient|Discloser|Receiving Party|Disclosing Party";
// "either" -> "[Ee][Ii]...": only parts of the party pattern ignore case.
const anyCase = (words) => words.replace(/[a-z]/g, (c) => `[${c.toUpperCase()}${c}]`);
// (the "Distributor") - how an agreement names the parties it is between.
const DEFINED = /\(\s*(?:the\s+|each,?\s+(?:a|an)\s+)?["“]([A-Z][A-Za-z\- ]{1,30}?)["”]\s*\)/g;
const NOT_PARTIES = new Set(["Agreement", "Lease", "Contract", "Term", "Effective Date", "Services", "Software",
  "Premises", "Property", "Goods", "Products", "Equipment", "Work", "Fee", "Deposit", "Notice", "License",
  "Order", "Plan", "Policy", "Territory", "Business", "Party", "Parties", "SOW", "Statement of Work",
  "Confidential Information"]);

/** The usual contract roles, plus the names this document gives its own parties. */
function partyPattern(sections) {
  const defined = sections.filter((section) => section.text.includes(" between "))
    .flatMap((section) => [...section.text.matchAll(DEFINED)].map((match) => match[1]))
    .filter((name) => !NOT_PARTIES.has(name));
  const names = [ROLES, ROLES.toUpperCase(), ...new Set(defined)].join("|");
  return new RegExp(
    `\\b(?:${names})\\b` +
    `|\\b(?:${anyCase("either|each|neither|the other|the receiving|the disclosing|both")}) (?:${anyCase("party|parties")})\\b` +
  `|\\b${anyCase("the parties")}\\b` +
  `|\\b(?:[A-Z][A-Za-z&'\\-]+\\s){1,5}${ORG_SUFFIX}`,
    "g",
  );
}

const MODALS = [
  ["Prohibition", new RegExp(String.raw`\b(?:shall|may|must|will) not\b|\bneither party\b.*?\b(?:shall|may|will)\b`
    + String.raw`|\b(?:is|are) (?:not (?:permitted|allowed) to|(?:prohibited|forbidden|barred|restricted) from)\b`
    + String.raw`|\b(?:agrees?|undertakes?|covenants?|promises) not to\b`
    + String.raw`|\bin no event (?:shall|will) (?:(?:\w+ ){1,2}(?:party|parties)|${ROLES})\b`, "i")],
  ["Right", /\b(?:shall|will) (?:receive|be entitled)\b/i],
  ["Obligation", /\b(?:shall|must|(?<!at )(?<!at-)will|agrees to|covenants to|undertakes to)\b|\b(?:is|are) (?:required to|responsible for|obligated to|obliged to|due)\b|(?<!not )(?<!n't )\b(?:has|have|needs?) to\b|\b(?:is|are) to (?!the\b|be (?:deemed|construed|read|interpreted|governed)\b)/i],
  ["Right", /\bmay\b|\b(?:is|are) (?:entitled to|eligible for|permitted to|allowed to)\b|\b(?:has|have) the right to\b/i],
];

const CATEGORIES = [
  ["Confidentiality", /confidential|disclos/i],
  ["Liability", /liab|indemnif|hold harmless|damages/i],
  ["Termination", /terminat|non-renewal|renews?\b|severance|expir/i],
  ["Restriction", /solicit|compete|assign|sublet|subcontract|use the premises/i],
  ["Payment", /\bpa(?:y|id(?! (?:leave|vacation|time off|holidays?|sick|parental|maternity|paternity))|yment|yable)|\bfees?\b|\brent\b|salary|retainer|invoic|deposit|billed|interest|bonus|rebate|purchase price|[$€£]/i],
  ["Notice", /\bnotices?\b|notif/i],
];

/** What the sentence itself is about; the heading only decides when the sentence says nothing.
 * CATEGORIES is in priority order. */
function categoryOf(sentence, title, kind) {
  for (const text of [sentence, title || ""]) {
    const hit = CATEGORIES.find(([, pattern]) => pattern.test(text));
    if (hit) return hit[0];
    // "Licensee shall not reverse engineer the Software" under a "Payment" heading is a restriction.
    if (text === sentence && kind === "Prohibition") return "Restriction";
  }
  return "Other";
}

const ABBREVIATIONS = ["Inc.", "Corp.", "Co.", "Ltd.", "No.", "Nos.", "U.S.", "e.g.", "i.e.", "Mr.", "Ms.",
  "Mrs.", "Dr.", "St.", "v.", "Sec.", "Art.", "p.m.", "a.m.", "U.K.", "L.L.C.", "L.P.",
  "Prof.", "Jr.", "Sr.", "Messrs.", "Ave."];
const SENTENCE_END = /(?<=[.!?])\s+(?=[A-Z("“])|(?<=;)\s+/;

export function splitSentences(text) {
  const sentences = [];
  for (const piece of text.replace(/\s+/g, " ").trim().split(SENTENCE_END)) {
    const previous = sentences[sentences.length - 1];
    if (previous && ABBREVIATIONS.some((abbreviation) => previous.endsWith(abbreviation))) {
      sentences[sentences.length - 1] += ` ${piece}`;
    } else if (piece) sentences.push(piece);
  }
  return sentences;
}

// "ARTICLE V - LIMITATION OF LIABILITY" sitting in front of its first sub-clause.
const ARTICLE_LEAD = /^\s*(?:(?:Section|SECTION|Sec\.?|SEC\.?|Article|ARTICLE|Chapter|CHAPTER|Part|PART|Paragraph|PARAGRAPH)\s+(?:\d+|[IVXL]+)\b[\s.:\-–—]*|\d+\.\s+)(?:[A-Za-z&,'/]+\s+){0,8}?(?=\d+\.\d+)/;

export function withoutHeading(clause, title) {
  const text = clause.replace(ARTICLE_LEAD, "");
  if (!title) return text;
  const words = (title.match(/\w+/g) || []).join("[\\s.:\\-–—]*");
  const lead = text.match(new RegExp(`^\\s*${words}\\s*[.:]?\\s*`, "i"));
  // A heading is followed by punctuation, a line break or a new sentence; "Liability is capped..." stays whole.
  if (!lead || /[a-z]/.test(text.charAt(lead[0].length))) return text;
  return text.slice(lead[0].length);
}

export const values = (pattern, sentence) => [...new Set([...sentence.matchAll(pattern)]
  .map((match) => match[0].replace(/^[ ,.;]+|[ ,.;]+$/g, "")))];

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
  "september", "october", "november", "december"];

function monthNumber(word) {
  const key = word.toLowerCase().slice(0, 3);
  return MONTHS.findIndex((name) => name.slice(0, 3) === key) + 1;
}

function isoDate(raw) {
  // "March 3rd, 2027" and "3rd of March, 2027" read as "March 3, 2027" and "3 March 2027".
  let value = raw.replace(/(?<=\d)(?:st|nd|rd|th)\b/g, "");
  if (/^\d/.test(value)) value = value.replace(/\b(?:day\s+)?of\s+/, "").replace(",", "");
  // "Dec. 31 2027" and "31 Sept 2027": the same readings with the month abbreviated and commas optional.
  value = value.replace(/^([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})$/, "$1 $2, $3")
    .replace(/^(\d{1,2}) ([A-Za-z]{3,9})\.?,? (\d{4})$/, "$1 $2 $3");
  let month; let day; let year;
  let parts = value.match(/^([A-Za-z]+) (\d{1,2}), (\d{4})$/);
  if (parts) [month, day, year] = [monthNumber(parts[1]), +parts[2], +parts[3]];
  else if ((parts = value.match(/^(\d{1,2}) ([A-Za-z]+) (\d{4})$/))) {
    [day, month, year] = [+parts[1], monthNumber(parts[2]), +parts[3]];
  } else if ((parts = value.match(/^(\d{4})-(\d{2})-(\d{2})$/))) {
    [year, month, day] = [+parts[1], +parts[2], +parts[3]];
  } else if ((parts = value.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/))) {
    // "31/12/2027" can only be day first; "03/04/2027" is read the US way.
    [month, day, year] = +parts[1] > 12 && +parts[2] <= 12
      ? [+parts[2], +parts[1], +parts[3]] : [+parts[1], +parts[2], +parts[3]];
  } else if ((parts = value.match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})$/))) {
    // "31.12.2027": written with dots, a date is day first.
    [day, month, year] = [+parts[1], +parts[2], +parts[3]];
  } else return null;
  const date = new Date(Date.UTC(year, month - 1, day));
  const valid = month > 0 && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return valid ? date.toISOString().slice(0, 10) : null;
}

/** The earliest modal decides the kind; a tie goes to the one listed first. */
function kindOf(sentence) {
  let best = null;
  MODALS.forEach(([kind, pattern]) => {
    const match = pattern.exec(sentence);
    if (!match || (best && best.index <= match.index)) return;
    const inside = /^(neither|in no event)/i.test(match[0]);
    best = { index: match.index, kind, subjectEnd: inside ? match.index + match[0].length : match.index };
  });
  return best || { kind: null, subjectEnd: 0 };
}

function partyOf(subject, pattern) {
  const matches = [...subject.matchAll(pattern)];
  if (!matches.length) return null;
  const name = matches[matches.length - 1][0];
  if (name === name.toUpperCase()) {
    return name.toLowerCase().replace(/\b[a-z]/g, (letter) => letter.toUpperCase());
  }
  return name[0].toUpperCase() + name.slice(1);
}

/** `sections` is [{title, text}] in document order. */
export function extractObligations(sections) {
  const obligations = [];
  const dates = [];
  const laws = [];
  const seen = new Set();
  const parties = partyPattern(sections);
  for (const { title = null, text } of sections) {
    for (const match of text.matchAll(GOVERNING_LAW)) laws.push(`${match[1]} of ${match[2]}`);
    for (const sentence of splitSentences(withoutHeading(text, title))) {
      if (sentence.length < 20 || seen.has(sentence)) continue;
      seen.add(sentence);
      const amounts = values(MONEY, sentence);
      const rates = values(PERCENT, sentence);
      const periods = values(DURATION, sentence);
      const days = values(DATE, sentence);
      for (const value of days) {
        const iso = isoDate(value);
        if (iso) dates.push({ date: iso, text: sentence, section: title || null });
      }

      const { kind, subjectEnd } = kindOf(sentence);
      const hasValues = Boolean(amounts.length || rates.length || periods.length || days.length);
      if (kind !== "Obligation" && kind !== "Prohibition" && !hasValues) continue;
      if (/^(WHEREAS|NOW THEREFORE|IN WITNESS)/.test(sentence) ||
          (!title && /\b(?:entered into|made(?: effective)?) (?:on|as of)\b/.test(sentence))) continue;
      const party = kind ? partyOf(sentence.slice(0, subjectEnd), parties) : null;
      const category = categoryOf(sentence, title, kind);
      obligations.push({
        party,
        type: kind || "Term",
        category,
        text: sentence,
        amounts,
        rates,
        periods,
        dates: days,
        section: title || null,
        confidence: party && hasValues ? "high" : party || hasValues ? "medium" : "low",
      });
    }
  }
  dates.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  return { obligations, key_dates: dates, governing_law: [...new Set(laws)] };
}

/** A document's clauses from its passages, keeping the overlap of a long clause once. */
export function sectionsFromPassages(passages) {
  const sections = [];
  for (const passage of [...passages].sort((a, b) => (a.id < b.id ? -1 : 1))) {
    const title = passage.section || null;
    const last = sections[sections.length - 1];
    if (last && title && last.title === title) {
      const head = last.text.split(/\s+/);
      const tail = passage.text.split(/\s+/);
      let size = Math.min(head.length, tail.length);
      while (size > 0 && head.slice(-size).join(" ") !== tail.slice(0, size).join(" ")) size -= 1;
      last.text = head.concat(tail.slice(size)).join(" ");
    } else sections.push({ title, text: passage.text });
  }
  // Page-break markers from PDF extraction are not part of any clause.
  for (const section of sections) {
    section.text = section.text.replace(/\[Page \d+(?: [^\]]*)?\]/g, " ").split(/\s+/).filter(Boolean).join(" ");
  }
  return sections.filter((section) => section.text);
}
