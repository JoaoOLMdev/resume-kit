"""Input parsers. `parse_file` picks the right one from the file type and content."""

from __future__ import annotations

from pathlib import Path

from resume_kit.parsers.base import ParseResult
from resume_kit.parsers.linkedin_pdf import is_linkedin_pdf, parse_linkedin_pdf
from resume_kit.parsers.linkedin_zip import parse_linkedin_zip
from resume_kit.parsers.pdf import extract_pdf_text, parse_pdf
from resume_kit.parsers.word import parse_docx

__all__ = ["ParseResult", "parse_file"]


def parse_file(path: str | Path) -> ParseResult:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    suffix = path.suffix.lower()

    if suffix == ".zip":
        return parse_linkedin_zip(path)
    if suffix == ".pdf":
        text = extract_pdf_text(path)
        if is_linkedin_pdf(text):
            # unsorted keeps LinkedIn's sidebar and main column apart
            return parse_linkedin_pdf(extract_pdf_text(path, sort=False))
        return parse_pdf(path, text=text)
    if suffix == ".docx":
        return parse_docx(path)
    if suffix in {".txt", ".md"}:
        from resume_kit.parsers.base import split_sections

        text = path.read_text(encoding="utf-8", errors="replace")
        return ParseResult(source="text", raw_text=text, sections=split_sections(text))
    raise ValueError(f"Unsupported file type: {suffix} (use .pdf, .docx, .txt, .md or a LinkedIn .zip)")
