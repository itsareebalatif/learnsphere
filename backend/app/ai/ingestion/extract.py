"""Pull plain text out of uploaded files, one (source_ref, text) pair per page / slide / section."""

import io

# Safety caps so a hostile or huge file cannot exhaust memory or the embedding queue.
MAX_PAGES = 600
MAX_CHARS = 2_000_000


class ExtractError(Exception):
    """The file could not be read. The message is safe to show to the teacher."""


def _clean(text: str) -> str:
    # Postgres rejects NUL bytes in text columns.
    return text.replace("\x00", "").strip()


def _pdf(data: bytes) -> list[tuple[str, str]]:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractError("This PDF could not be opened (corrupt or password protected)") from exc
    with doc:
        if doc.needs_pass:
            raise ExtractError("This PDF is password protected")
        if doc.page_count > MAX_PAGES:
            raise ExtractError(f"This PDF has too many pages (max {MAX_PAGES})")
        return [(f"page {i}", _clean(page.get_text())) for i, page in enumerate(doc, start=1)]


def _pptx(data: bytes) -> list[tuple[str, str]]:
    from pptx import Presentation

    try:
        prs = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise ExtractError("This PowerPoint file could not be opened") from exc
    if len(prs.slides) > MAX_PAGES:
        raise ExtractError(f"This presentation has too many slides (max {MAX_PAGES})")
    sections = []
    for i, slide in enumerate(prs.slides, start=1):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
        if slide.has_notes_slide:
            parts.append(slide.notes_slide.notes_text_frame.text)
        sections.append((f"slide {i}", _clean("\n".join(parts))))
    return sections


def _docx(data: bytes) -> list[tuple[str, str]]:
    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise ExtractError("This Word file could not be opened") from exc
    # Word has no pages, so group paragraphs into sections that start at each heading.
    sections: list[list[str]] = [[]]
    for para in doc.paragraphs:
        if para.style is not None and para.style.name.lower().startswith("heading") and sections[-1]:
            sections.append([])
        sections[-1].append(para.text)
    for table in doc.tables:
        for row in table.rows:
            sections[-1].append(" | ".join(cell.text for cell in row.cells))
    return [(f"section {i}", _clean("\n".join(parts))) for i, parts in enumerate(sections, start=1)]


_READERS = {"pdf": _pdf, "pptx": _pptx, "docx": _docx}


def extract(file_type: str, data: bytes) -> list[tuple[str, str]]:
    reader = _READERS.get(file_type)
    if reader is None:
        raise ExtractError("This file type is not supported yet")
    sections = [(ref, text) for ref, text in reader(data) if text]
    if sum(len(text) for _, text in sections) > MAX_CHARS:
        raise ExtractError("This file contains too much text")
    return sections
