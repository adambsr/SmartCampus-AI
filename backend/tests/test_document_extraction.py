from pathlib import Path

import pytest
from docx import Document
from PIL import Image

from app.services.document_extraction import ExtractionIssue, TableBlock, TextBlock, extract_text

PDF_FIXTURES = Path(__file__).with_name("fixtures") / "document_extraction"


def test_pdf_keeps_program_sections_and_page_references() -> None:
    result = extract_text(PDF_FIXTURES / "admissions.pdf")

    assert result.status == "complete"
    assert result.issues == ()
    assert "Dossier d'admission IIT" not in result.text
    assert "Page :" not in result.text
    assert result.sections[0].heading_path == ()
    civil, computing = result.sections[1:]
    assert civil.heading_path == ("Génie Civil",)
    assert civil.heading_page == 1
    assert civil.blocks == (TableBlock((("Spécialité", "Condition"), ("Construction", "Licence")), 1),)
    assert computing.heading_path == ("Génie Informatique",)
    assert computing.heading_page == 2
    assert computing.blocks == (TextBlock("Réseaux et systèmes", 2),)


def test_mixed_pdf_returns_readable_text_and_page_diagnostics() -> None:
    result = extract_text(PDF_FIXTURES / "mixed.pdf")

    assert result.status == "partial"
    assert result.issues == (ExtractionIssue("needs_ocr", 2), ExtractionIssue("empty_page", 3))
    assert result.sections[0].heading_path == ()
    assert result.sections[0].blocks == (
        TextBlock("Texte sans titre", 1),
        TextBlock("Dernière page lisible", 4),
    )


def test_image_only_files_need_ocr(tmp_path: Path) -> None:
    image_file = tmp_path / "page.png"
    scanned_pdf = tmp_path / "scan.pdf"
    scanned_docx = tmp_path / "scan.docx"
    with Image.new("RGB", (32, 32), "white") as image:
        image.save(image_file)
        image.save(scanned_pdf)
    document = Document()
    document.add_picture(str(image_file))
    document.save(scanned_docx)

    for path, page in ((scanned_pdf, 1), (scanned_docx, None)):
        result = extract_text(path)
        assert result.status == "needs_ocr"
        assert result.issues == (ExtractionIssue("needs_ocr", page),)
        assert result.text == ""
        assert result.sections == ()


def test_docx_keeps_headings_paragraphs_and_table_cells_in_order(tmp_path: Path) -> None:
    document = Document()
    document.add_heading("Relevé de notes", 0)
    document.add_heading("Licence", 1)
    document.add_heading("Semestre 1", 2)
    document.add_paragraph("Année universitaire")
    table = document.add_table(rows=2, cols=2)
    for row, labels in zip(table.rows, (("Matière", "Note"), ("Mathématiques", "16/20"))):
        for cell, label in zip(row.cells, labels):
            cell.text = label
    document.add_paragraph("Résultat validé")
    document.add_heading("Semestre 2", 2)
    document.add_paragraph("Résultat en attente")
    path = tmp_path / "transcript.DOCX"
    document.save(path)

    result = extract_text(path)

    assert result.status == "complete"
    first, second = result.sections[-2:]
    assert first.heading_path == ("Relevé de notes", "Licence", "Semestre 1")
    assert first.blocks == (
        TextBlock("Année universitaire"),
        TableBlock((("Matière", "Note"), ("Mathématiques", "16/20"))),
        TextBlock("Résultat validé"),
    )
    assert second.heading_path == ("Relevé de notes", "Licence", "Semestre 2")
    assert result.text.index("Année universitaire") < result.text.index("Mathématiques | 16/20")
    assert result.text.index("Mathématiques | 16/20") < result.text.index("Résultat validé")


@pytest.mark.parametrize(
    ("name", "contents", "code"),
    [
        ("broken.pdf", b"%PDF-1.7\n", "invalid_pdf"),
        ("broken.docx", b"not a DOCX", "invalid_docx"),
        ("unsupported.txt", b"content", "unsupported_format"),
        ("missing.pdf", None, "file_not_found"),
    ],
)
def test_invalid_files_are_reported(tmp_path: Path, name: str, contents: bytes | None, code: str) -> None:
    path = tmp_path / name
    if contents is not None:
        path.write_bytes(contents)

    result = extract_text(path)

    assert result.status == "unreadable"
    assert result.issues == (ExtractionIssue(code),)
    assert result.text == ""


def test_encrypted_pdf_requires_a_password() -> None:
    result = extract_text(PDF_FIXTURES / "encrypted.pdf")

    assert result.status == "unreadable"
    assert result.issues == (ExtractionIssue("password_required"),)


def test_blank_docx_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "empty.docx"
    Document().save(path)

    result = extract_text(path)

    assert result.status == "unreadable"
    assert result.issues == (ExtractionIssue("no_text"),)
