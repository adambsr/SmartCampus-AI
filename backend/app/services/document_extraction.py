"""Read the text layer of local PDF and DOCX files for downstream services."""

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal
from zipfile import BadZipFile
from zlib import error as ZlibError

import pdfplumber
from docx import Document
from docx.oxml.ns import qn
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table, _Cell
from docx.text.paragraph import Paragraph
from lxml.etree import XMLSyntaxError
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfexceptions import PDFException
from pdfminer.psparser import PSEOF, PSSyntaxError
from pdfplumber.page import Page
from pdfplumber.utils import cluster_objects
from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

ExtractionStatus = Literal["complete", "partial", "needs_ocr", "unreadable"]


@dataclass(frozen=True)
class ExtractionIssue:
    code: str
    page_number: int | None = None


@dataclass(frozen=True)
class TextBlock:
    text: str
    page_number: int | None = None


@dataclass(frozen=True)
class TableBlock:
    rows: tuple[tuple[str, ...], ...]
    page_number: int | None = None
    header_row_count: int = 0


@dataclass(frozen=True)
class Section:
    heading_path: tuple[str, ...]
    blocks: tuple[TextBlock | TableBlock, ...]
    heading_page: int | None = None


@dataclass(frozen=True)
class ExtractionResult:
    text: str
    sections: tuple[Section, ...]
    status: ExtractionStatus
    issues: tuple[ExtractionIssue, ...] = ()


_PDF_ERRORS = (PDFException, PSEOF, PSSyntaxError, ZlibError, MalformedPDFException, PdfminerException)
_DOCX_ERRORS = (BadZipFile, PackageNotFoundError, XMLSyntaxError, KeyError, ValueError)
_PDF_HEADING = re.compile(r"^(?:[IVXLCDM]+|\d+(?:\.\d+)*)\s*[.\-–—]\s+(\S.*)$")
_PAGE_COUNTER = re.compile(r"\bpage\s*:?\s*\d+\s*(?:/|sur|of)\s*\d+\b", re.IGNORECASE)
_WORD_HEADING = re.compile(r"Heading\s*([1-9])")


class _Sections:
    def __init__(self) -> None:
        self._headings: list[tuple[int, str]] = []
        self._blocks: list[TextBlock | TableBlock] = []
        self._heading_page: int | None = None
        self._sections: list[Section] = []

    def heading(self, level: int, text: str, page: int | None = None) -> None:
        self._flush()
        self._headings = [(depth, label) for depth, label in self._headings if depth < level]
        self._headings.append((level, text))
        self._heading_page = page

    def add(self, block: TextBlock | TableBlock) -> None:
        self._blocks.append(block)

    def _flush(self) -> None:
        if self._headings or self._blocks:
            self._sections.append(
                Section(tuple(label for _, label in self._headings), tuple(self._blocks), self._heading_page)
            )
        self._blocks.clear()

    def finish(self, issues: list[ExtractionIssue]) -> ExtractionResult:
        self._flush()
        sections = tuple(self._sections)
        text_parts = []
        for section in sections:
            if section.heading_path:
                text_parts.append(section.heading_path[-1])
            for block in section.blocks:
                if isinstance(block, TextBlock):
                    text_parts.append(block.text)
                else:
                    text_parts.append("\n".join(" | ".join(row) for row in block.rows))
        text = "\n\n".join(text_parts)
        if text:
            status: ExtractionStatus = "partial" if issues else "complete"
        elif issues and all(issue.code in {"needs_ocr", "empty_page"} for issue in issues) and any(
            issue.code == "needs_ocr" for issue in issues
        ):
            status = "needs_ocr"
        else:
            status = "unreadable"
            if not issues:
                issues.append(ExtractionIssue("no_text"))
        return ExtractionResult(text, sections, status, tuple(issues))


@dataclass(frozen=True)
class _PdfLine:
    text: str
    top: float
    bottom: float
    bold: bool


@dataclass(frozen=True)
class _PdfTable:
    block: TableBlock
    top: float
    bottom: float


@dataclass(frozen=True)
class _PdfPage:
    number: int
    height: float
    has_images: bool
    elements: list[_PdfLine | _PdfTable]


def _pdf_page(page: Page) -> _PdfPage:
    tables = page.find_tables()
    elements: list[_PdfLine | _PdfTable] = []
    table_boxes = []
    for table in tables:
        rows = tuple(tuple((cell or "").strip() for cell in row) for row in table.extract())
        if any(any(row) for row in rows):
            elements.append(_PdfTable(TableBlock(rows, page.page_number), table.bbox[1], table.bbox[3]))
            table_boxes.append(table.bbox)

    words = []
    for word in page.extract_words(extra_attrs=["fontname"]):
        x = (word["x0"] + word["x1"]) / 2
        y = (word["top"] + word["bottom"]) / 2
        if not any(left <= x <= right and top <= y <= bottom for left, top, right, bottom in table_boxes):
            words.append(word)
    for row in cluster_objects(words, "top", 3):
        row = sorted(row, key=lambda word: word["x0"])
        pieces = [row[0]["text"]]
        for previous, word in zip(row, row[1:]):
            gap = word["x0"] - previous["x1"]
            pieces.extend(("  " if gap >= 18 else " ", word["text"]))
        line = _PdfLine(
            "".join(pieces),
            min(word["top"] for word in row),
            max(word["bottom"] for word in row),
            all("bold" in word["fontname"].lower() for word in row),
        )
        elements.append(line)
    elements.sort(key=lambda element: element.top)
    return _PdfPage(page.page_number, page.height, bool(page.images), elements)


def _margin_key(element: _PdfLine | _PdfTable, height: float) -> tuple[str, str] | None:
    if element.bottom <= height * 0.14:
        band = "top"
    elif element.top >= height * 0.90:
        band = "bottom"
    else:
        return None
    content = element.text if isinstance(element, _PdfLine) else " ".join(
        cell for row in element.block.rows for cell in row
    )
    text = _PAGE_COUNTER.sub("page_counter", " ".join(content.split()).casefold())
    return band, text


def _pdf_sections(pages: list[_PdfPage], issues: list[ExtractionIssue]) -> ExtractionResult:
    margin_counts = Counter(
        key
        for page in pages
        for key in {_margin_key(element, page.height) for element in page.elements}
        if key is not None
    )
    has_body = any(
        margin_counts[_margin_key(element, page.height)] < 2
        for page in pages
        for element in page.elements
    )
    sections = _Sections()
    for page in pages:
        lines: list[_PdfLine] = []
        recovered = False
        for element in page.elements:
            if has_body and margin_counts[_margin_key(element, page.height)] >= 2:
                continue
            if isinstance(element, _PdfTable):
                _flush_pdf_text(sections, lines, page.number)
                sections.add(element.block)
                recovered = True
                continue
            heading = _PDF_HEADING.fullmatch(element.text)
            if heading and (element.bold or element.text[0] in "IVXLCDM"):
                _flush_pdf_text(sections, lines, page.number)
                sections.heading(1, heading[1], page.number)
                recovered = True
                continue
            if lines and element.top - lines[-1].bottom >= 6:
                _flush_pdf_text(sections, lines, page.number)
            lines.append(element)
            recovered = True
        _flush_pdf_text(sections, lines, page.number)
        if not recovered:
            if page.has_images:
                issues.append(ExtractionIssue("needs_ocr", page.number))
            elif not page.elements:
                issues.append(ExtractionIssue("empty_page", page.number))
    return sections.finish(sorted(issues, key=lambda issue: issue.page_number or 0))


def _flush_pdf_text(sections: _Sections, lines: list[_PdfLine], page_number: int) -> None:
    if lines:
        sections.add(TextBlock("\n".join(line.text for line in lines), page_number))
        lines.clear()


def _extract_pdf(stream: BinaryIO) -> ExtractionResult:
    pages = []
    issues = []
    try:
        with pdfplumber.open(stream) as pdf:
            for page in pdf.pages:
                try:
                    pages.append(_pdf_page(page))
                except _PDF_ERRORS:
                    issues.append(ExtractionIssue("page_read_failed", page.page_number))
                finally:
                    page.close()
    except _PDF_ERRORS as error:
        cause = error.args[0] if isinstance(error, PdfminerException) and error.args else error
        code = "password_required" if isinstance(cause, PDFPasswordIncorrect) else "invalid_pdf"
        issues.append(ExtractionIssue(code))
    return _pdf_sections(pages, issues)


def _word_rows(table: Table) -> tuple[tuple[str, ...], ...]:
    return tuple(
        ("",) * row.grid_cols_before
        + tuple(_word_cell(cell) for cell in row.cells)
        + ("",) * row.grid_cols_after
        for row in table.rows
    )


def _word_cell(cell: _Cell) -> str:
    pieces = []
    for block in cell.iter_inner_content():
        if isinstance(block, Paragraph):
            pieces.append(block.text)
        else:
            pieces.extend(" | ".join(row) for row in _word_rows(block))
    return "\n".join(piece for piece in pieces if piece.strip()).strip()


def _word_header_row_count(table: Table) -> int:
    count = 0
    for row in table.rows:
        properties = row._tr.trPr
        marker = properties.find(qn("w:tblHeader")) if properties is not None else None
        if marker is None or marker.get(qn("w:val")) in {"0", "false", "off"}:
            break
        count += 1
    return count


def _extract_docx(stream: BinaryIO) -> ExtractionResult:
    sections = _Sections()
    try:
        document = Document(stream)
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                rows = _word_rows(block)
                if any(any(row) for row in rows):
                    sections.add(TableBlock(rows, header_row_count=_word_header_row_count(block)))
                continue
            text = block.text.strip()
            if not text:
                continue
            style_id = block.style.style_id
            heading = _WORD_HEADING.fullmatch(style_id)
            if heading or style_id == "Title":
                sections.heading(int(heading[1]) if heading else 0, text)
            else:
                sections.add(TextBlock(text))
    except _DOCX_ERRORS:
        return sections.finish([ExtractionIssue("invalid_docx")])
    result = sections.finish([])
    if not result.text and document.element.body.xpath(".//w:drawing | .//w:pict"):
        return ExtractionResult("", (), "needs_ocr", (ExtractionIssue("needs_ocr"),))
    return result


def extract_text(path: Path) -> ExtractionResult:
    """Read an authorized path without modifying it or persisting its contents."""
    suffix = path.suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        return ExtractionResult("", (), "unreadable", (ExtractionIssue("unsupported_format"),))
    try:
        with path.open("rb") as stream:
            return _extract_pdf(stream) if suffix == ".pdf" else _extract_docx(stream)
    except FileNotFoundError:
        return ExtractionResult("", (), "unreadable", (ExtractionIssue("file_not_found"),))
    except OSError:
        return ExtractionResult("", (), "unreadable", (ExtractionIssue("file_read_failed"),))
