from __future__ import annotations

from pathlib import Path

import pymupdf

from resume_kit.parsers.base import ParseResult, split_sections


def extract_pdf_text(path: str | Path, sort: bool = True) -> str:
    with pymupdf.open(path) as doc:
        # sort=True orders text blocks top-to-bottom, left-to-right
        return "\n".join(page.get_text("text", sort=sort) for page in doc)


def parse_pdf(path: str | Path, text: str | None = None) -> ParseResult:
    text = text if text is not None else extract_pdf_text(path)
    warnings: list[str] = []
    if len(text.strip()) < 100:
        warnings.append(
            "Very little text extracted: the PDF is probably scanned or image-based. "
            "Use OCR or a vision-capable model to read it."
        )
    sections = split_sections(text)
    if len(sections) <= 1:
        warnings.append("No standard section headings found; the agent should structure the text itself.")
    return ParseResult(source="pdf", raw_text=text, sections=sections, warnings=warnings)
