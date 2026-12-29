"""Text in Word text boxes is read once, after the paragraph it is anchored to."""

from docx import Document
from lxml import etree

from rag.docx_text import extract_text

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"


def textbox_run(text: str) -> str:
    """A text box the way Word writes it: a DrawingML copy plus a VML fallback of the same words."""
    inner = f'<w:txbxContent><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:txbxContent>'
    return (f'<w:r xmlns:w="{W}" xmlns:mc="{MC}"><mc:AlternateContent>'
            f'<mc:Choice Requires="wps"><w:drawing><wps:txbx xmlns:wps="http://x">{inner}</wps:txbx></w:drawing></mc:Choice>'
            f'<mc:Fallback><w:pict><v:textbox xmlns:v="urn:v">{inner}</v:textbox></w:pict></mc:Fallback>'
            f'</mc:AlternateContent></w:r>')


def test_text_box_words_are_read_once():
    document = Document()
    document.add_paragraph("Services Agreement")
    host = document.add_paragraph("Client shall pay the fee.")
    host._p.append(etree.fromstring(textbox_run("Payment due within 30 days of invoice.")))
    document.add_paragraph("Closing paragraph.")
    text = extract_text(document)
    assert text.count("Payment due within 30 days of invoice.") == 1
    assert text.index("Client shall pay the fee.") < text.index("Payment due") < text.index("Closing paragraph.")
    assert "Client shall pay the fee.Payment" not in text
