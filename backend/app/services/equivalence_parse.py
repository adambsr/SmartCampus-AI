"""Bounded process entry point for parsing untrusted candidate documents."""

import itertools
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from docx import Document
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfpage import PDFPage

from app.services.document_extraction import TableBlock, extract_text

MAX_EVIDENCE_BYTES = 256 * 1024
MAX_PDF_PAGES = 100
MAX_ZIP_ENTRIES = 2_000
MAX_ZIP_BYTES = 50 * 1024 * 1024


class ParseError(Exception):
    """An operational or validation diagnostic safe to show to the candidate."""


def run_parser(operation: str, path: Path) -> dict:
    environment = {key: os.environ[key] for key in ("SYSTEMROOT", "WINDIR") if key in os.environ}
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    try:
        process = subprocess.run(
            [sys.executable, "-m", "app.services.equivalence_parse", operation, str(path.resolve())],
            cwd=Path(__file__).resolve().parents[2],
            env=environment,
            capture_output=True,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        raise ParseError("parse_timeout") from None
    except OSError:
        raise ParseError("parser_unavailable") from None
    if process.returncode or len(process.stdout) > MAX_EVIDENCE_BYTES + 16_384:
        raise ParseError("parse_resource_limit")
    try:
        result = json.loads(process.stdout)
    except ValueError:
        raise ParseError("parser_unavailable") from None
    if result.get("error"):
        raise ParseError(result["error"])
    return result


def inspect_file(path: Path) -> dict:
    if path.suffix.lower() == ".pdf":
        try:
            with path.open("rb") as stream:
                count = sum(1 for _ in itertools.islice(PDFPage.get_pages(stream), MAX_PDF_PAGES + 1))
        except PDFPasswordIncorrect:
            return {"page_count": None}
        if count > MAX_PDF_PAGES:
            raise ParseError("pdf_page_limit")
        if count == 0:
            raise ParseError("invalid_pdf")
        return {"page_count": count}
    with ZipFile(path) as archive:
        entries = archive.infolist()
        names = {entry.filename for entry in entries}
        if len(entries) > MAX_ZIP_ENTRIES or sum(entry.file_size for entry in entries) > MAX_ZIP_BYTES:
            raise ParseError("docx_archive_limit")
        if len(names) != len(entries) or any(entry.flag_bits & 1 for entry in entries):
            raise ParseError("invalid_docx")
        if not {"[Content_Types].xml", "_rels/.rels", "word/document.xml"} <= names:
            raise ParseError("invalid_docx")
        if any(name.lower().endswith(("vbaproject.bin", "vbadata.xml")) for name in names):
            raise ParseError("invalid_docx")
    Document(path)
    return {"page_count": None}


def parse_file(path: Path) -> dict:
    result = extract_text(path)
    blocks = []
    used_bytes = 2
    for section in result.sections:
        for block in section.blocks:
            item = {"headings": [_safe_text(heading) for heading in section.heading_path], "page_number": block.page_number}
            if isinstance(block, TableBlock):
                item["rows"] = [[_safe_text(cell) for cell in row] for row in block.rows]
            else:
                item["text"] = _safe_text(block.text)
            used_bytes += len(json.dumps(item).encode()) + 2
            if used_bytes > MAX_EVIDENCE_BYTES:
                return _parsed(result, blocks, limited=True)
            blocks.append(item)
    return _parsed(result, blocks, limited=False)


def _safe_text(value: str) -> str:
    return "".join(char for char in value if char in "\t\r\n" or ord(char) >= 32).encode(
        "utf-8", errors="replace"
    ).decode("utf-8")


def _parsed(result, blocks: list, *, limited: bool) -> dict:
    return {
        "parse_status": result.status,
        "blocks": blocks,
        "diagnostics": [{"code": issue.code, "page_number": issue.page_number} for issue in result.issues],
        "limited": limited,
    }


def main() -> None:
    if os.name == "posix":
        import resource

        memory = 384 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    operation, filename = sys.argv[1:]
    path = Path(filename)
    try:
        result = inspect_file(path) if operation == "inspect" else parse_file(path)
    except ParseError as error:
        result = {"error": str(error)}
    except MemoryError:
        result = {"error": "parse_resource_limit"}
    except Exception:
        result = {"error": f"invalid_{path.suffix[1:].lower()}" if operation == "inspect" else "parser_unavailable"}
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
