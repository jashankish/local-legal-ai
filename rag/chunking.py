"""Clause-aware chunking, shared by the sentence-transformers and TF-IDF embedders."""

import hashlib
import re
from datetime import datetime
from typing import Dict, List, Optional

_NUMBER_WORDS = ("One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Eleven|Twelve|Thirteen|Fourteen|"
                 "Fifteen|Sixteen|Seventeen|Eighteen|Nineteen|Twenty")
_NUMBERED_HEADING = re.compile(
    rf"\s*(Section|Sec\.?|Article|Chapter|Part|Paragraph|Clause|Schedule|Exhibit|Annex|Annexure|Appendix|Attachment)\s+"
    rf"(\d+(?:\.\d+)*|[IVXL]+|{_NUMBER_WORDS}|[A-Z])\b"
    r"(?:\s*[.:\-–—]?\s*([A-Z][^.:\n]{1,60}?)\s*(?=[.:]|\n|$))?", re.IGNORECASE)
# "1) Term", "§ 2 Payment" and "II. FEES": other ways contracts number their headings.
_PAREN_NUMBERED = re.compile(r"\s*(\(?\d+\))\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)")
# "(a) Payment." - lettered clauses with a short title.
_LETTERED = re.compile(r"\s*(\([a-z]\))\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)")
_SIGN_NUMBERED = re.compile(r"\s*§+\s*(\d+(?:\.\d+)*)\.?(?:\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$))?")
_ROMAN_NUMBERED = re.compile(r"\s*([IVXL]+)\.\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)")
# "7. Limitation of Liability." - a short capitalised title, then punctuation or a new line.
_PLAIN_NUMBERED = re.compile(r"\s*(\d+(?:\.\d+)*)\.\s+([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$)")
# "4.1 Fees." - a dotted sub-clause number needs no full stop after it.
_SUB_NUMBERED = re.compile(r"\s*(\d+(?:\.\d+)+)\.?\s+(?=[\"“A-Z])(?:([A-Z][^.:;\n]{1,60}?)\s*(?=[.:]|\n|$))?")
# "Schedule A", "Exhibit 2", "Annex B": attachments are numbered or lettered, and are not part of the clause above.
_ATTACHMENTS = (r"(?:Schedule|SCHEDULE|Exhibit|EXHIBIT|Annex|ANNEX|Annexure|ANNEXURE|Appendix|APPENDIX|"
                r"Attachment|ATTACHMENT)\s+(?:[A-Z]|\d+|[IVXL]+)\b")
_KEYWORDS = (r"(?:(?:Section|SECTION|Sec\.?|SEC\.?|Article|ARTICLE|Chapter|CHAPTER|Part|PART|Paragraph|PARAGRAPH|Clause|CLAUSE)\s+(?:\d+|[IVXL]+\b|"
             rf"(?:{_NUMBER_WORDS}|{_NUMBER_WORDS.upper()})\b)|{_ATTACHMENTS})")
# What follows a heading's number: punctuation, the end of the line or a capitalised title.
# "Section 4 of the Manual" that wrapped onto a new line is a cross-reference, not a heading.
_HEADING_FOLLOWS = r'(?=[ \t]*(?:[.:\-–—]|\n|$)|[ \t]+["“(A-Z])'
# "1. SERVICES" or "2. Term and Termination" alone on its line: the heading above "1.1", "1.2"...
_TITLE_WORD = r"[A-Z][A-Za-z&'’/,\-]*"
_TITLE_PHRASE = rf"{_TITLE_WORD}(?:[ \t]+(?:and|of|the|or|for|to|in|a|an|on|with|by|at|from|{_TITLE_WORD})){{0,7}}[ \t]*"
_OWN_LINE_TITLE = _TITLE_PHRASE + r"(?=\n)"
# Where clauses start: a keyword heading, a titled number on its own line, or a dotted number
# followed by a capital or a quote.
CLAUSE_BOUNDARY = (rf'\n\s*(?:{_KEYWORDS}{_HEADING_FOLLOWS}|\d+\.[ \t]+{_OWN_LINE_TITLE}|'
                   r'\d+\.\d+(?:\.\d+)*\.?(?=\s+["“A-Z])(?!\s+(?:Million|Billion|Thousand|Percent)\b))')
# A heading with nothing under it, such as "ARTICLE III - FEES AND PAYMENT".
_BARE_HEADING = re.compile(rf"\s*(?:{_KEYWORDS}[^\n.;]{{0,80}}|\d+\.[ \t]+{_TITLE_PHRASE})$")


# An unnumbered heading in capitals alone on its line: "PAYMENT OF RENT", "GOVERNING LAW".
# The body starts on the next line: a capitalised line followed by a blank line is a title page.
_CAPS_HEADING = r"\n[ \t]*[A-Z][A-Z&'’/,\- ]{3,60}[ \t]*(?=\n[ \t]*[^\s])"
_CAPS_LINE = re.compile(r"[ \t]*([A-Z][A-Z&'’/,\- ]{3,60}?)[ \t]*\n(?=[ \t]*[^\s])")


# An unnumbered Title Case heading ("Payment Terms") alone on its line between a blank line and its body,
# as Word's Heading styles export. Trusted only when three or more are found (see _split_by_legal_sections),
# since a lone capitalised line may be a name or an address.
_TITLE_CASE_WORDS = (rf"{_TITLE_WORD}(?:[ \t]+(?:and|of|the|or|for|to|in|a|an|on|with|by|at|from|{_TITLE_WORD})){{0,5}}")
_TITLE_CASE_HEADING = rf"\n[ \t]*\n[ \t]*{_TITLE_CASE_WORDS}[ \t]*(?=\n[ \t]*[^\s])"
_TITLE_CASE_LINE = re.compile(rf"[ \t]*({_TITLE_CASE_WORDS})[ \t]*\n(?=[ \t]*[^\s])")


def _caps_title(words: str) -> str:
    """"PAYMENT OF RENT" -> "Payment of Rent", for citing an unnumbered heading."""
    minor = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}
    parts = words.split()
    return " ".join(w.lower() if i and w.lower() in minor else w[:1] + w[1:].lower() for i, w in enumerate(parts))


def _is_title(words: str) -> bool:
    """Headings are capitalised phrases; a sentence that merely starts a clause is not."""
    minor = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}
    parts = re.findall(r"[A-Za-z]+", words)
    return bool(parts) and len(parts) <= 8 and all(w[0].isupper() or w in minor for w in parts)


def _with_bare_headings_attached(sections: List[str]) -> List[str]:
    """Join a heading that has no text of its own to the clause it introduces."""
    joined: List[str] = []
    pending = ""
    for section in sections:
        if _BARE_HEADING.match(section):
            pending += section + "\n"
        else:
            joined.append(pending + section)
            pending = ""
    if pending:
        joined.append(pending.strip())
    return joined


def section_heading(section: str) -> Optional[str]:
    """The heading a section opens with, as a citation would name it, or None.

    "Section 8. Early Termination. Tenant may..." -> "Section 8. Early Termination"
    """
    first, _, rest = section.lstrip().partition("\n")
    if rest and _BARE_HEADING.match(first) and _SUB_NUMBERED.match(rest):
        section = rest  # cite "4.1 Term" rather than the article above it
    match = _SUB_NUMBERED.match(section)
    if match:
        number, title = match.groups()
        return f"{number} {title}" if title and _is_title(title) else number
    match = _NUMBERED_HEADING.match(section)
    if match:
        kind, number, title = match.groups()
        number = number.upper() if re.fullmatch(r"[IVXLivxl]+", number) else number.capitalize()
        label = f"{kind.capitalize()} {number}"
        return f"{label}. {title}" if title and _is_title(title) else label
    match = _PLAIN_NUMBERED.match(section)
    if match and _is_title(match.group(2)):
        return f"{match.group(1)}. {match.group(2)}"
    match = _PAREN_NUMBERED.match(section)
    if match and _is_title(match.group(2)):
        number = match.group(1)
        # "1) Term" is cited "1. Term"; "(1) Term" keeps its brackets.
        return f"{number[:-1]}. {match.group(2)}" if not number.startswith("(") else f"{number} {match.group(2)}"
    match = _ROMAN_NUMBERED.match(section)
    if match and _is_title(match.group(2)):
        return f"{match.group(1)}. {match.group(2)}"
    match = _LETTERED.match(section)
    if match and _is_title(match.group(2)):
        return f"{match.group(1)} {match.group(2)}"
    match = _SIGN_NUMBERED.match(section)
    if match:
        number, title = match.groups()
        return f"§ {number} {title}" if title and _is_title(title) else f"§ {number}"
    caps = _CAPS_LINE.match(section)
    if caps and len(caps.group(1).split()) <= 8 and not caps.group(1).startswith(("WHEREAS", "IN WITNESS")):
        return _caps_title(caps.group(1))
    title_case = _TITLE_CASE_LINE.match(section)
    if title_case:
        return title_case.group(1)
    opening = section.lstrip()
    if opening.startswith("WHEREAS"):
        return "Recitals"
    if opening.startswith("IN WITNESS WHEREOF"):
        return "Signatures"
    return None


class ClauseChunker:
    """Splits a legal document clause by clause, then windows any long clause.

    Subclasses set `chunk_size` and `chunk_overlap` (both in words).
    """

    chunk_size: int
    chunk_overlap: int

    # Tried in order; the first that finds at least two headings is used.
    section_patterns = [
        CLAUSE_BOUNDARY,
        r'\n\s*\d+\.\s+',  # Numbered sections
        r'\n\s*\d+\)\s+(?=[A-Z])',  # 1) Definitions
        r'\n\s*§+\s*\d+',  # § 4 Payment
        r'\n\s*[IVXL]+\.\s+(?=[A-Z])',  # II. FEES
        r'\n\s*[A-Z]\.\s+',  # Lettered subsections
        r'\n\s*\([a-z]\)\s+',  # Lettered paragraphs
        r'\n\s*\(\d+\)\s+',  # Numbered paragraphs
        r'\nWHEREAS,',  # Contract clauses
        r'\nNOW THEREFORE,',
        r'\nIN WITNESS WHEREOF,',
        _CAPS_HEADING,  # unnumbered "PAYMENT OF RENT" lines
        _TITLE_CASE_HEADING,  # unnumbered "Payment Terms" lines (needs three)
    ]

    def preprocess_legal_text(self, text: str) -> str:
        """Preprocess legal text for better embedding quality."""
        # Collapse runs of spaces but keep line breaks: the section patterns
        # used for clause-aware chunking anchor on newlines.
        text = re.sub(r'[ \t\r\f\v]+', ' ', text)
        # Markdown headings ("## 2. Term"): keep the words, drop the marks.
        text = re.sub(r'(?m)^[ ]*#{1,6}[ ]+(?=\S)', '', text)
        # **bold** and __bold__ headings: keep the words, drop the marks.
        text = re.sub(r'\*\*(?=\S)([^*\n]+?)(?<=\S)\*\*', r'\1', text)
        text = re.sub(r'\n\s*\n+', '\n\n', text)
        
        # Normalize legal citations
        text = re.sub(r'\b(\d+)\s+U\.?S\.?\s+(\d+)', r'\1 U.S. \2', text)
        text = re.sub(r'\b(\d+)\s+F\.?\s*(\d+)d?\s+(\d+)', r'\1 F.\2d \3', text)
        
        # Normalize contract language
        text = re.sub(r'\bWHEREAS,?\s+', 'WHEREAS ', text)
        text = re.sub(r'\bNOW\s+THEREFORE,?\s+', 'NOW THEREFORE ', text)
        
        # Remove page numbers and headers/footers
        text = re.sub(r'\n\s*Page\s+\d+\s*\n', '\n', text)
        text = re.sub(r'\n\s*-\s*\d+\s*-\s*\n', '\n', text)
        
        return text.strip()
    
    def chunk_legal_document(self, text: str, metadata: Dict = None) -> List[Dict]:
        """
        Chunk legal documents intelligently based on structure.
        
        Args:
            text: Document text
            metadata: Document metadata
            
        Returns:
            List of chunks with metadata
        """
        text = self.preprocess_legal_text(text)
        chunks = []
        
        # Try to split by legal sections first
        section_splits = self._split_by_legal_sections(text)
        
        if len(section_splits) > 1:
            # We found legal sections, process each
            for i, section in enumerate(section_splits):
                section_chunks = self._chunk_by_size(section, metadata, section_num=i)
                # Read from the whole section, so every window of a long clause
                # is attributed, not only the one that starts with the heading.
                heading = section_heading(section)
                if heading:
                    for chunk in section_chunks:
                        chunk['metadata']['section_title'] = heading
                chunks.extend(section_chunks)
        else:
            # No clear sections, use size-based chunking
            chunks = self._chunk_by_size(text, metadata)
        
        # chunk_index restarts in every section; this is the position in the document.
        for sequence, chunk in enumerate(chunks):
            chunk['metadata']['chunk_seq'] = sequence
        return chunks
    
    def _split_by_legal_sections(self, text: str) -> List[str]:
        """Split text by legal section patterns."""
        # Try each pattern and use the one that gives best results
        for pattern in self.section_patterns:
            splits = re.split(pattern, text)
            # A Title Case line is weak evidence on its own, so it takes three to count.
            if len(splits) > (3 if pattern == _TITLE_CASE_HEADING else 2):  # Found meaningful splits
                # Rejoin the split markers with content
                sections = []
                matches = re.finditer(pattern, text)
                match_positions = [(m.start(), m.group()) for m in matches]
                
                if match_positions:
                    # Add first section (before first match)
                    first_split = text[:match_positions[0][0]]
                    if first_split.strip():
                        sections.append(first_split.strip())
                    
                    # Add sections with their headers
                    for i, (pos, header) in enumerate(match_positions):
                        next_pos = match_positions[i + 1][0] if i + 1 < len(match_positions) else len(text)
                        section_text = header + text[pos + len(header):next_pos]
                        sections.append(section_text.strip())
                    
                    return _with_bare_headings_attached(sections)
        
        return [text]  # No meaningful sections found
    
    def _chunk_by_size(self, text: str, metadata: Dict = None, section_num: int = None) -> List[Dict]:
        """Chunk text by size with overlap."""
        chunks = []
        words = text.split()
        
        for i in range(0, len(words), self.chunk_size - self.chunk_overlap):
            chunk_words = words[i:i + self.chunk_size]
            chunk_text = ' '.join(chunk_words)
            
            # Create chunk metadata
            chunk_metadata = (metadata or {}).copy()
            chunk_metadata.update({
                'chunk_index': len(chunks),
                'chunk_size': len(chunk_words),
                'char_count': len(chunk_text),
                'created_at': datetime.utcnow().isoformat(),
            })
            
            if section_num is not None:
                chunk_metadata['section_num'] = section_num
            
            # Generate chunk ID
            chunk_id = self._generate_chunk_id(chunk_text, chunk_metadata)
            
            chunks.append({
                'id': chunk_id,
                'text': chunk_text,
                'metadata': chunk_metadata
            })
        
        return chunks
    
    def _generate_chunk_id(self, text: str, metadata: Dict) -> str:
        """Generate a unique ID for a chunk."""
        # Create hash from text and key metadata
        content = text[:100] + str(metadata.get('source', '')) + str(metadata.get('chunk_index', ''))
        return hashlib.md5(content.encode()).hexdigest()


_PAGE_MARKER = re.compile(r"\[Page \d+(?: [^\]]*)?\]")


def _merge_windows(previous: str, following: str) -> str:
    """Join two consecutive windows of one section, dropping the words they share."""
    head, tail = previous.split(), following.split()
    for size in range(min(len(head), len(tail)), 0, -1):
        if head[-size:] == tail[:size]:
            return " ".join(head + tail[size:])
    return " ".join(head + tail)


def reassemble_sections(ids: List[str], texts: List[str], metadatas: List[Dict]) -> List[Dict]:
    """Rebuild one document's clauses, in order, from its stored passages.

    Passage ids are "<document>-<NNNN>", so sorting them restores document order
    (chunk_index restarts in every section and cannot). Windows of a long clause
    overlap; the shared words are kept once. Passages stored before headings
    were recorded get one read from the start of their section.
    """
    sections: List[Dict] = []
    current = object()
    for _, text, metadata in sorted(zip(ids, texts, metadatas), key=lambda row: row[0]):
        metadata = metadata or {}
        number = metadata.get("section_num")
        if sections and number == current:
            sections[-1]["text"] = _merge_windows(sections[-1]["text"], text)
            continue
        current = number
        sections.append({"title": metadata.get("section_title") or section_heading(text), "text": text})
    # PDF extraction marks page breaks in the text; they are not part of any clause.
    for section in sections:
        section["text"] = " ".join(_PAGE_MARKER.sub(" ", section["text"]).split())
    return [section for section in sections if section["text"]]
