import io

import pymupdf
import pytest
from docx import Document
from pptx import Presentation

from app.ai.ingestion.chunking import CHUNK_WORDS, OVERLAP_WORDS, chunk
from app.ai.ingestion.extract import ExtractError, extract


def make_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    return doc.tobytes()


def make_pptx(slides: list[str], notes: str | None = None) -> bytes:
    prs = Presentation()
    for text in slides:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        slide.shapes.title.text = text
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    out = io.BytesIO()
    prs.save(out)
    return out.getvalue()


def make_docx(blocks: list[tuple[str, str]]) -> bytes:
    doc = Document()
    for kind, text in blocks:
        doc.add_heading(text, level=1) if kind == "h" else doc.add_paragraph(text)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def test_pdf_one_section_per_page_and_skips_blank_pages():
    sections = extract("pdf", make_pdf(["Photosynthesis basics", "", "Cell walls"]))
    assert [ref for ref, _ in sections] == ["page 1", "page 3"]
    assert "Photosynthesis" in sections[0][1]


def test_pptx_slides_and_notes():
    sections = extract("pptx", make_pptx(["Intro", "Plants"], notes="speaker note"))
    assert [ref for ref, _ in sections] == ["slide 1", "slide 2"]
    assert "speaker note" in sections[0][1]


def test_docx_sections_start_at_headings():
    sections = extract("docx", make_docx([("p", "preface"), ("h", "One"), ("p", "alpha"), ("h", "Two"), ("p", "beta")]))
    assert [ref for ref, _ in sections] == ["section 1", "section 2", "section 3"]
    assert "alpha" in sections[1][1] and "beta" in sections[2][1]


@pytest.mark.parametrize("file_type", ["pdf", "pptx", "docx"])
def test_corrupt_files_raise_a_friendly_error(file_type):
    with pytest.raises(ExtractError):
        extract(file_type, b"this is not a real document")


def test_unknown_type_rejected():
    with pytest.raises(ExtractError):
        extract("exe", b"x")


def test_scanned_pdf_has_no_text():
    assert extract("pdf", make_pdf(["", ""])) == []


def test_nul_bytes_are_removed():
    from app.ai.ingestion.extract import _clean

    assert _clean("a\x00b ") == "ab"


def test_chunking_overlaps_and_never_crosses_sections():
    words = " ".join(f"w{i}" for i in range(CHUNK_WORDS + 100))
    chunks = chunk([("page 1", words), ("page 2", "short text")])
    assert [ref for ref, _ in chunks] == ["page 1", "page 1", "page 2"]
    first, second = chunks[0][1].split(), chunks[1][1].split()
    assert len(first) == CHUNK_WORDS
    assert first[-OVERLAP_WORDS:] == second[:OVERLAP_WORDS]  # overlap keeps context across the cut
    assert chunks[2][1] == "short text"


def test_chunking_empty_input():
    assert chunk([]) == [] and chunk([("page 1", "   ")]) == []
