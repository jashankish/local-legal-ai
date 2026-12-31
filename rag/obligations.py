"""Obligations and key dates: who must do what, by when, for how much.

Deterministic and clause by clause: a sentence qualifies because of the words in
it, every row quotes that sentence and names its section, and nothing is
inferred beyond the text. It works with no language model. It is an index into
the document for a reviewing lawyer, not a substitute for reading it.
"""

import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from rag.legal_insights import DATE, DURATION, GOVERNING_LAW, MONEY, ORG_SUFFIX, PERCENT

_ROLES = (
    "Landlord|Tenant|Client|Provider|Company|Employee|Employer|Licensor|Licensee|Buyer|Purchaser|"
    "Seller|Lender|Borrower|Contractor|Consultant|Vendor|Supplier|Customer|Guarantor|Lessor|Lessee|"
    "Recipient|Discloser|Receiving Party|Disclosing Party"
)
_PARTY_PATTERN = (
    r"|\b(?i:either|each|neither|the other|the receiving|the disclosing|both) (?i:party|parties)\b"
    r"|\b(?i:the parties)\b"
    rf"|\b(?:[A-Z][A-Za-z&'\-]+\s){{1,5}}{ORG_SUFFIX}"
)

# (the "Distributor") - how an agreement names the parties it is between.
_DEFINED = re.compile(r'\(\s*(?:the\s+|each,?\s+(?:a|an)\s+)?["“]([A-Z][A-Za-z\- ]{1,30}?)["”]\s*\)')
_NOT_PARTIES = {"Agreement", "Lease", "Contract", "Term", "Effective Date", "Services", "Software", "Premises",
                "Property", "Goods", "Products", "Equipment", "Work", "Fee", "Deposit", "Notice", "License",
                "Order", "Plan", "Policy", "Territory", "Business", "Party", "Parties", "SOW",
                "Statement of Work", "Confidential Information"}


def _party_pattern(sections: List[Dict[str, Any]]) -> re.Pattern:
    """The usual contract roles, plus the names this document gives its own parties."""
    defined = [name for section in sections if " between " in section["text"]
               for name in _DEFINED.findall(section["text"]) if name not in _NOT_PARTIES]
    names = "|".join([_ROLES, _ROLES.upper()] + [re.escape(n) for n in dict.fromkeys(defined)])
    return re.compile(rf"\b(?:{names})\b" + _PARTY_PATTERN)


# The earliest of these decides what kind of statement the sentence is; on a tie
# the one listed first wins.
_MODALS = [
    ("Prohibition", r"\b(?:shall|may|must|will) not\b|\bneither party\b.*?\b(?:shall|may|will)\b"
                    r"|\b(?:is|are) (?:not (?:permitted|allowed) to|(?:prohibited|forbidden|barred|restricted) from)\b"
                    r"|\b(?:agrees?|undertakes?|covenants?|promises) not to\b"
                    rf"|\bin no event (?:shall|will) (?:(?:\w+ ){{1,2}}(?:party|parties)|{_ROLES})\b"),
    ("Right", r"\b(?:shall|will) (?:receive|be entitled)\b"),  # something owed to them, not by them
    ("Obligation", r"\b(?:shall|must|(?<!at )(?<!at-)will|agrees to|covenants to|undertakes to)\b"
                   r"|\b(?:is|are) (?:required to|responsible for|obligated to|obliged to|due)\b"
                   r"|(?<!not )(?<!n't )\b(?:has|have|needs?) to\b"
                   r"|\b(?:is|are) to (?!the\b|be (?:deemed|construed|read|interpreted|governed)\b)"),
    ("Right", r"\bmay\b|\b(?:is|are) (?:entitled to|eligible for|permitted to|allowed to)\b"
              r"|\b(?:has|have) the right to\b"),
]

# First match wins, so the more specific subjects come first.
_CATEGORIES = [
    ("Confidentiality", r"confidential|disclos"),
    ("Liability", r"liab|indemnif|hold harmless|damages"),
    ("Termination", r"terminat|non-renewal|renews?\b|severance|expir"),
    ("Restriction", r"solicit|compete|assign|sublet|subcontract|use the premises"),
    ("Payment", r"\bpa(?:y|id(?! (?:leave|vacation|time off|holidays?|sick|parental|maternity|paternity))|yment|yable)|\bfees?\b|\brent\b|salary|retainer|invoic|deposit|billed|interest|bonus|rebate|purchase price|[$€£]"),
    ("Notice", r"\bnotices?\b|notif"),
]

_ABBREVIATIONS = ("Inc.", "Corp.", "Co.", "Ltd.", "No.", "Nos.", "U.S.", "e.g.", "i.e.", "Mr.", "Ms.",
                  "Mrs.", "Dr.", "St.", "v.", "Sec.", "Art.", "p.m.", "a.m.", "U.K.", "L.L.C.", "L.P.",
                  "Prof.", "Jr.", "Sr.", "Messrs.", "Ave.")
_SENTENCE_END = re.compile(r'(?<=[.!?])\s+(?=[A-Z("“])|(?<=;)\s+')


def _category(sentence: str, title: Optional[str], kind: Optional[str] = None) -> str:
    """What the sentence itself is about; the clause heading only decides when the sentence says nothing.

    "Keep Confidential Information secret for five years after termination" is Confidentiality, not
    Termination: _CATEGORIES is in priority order, and the heading "Term and Termination" no longer
    claims every sentence beneath it."""
    for text in (sentence, title or ""):
        for name, pattern in _CATEGORIES:
            if re.search(pattern, text, re.IGNORECASE):
                return name
        # "Licensee shall not reverse engineer the Software" under a "Payment" heading is a restriction.
        if text is sentence and kind == "Prohibition":
            return "Restriction"
    return "Other"


def split_sentences(text: str) -> List[str]:
    """Split a clause into sentences without breaking "Meridian Data Partners Inc." apart."""
    text = re.sub(r"\s+", " ", text).strip()
    sentences: List[str] = []
    for piece in _SENTENCE_END.split(text):
        if sentences and sentences[-1].endswith(_ABBREVIATIONS):
            sentences[-1] += " " + piece
        elif piece:
            sentences.append(piece)
    return sentences


# "ARTICLE V - LIMITATION OF LIABILITY" sitting in front of its first sub-clause.
_ARTICLE_LEAD = re.compile(
    r"^\s*(?:(?:Section|SECTION|Sec\.?|SEC\.?|Article|ARTICLE|Chapter|CHAPTER|Part|PART|Paragraph|PARAGRAPH)\s+(?:\d+|[IVXL]+)\b[\s.:\-–—]*"
    r"|\d+\.\s+)(?:[A-Za-z&,'/]+\s+){0,8}?(?=\d+\.\d+)")


def _without_heading(text: str, title: Optional[str]) -> str:
    """Drop "Section 8. Early Termination." from the front of its own clause."""
    text = _ARTICLE_LEAD.sub("", text, count=1)
    if not title:
        return text
    pattern = r"\s*" + r"[\s.:\-–—]*".join(re.escape(w) for w in re.findall(r"\w+", title)) + r"\s*[.:]?\s*"
    # A heading is followed by punctuation, a line break or a new sentence. "Liability is capped at..."
    # merely starts with the heading's word, so it stays whole.
    lead = re.match(pattern, text, flags=re.IGNORECASE)
    if not lead or text[lead.end():lead.end() + 1].islower():
        return text
    return text[lead.end():]


def _values(pattern: re.Pattern, sentence: str) -> List[str]:
    return list(dict.fromkeys(m.group(0).strip(" ,.;") for m in pattern.finditer(sentence)))


_MONTH_NAMES = {name[:3].lower(): name for name in (
    "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
    "November", "December")}


def _iso_date(value: str) -> Optional[str]:
    # "March 3rd, 2027" and "3rd of March, 2027" read as "March 3, 2027" and "3 March 2027".
    value = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", value)
    value = re.sub(r"\b(?:day\s+)?of\s+", "", value).replace(",", "", 1) if re.match(r"\d", value) else value
    # "Dec. 31 2027" and "31 Sept 2027": spell the month out, as the layouts below expect.
    named = re.fullmatch(r"([A-Za-z]{3,9})\.? (\d{1,2}),? (\d{4})|(\d{1,2}) ([A-Za-z]{3,9})\.?,? (\d{4})", value)
    if named:
        if named.group(1):
            month = _MONTH_NAMES.get(named.group(1).lower()[:3])
            value = f"{month} {named.group(2)}, {named.group(3)}" if month else value
        else:
            month = _MONTH_NAMES.get(named.group(5).lower()[:3])
            value = f"{named.group(4)} {month} {named.group(6)}" if month else value
    # "31/12/2027" can only be day first; "03/04/2027" is read the US way, as before.
    slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value)
    if slash and int(slash.group(1)) > 12 >= int(slash.group(2)):
        value = f"{slash.group(2)}/{slash.group(1)}/{slash.group(3)}"
    # "31.12.2027" and "01.02.2027": written with dots, a date is day first.
    dotted = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", value)
    if dotted:
        value = f"{dotted.group(3)}-{int(dotted.group(2)):02d}-{int(dotted.group(1)):02d}"
    for layout in ("%B %d, %Y", "%d %B %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime(value, layout).date().isoformat()
        except ValueError:
            continue
    return None


def _kind(sentence: str):
    """(kind, position) of the earliest modal; a tie goes to the prohibition."""
    found = []
    for order, (kind, pattern) in enumerate(_MODALS):
        match = re.search(pattern, sentence, re.IGNORECASE)
        if match:
            # "neither party ... shall" and "in no event shall either party" name the
            # party inside the match; elsewhere it comes before the verb.
            inside = match.group(0).lower().startswith(("neither", "in no event"))
            end_of_subject = match.end() if inside else match.start()
            found.append((match.start(), order, kind, end_of_subject))
    if not found:
        return None, 0
    _, _, kind, subject_end = min(found)
    return kind, subject_end


def _party(subject: str, pattern: re.Pattern) -> Optional[str]:
    """The party named closest before the verb, which is its grammatical subject in these clauses."""
    matches = list(pattern.finditer(subject))
    if not matches:
        return None
    name = matches[-1].group(0)
    if name.isupper():
        name = name.title()
    return name[0].upper() + name[1:]


def extract(sections: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Obligations, rights and dated terms from a document's clauses.

    `sections` is [{"title": str|None, "text": str}] in document order.
    """
    rows: List[Dict[str, Any]] = []
    dates: List[Dict[str, Any]] = []
    laws: List[str] = []
    seen = set()
    parties = _party_pattern(sections)
    for section in sections:
        title = section.get("title")
        laws.extend(f"{m.group(1)} of {m.group(2)}" for m in GOVERNING_LAW.finditer(section["text"]))
        for sentence in split_sentences(_without_heading(section["text"], title)):
            if len(sentence) < 20 or sentence in seen:
                continue
            seen.add(sentence)
            amounts = _values(MONEY, sentence)
            rates = _values(PERCENT, sentence)
            periods = _values(DURATION, sentence)
            days = _values(DATE, sentence)
            for value in days:
                iso = _iso_date(value)
                if iso:
                    dates.append({"date": iso, "text": sentence, "section": title})

            kind, subject_end = _kind(sentence)
            has_values = bool(amounts or rates or periods or days)
            # Duties and prohibitions always count; other sentences only when they fix a figure or date.
            if kind not in ("Obligation", "Prohibition") and not has_values:
                continue
            # Recitals and the opening "entered into on ... between" set the scene; they bind nobody.
            if sentence.startswith(("WHEREAS", "NOW THEREFORE", "IN WITNESS")) or (
                    title is None and re.search(r"\b(?:entered into|made(?: effective)?) (?:on|as of)\b", sentence)):
                continue
            party = _party(sentence[:subject_end], parties) if kind else None
            category = _category(sentence, title, kind)
            rows.append({
                "party": party,
                "type": kind or "Term",
                "category": category,
                "text": sentence,
                "amounts": amounts,
                "rates": rates,
                "periods": periods,
                "dates": days,
                "section": title,
                # How much of "who / what figure" the sentence itself states.
                "confidence": "high" if party and has_values else "medium" if party or has_values else "low",
            })
    dates.sort(key=lambda entry: entry["date"])
    return {"obligations": rows, "key_dates": dates, "governing_law": list(dict.fromkeys(laws))}
