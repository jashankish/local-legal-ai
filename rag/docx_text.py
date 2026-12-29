"""All the text of a Word document, as a reader sees it.

python-docx's `paragraphs` leaves out what contracts depend on: tables (fee
schedules, milestones), the numbers Word generates for numbered clauses, and
text inserted with Track Changes. This walks the document body in order and
includes all three. Tracked deletions and moved-from text are left out, so the
result is the document with changes accepted.
"""

from typing import Dict, Iterator, List, Optional, Tuple

from docx.oxml.ns import qn

# Text under these is not part of the accepted document, or repeats text found elsewhere (text boxes are
# read separately, after their anchor paragraph).
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_SKIP = {qn("w:del"), qn("w:moveFrom"), qn("w:txbxContent"), qn("w:pPr"), qn("w:rPr"), _FALLBACK}
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
          (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))


def _paragraph_text(element) -> str:
    parts: List[str] = []

    def walk(node):
        for child in node:
            if child.tag in _SKIP:
                continue
            if child.tag == qn("w:t"):
                parts.append(child.text or "")
            elif child.tag in (qn("w:tab"), qn("w:br"), qn("w:cr")):
                parts.append(" ")
            elif child.tag == qn("w:noBreakHyphen"):
                parts.append("-")
            else:
                walk(child)

    walk(element)
    return "".join(parts).strip()


def _value(element, path: str) -> Optional[str]:
    for tag in path.split("/"):
        element = None if element is None else element.find(qn(tag))
    return None if element is None else element.get(qn("w:val"))


def _format(number: int, style: str) -> str:
    if style in ("lowerLetter", "upperLetter"):
        letters = chr(ord("a") + (number - 1) % 26) * ((number - 1) // 26 + 1)
        return letters.upper() if style == "upperLetter" else letters
    if style in ("lowerRoman", "upperRoman"):
        roman = ""
        for amount, symbol in _ROMAN:
            while number >= amount:
                roman, number = roman + symbol, number - amount
        return roman.upper() if style == "upperRoman" else roman
    return str(number)


class _Numbering:
    """Reproduces the labels of Word's automatic lists ("3.", "3.1", "(a)", "Article II")."""

    def __init__(self, document):
        self.document = document
        self.lists: Dict[str, Tuple[str, Dict[int, int]]] = {}  # numId -> (abstract id, restarts)
        self.levels: Dict[str, Dict[int, Tuple[int, str, str]]] = {}  # abstract id -> level -> start, format, text
        self.counters: Dict[str, Dict[int, int]] = {}
        self.restarted = set()
        try:
            root = document.part.numbering_part.element
        except (AttributeError, KeyError, NotImplementedError):
            return  # a document with no lists
        for abstract in root.findall(qn("w:abstractNum")):
            self.levels[abstract.get(qn("w:abstractNumId"))] = {
                int(level.get(qn("w:ilvl"))): (int(_value(level, "w:start") or 1),
                                               _value(level, "w:numFmt") or "decimal",
                                               _value(level, "w:lvlText") or "")
                for level in abstract.findall(qn("w:lvl"))}
        for num in root.findall(qn("w:num")):
            restarts = {int(o.get(qn("w:ilvl"))): int(_value(o, "w:startOverride"))
                        for o in num.findall(qn("w:lvlOverride")) if _value(o, "w:startOverride")}
            self.lists[num.get(qn("w:numId"))] = (_value(num, "w:abstractNumId"), restarts)

    def _of(self, paragraph) -> Tuple[Optional[str], int]:
        """The list and level of a paragraph, set on it directly or by its style."""
        properties = [paragraph.find(qn("w:pPr"))]
        style_id = _value(paragraph, "w:pPr/w:pStyle")
        seen = set()
        while style_id and style_id not in seen:
            seen.add(style_id)
            style = next((s for s in self.document.styles.element.findall(qn("w:style"))
                          if s.get(qn("w:styleId")) == style_id), None)
            if style is None:
                break
            properties.append(style.find(qn("w:pPr")))
            style_id = _value(style, "w:basedOn")
        num_id = next((v for p in properties if (v := _value(p, "w:numPr/w:numId")) is not None), None)
        level = next((v for p in properties if (v := _value(p, "w:numPr/w:ilvl")) is not None), 0)
        return num_id, int(level)

    def label(self, paragraph) -> str:
        num_id, level = self._of(paragraph)
        if num_id not in self.lists:
            return ""
        abstract, restarts = self.lists[num_id]
        levels = self.levels.get(abstract, {})
        if level not in levels:
            return ""
        counters = self.counters.setdefault(abstract, {})
        if level in restarts and (num_id, level) not in self.restarted:
            self.restarted.add((num_id, level))
            counters.pop(level, None)
            start = restarts[level]
        else:
            start = levels[level][0]
        counters[level] = counters[level] + 1 if level in counters else start
        for deeper in [k for k in counters if k > level]:
            del counters[deeper]

        _, style, text = levels[level]
        if style in ("bullet", "none"):
            return ""
        for above, (first, above_style, _) in levels.items():
            if above <= level:
                text = text.replace(f"%{above + 1}", _format(counters.get(above, first), above_style))
        return text


def _blocks(element) -> Iterator:
    """Paragraphs and tables in reading order, looking inside content controls."""
    for child in element:
        if child.tag in (qn("w:p"), qn("w:tbl")):
            yield child
        elif child.tag in (qn("w:sdt"), qn("w:sdtContent"), qn("w:customXml"), qn("w:ins"), qn("w:moveTo")):
            yield from _blocks(child)


def extract_text(document) -> str:
    """Paragraphs separated by blank lines; a table row is its cells joined by " | "."""
    numbering = _Numbering(document)

    def paragraph(element) -> str:
        text = _paragraph_text(element)
        label = numbering.label(element) if text else ""
        text = f"{label} {text}" if label else text
        return "\n\n".join(filter(None, [text, *text_boxes(element)]))

    def text_boxes(element) -> List[str]:
        # Word writes each text box twice (DrawingML, then a VML fallback): read the first, once, after its
        # anchor paragraph. A box inside another box is read with its parent.
        found = []
        for box in element.iter(qn("w:txbxContent")):
            if any(a.tag in (qn("w:txbxContent"), _FALLBACK) for a in box.iterancestors()):
                continue
            found.extend(filter(None, (block(b) for b in _blocks(box))))
        return found

    def table(element) -> str:
        rows = []
        for row in element.iter(qn("w:tr")):
            if next((a for a in row.iterancestors(qn("w:tbl"))), None) is not element:
                continue  # a row of a nested table, read with its cell
            cells = [" ".join(filter(None, (block(b) for b in _blocks(cell)))) for cell in row.iter(qn("w:tc"))
                     if next((a for a in cell.iterancestors(qn("w:tr"))), None) is row]
            if any(cells):
                rows.append(" | ".join(cells))
        return "\n".join(rows)

    def block(element) -> str:
        return table(element) if element.tag == qn("w:tbl") else paragraph(element)

    body = "\n\n".join(filter(None, (block(b) for b in _blocks(document.element.body))))
    notes = _notes(document, paragraph)
    heads = _furniture(document, paragraph)
    return "\n\n".join(filter(None, [heads, body, notes]))


def _related(document, kinds: Tuple[str, ...]):
    """Root elements of the parts of the given relationship kinds (headers, footers, notes)."""
    seen = set()
    for rel in document.part.rels.values():
        if rel.is_external or not rel.reltype.rsplit("/", 1)[-1] in kinds:
            continue
        part = rel.target_part
        if id(part) in seen:
            continue
        seen.add(id(part))
        element = getattr(part, "element", None)
        if element is None:
            try:
                from lxml import etree
                element = etree.fromstring(part.blob)
            except Exception:
                continue
        yield rel.reltype.rsplit("/", 1)[-1], element


def _furniture(document, paragraph) -> str:
    """Text in page headers and footers (a title, a party, "Confidential"), each distinct line once.

    Page-number fields contribute no text of their own, so a footer that is only "Page N" adds nothing.
    """
    lines: List[str] = []
    for _, element in _related(document, ("header", "footer")):
        for block in _blocks(element):
            text = " ".join(filter(None, (paragraph(p) for p in block.iter(qn("w:p")))))
            if text and text not in lines and not text.isdigit():
                lines.append(text)
    return "\n".join(lines)


def _notes(document, paragraph) -> str:
    """Footnotes and endnotes, which often carry the exceptions and definitions a clause depends on."""
    out: List[str] = []
    for kind, element in _related(document, ("footnotes", "endnotes")):
        label = "Footnote" if kind == "footnotes" else "Endnote"
        for note in element:
            if note.get(qn("w:type")) in ("separator", "continuationSeparator", "continuationNotice"):
                continue
            text = " ".join(filter(None, (paragraph(p) for p in note.iter(qn("w:p")))))
            if text:
                out.append(f"{label} {note.get(qn('w:id'))}: {text}")
    return "\n".join(out)
