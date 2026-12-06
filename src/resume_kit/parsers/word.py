from __future__ import annotations

from pathlib import Path

import docx

from resume_kit.parsers.base import ParseResult, split_sections


def parse_docx(path: str | Path) -> ParseResult:
    document = docx.Document(str(path))
    lines = [p.text for p in document.paragraphs]
    # Many templates put content in tables (e.g. two-column layouts)
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                lines += [p.text for p in cell.paragraphs]
    text = "\n".join(lines)

    warnings = []
    if document.tables:
        warnings.append("Document uses tables: many ATS systems read tables poorly.")
    return ParseResult(source="docx", raw_text=text, sections=split_sections(text), warnings=warnings)
