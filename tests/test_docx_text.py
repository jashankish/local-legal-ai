"""Word documents lose nothing a reader would see."""

import io

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from rag.docx_text import extract_text
from rag.enhanced_document_processor import EnhancedDocumentProcessor


def tracked(paragraph, kind, text):
    """Add a tracked insertion ("ins") or deletion ("del")."""
    change = OxmlElement(f"w:{kind}")
    change.set(qn("w:id"), "1")
    change.set(qn("w:author"), "reviewer")
    run = paragraph.add_run(text)._r
    if kind == "del":
        for node in run.findall(qn("w:t")):
            node.tag = qn("w:delText")
    change.append(run)
    paragraph._p.append(change)


def contract():
    document = Document()
    document.add_paragraph("SERVICES AGREEMENT")
    document.add_paragraph("Fees", style="List Number")
    document.add_paragraph("Client shall pay the fees below.")
    table = document.add_table(rows=2, cols=2)
    for (row, column), text in {(0, 0): "Milestone", (0, 1): "Fee", (1, 0): "Design", (1, 1): "$40,000"}.items():
        table.cell(row, column).text = text
    document.add_paragraph("Liability", style="List Number")
    cap = document.add_paragraph("The cap is ")
    tracked(cap, "del", "$1,000,000")
    tracked(cap, "ins", "$2,000,000")
    return document


def test_tables_list_numbers_and_tracked_changes():
    text = extract_text(contract())
    assert text.split("\n\n") == [
        "SERVICES AGREEMENT", "1. Fees", "Client shall pay the fees below.",
        "Milestone | Fee\nDesign | $40,000", "2. Liability", "The cap is $2,000,000"]


def test_the_upload_pipeline_uses_it():
    buffer = io.BytesIO()
    contract().save(buffer)
    result = EnhancedDocumentProcessor().process_document(
        buffer.getvalue(), "services.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", {})
    assert "$40,000" in result["text"] and "2. Liability" in result["text"]
    assert "$1,000,000" not in result["text"]


def test_nested_list_labels_restart_under_each_parent():
    document = Document()
    numbering = document.part.numbering_part.element
    num_id = document.styles["List Number"].element.pPr.numPr.numId.val
    abstract_id = next(n for n in numbering.findall(qn("w:num"))
                       if n.get(qn("w:numId")) == str(num_id)).find(qn("w:abstractNumId")).get(qn("w:val"))
    abstract = next(a for a in numbering.findall(qn("w:abstractNum")) if a.get(qn("w:abstractNumId")) == abstract_id)
    second = OxmlElement("w:lvl")
    second.set(qn("w:ilvl"), "1")
    for tag, value in (("w:start", "1"), ("w:numFmt", "lowerLetter"), ("w:lvlText", "(%2)")):
        node = OxmlElement(tag)
        node.set(qn("w:val"), value)
        second.append(node)
    for old in [lvl for lvl in abstract.findall(qn("w:lvl")) if lvl.get(qn("w:ilvl")) == "1"]:
        abstract.remove(old)
    abstract.append(second)

    for text, level in [("One", 0), ("alpha", 1), ("beta", 1), ("Two", 0), ("gamma", 1)]:
        properties = document.add_paragraph(text, style="List Number")._p.get_or_add_pPr().get_or_add_numPr()
        properties.get_or_add_numId().val = num_id
        properties.get_or_add_ilvl().val = level
    assert extract_text(document).split("\n\n") == ["1. One", "(a) alpha", "(b) beta", "2. Two", "(a) gamma"]


def _add_notes(document, kind, notes):
    """Attach a footnotes/endnotes part (python-docx cannot make one)."""
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = '<w:{0} w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:{0}>'.format(kind[:-1])
    for number, text in notes:
        body += f'<w:{kind[:-1]} w:id="{number}"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:{kind[:-1]}>'
    xml = f'<w:{kind} xmlns:w="{ns}">{body}</w:{kind}>'.encode()
    part = Part(PackURI(f"/word/{kind}.xml"),
                f"application/vnd.openxmlformats-officedocument.wordprocessingml.{kind}+xml",
                xml, document.part.package)
    document.part.relate_to(part, f"http://schemas.openxmlformats.org/officeDocument/2006/relationships/{kind}")


def test_headers_footers_and_footnotes_are_read():
    document = Document()
    document.sections[0].header.paragraphs[0].text = "MASTER SERVICES AGREEMENT - CONFIDENTIAL"
    document.sections[0].footer.paragraphs[0].text = "12"
    document.add_paragraph("The cap is $50,000.")
    _add_notes(document, "footnotes", [(1, "Except for fraud, which is uncapped.")])
    _add_notes(document, "endnotes", [(1, "Defined terms follow Schedule 2.")])
    buffer = io.BytesIO()
    document.save(buffer)
    text = extract_text(Document(io.BytesIO(buffer.getvalue())))
    parts = text.split("\n\n")
    assert parts[0] == "MASTER SERVICES AGREEMENT - CONFIDENTIAL"
    assert parts[1] == "The cap is $50,000."
    assert "Footnote 1: Except for fraud, which is uncapped." in text
    assert "Endnote 1: Defined terms follow Schedule 2." in text
    assert "separator" not in text and "\n12" not in text and text.count("CONFIDENTIAL") == 1


def test_a_document_without_headers_or_notes_is_unchanged():
    assert "Footnote" not in extract_text(contract())
