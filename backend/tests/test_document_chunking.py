from pathlib import Path

import pytest
from docx import Document
from docx.oxml import OxmlElement
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import WhitespaceSplit

from app.core.config import Settings
from app.services import document_chunking
from app.services.document_chunking import chunk_document
from app.services.document_extraction import ExtractionResult, Section, TableBlock, TextBlock, extract_text

CHUNK_TOKENS = 400
OVERLAP_TOKENS = 60


@pytest.fixture(autouse=True)
def tokenizer(monkeypatch: pytest.MonkeyPatch) -> Tokenizer:
    local = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    local.pre_tokenizer = WhitespaceSplit()
    monkeypatch.setattr(document_chunking, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_chunking, "_get_tokenizer", lambda model, revision: local)
    return local


def test_heading_and_pdf_pages_follow_the_source(tokenizer: Tokenizer) -> None:
    extracted = ExtractionResult("", (
        Section(("Admissions", "Génie Civil"), (TextBlock("Licence en construction", 1), TextBlock("Diplôme", 2))),
        Section((), (TextBlock("Texte sans titre fiable", 4),)),
    ), "complete")

    civil, untitled = chunk_document(extracted, document_id=12, version=3)

    assert civil.content == "Admissions > Génie Civil\n\nLicence en construction\n\nDiplôme"
    assert civil.heading_path == "Admissions > Génie Civil"
    assert civil.metadata == {"page_start": 1, "page_end": 2}
    assert (civil.document_id, civil.document_version, civil.chunk_index) == (12, 3, 0)
    assert civil.token_count == len(tokenizer.encode(civil.content).ids)
    assert untitled.heading_path is None
    assert untitled.chunk_index == 1
    assert untitled.metadata == {"page_start": 4, "page_end": 4}


def test_long_prose_overlaps_within_its_section_only(tokenizer: Tokenizer) -> None:
    text = " ".join(f"token{i}" for i in range(1000))
    extracted = ExtractionResult("", (
        Section(("Conditions",), (TextBlock(text, 1),)),
        Section(("Tarifs",), (TextBlock("Frais de scolarité", 2),)),
    ), "complete")

    *conditions, fees = chunk_document(extracted, document_id=12, version=1)

    assert len(conditions) >= 3
    bodies = [part.content.split("\n\n", 1)[1].split() for part in conditions]
    recovered: set[str] = set()
    for words in bodies:
        if recovered:
            assert 0 < len(recovered.intersection(words)) <= OVERLAP_TOKENS
        recovered.update(words)
    assert recovered == set(text.split())
    assert fees.content == "Tarifs\n\nFrais de scolarité"
    for part in [*conditions, fees]:
        assert part.token_count == len(tokenizer.encode(part.content).ids)
        assert part.token_count + 1 <= CHUNK_TOKENS


def test_chunk_budget_reserves_the_end_of_sequence_token() -> None:
    text = " ".join(["contenu"] * (CHUNK_TOKENS - 1))
    extracted = ExtractionResult("", (Section((), (TextBlock(text),)),), "complete")

    chunk, = chunk_document(extracted, document_id=12, version=1)

    assert chunk.token_count == CHUNK_TOKENS - 1


def test_chunk_document_uses_the_configured_budget_and_tokenizer(
    monkeypatch: pytest.MonkeyPatch, tokenizer: Tokenizer
) -> None:
    monkeypatch.setenv("CHUNK_TOKENS", "30")
    monkeypatch.setenv("CHUNK_OVERLAP_TOKENS", "0")
    monkeypatch.setenv("EMBEDDING_SPECIAL_TOKENS", "2")
    monkeypatch.setenv("EMBEDDING_TOKENIZER_MODEL", "Example/Tokenizer")
    monkeypatch.setenv("EMBEDDING_TOKENIZER_REVISION", "test-revision")

    def load_tokenizer(model: str, revision: str) -> Tokenizer:
        assert (model, revision) == ("Example/Tokenizer", "test-revision")
        return tokenizer

    monkeypatch.setattr(document_chunking, "_get_tokenizer", load_tokenizer)
    words = [f"condition{i}" for i in range(70)]
    text = " ".join(words)
    extracted = ExtractionResult(text, (Section((), (TextBlock(text),)),), "complete")

    chunks = chunk_document(extracted, document_id=12, version=1)

    assert len(chunks) > 1
    assert all(chunk.token_count <= 28 for chunk in chunks)
    assert [word for chunk in chunks for word in chunk.content.split()] == words


def test_oversized_paragraph_prefers_whole_sentences() -> None:
    first = " ".join(f"condition{i}" for i in range(220)) + "."
    second = " ".join(f"exception{i}" for i in range(220)) + "."
    extracted = ExtractionResult("", (Section(("Admissions",), (TextBlock(f"{first} {second}"),)),), "complete")

    a, b = chunk_document(extracted, document_id=12, version=1)

    assert a.content.endswith(first)
    assert b.content.endswith(second)


def test_table_chunks_repeat_headers_and_keep_fees_with_programs() -> None:
    headers = ("Filière", "Frais annuels", "Conditions")
    explanation = " ".join(["admissible"] * 260)
    extracted = ExtractionResult("", (Section(("Tarifs",), (
        TableBlock((headers, ("Génie Civil", "7 500 TND", explanation),
                    ("Génie Industriel", "8 000 TND", explanation)), 3),
    )),), "complete")

    civil, industrial = chunk_document(extracted, document_id=12, version=1)

    assert civil.content.startswith("Tarifs\n\nFilière | Frais annuels | Conditions\nGénie Civil | 7 500 TND")
    assert industrial.content.startswith("Tarifs\n\nFilière | Frais annuels | Conditions\nGénie Industriel | 8 000 TND")
    assert civil.metadata == industrial.metadata == {"page_start": 3, "page_end": 3}


def test_oversized_row_repeats_the_identifier_and_column_label() -> None:
    values = " ".join(f"valeur{i}" for i in range(650))
    table = TableBlock((("Filière", "Conditions"), ("Génie Civil", values)), 5, header_row_count=1)
    extracted = ExtractionResult("", (Section((), (table,)),), "complete")

    chunks = chunk_document(extracted, document_id=12, version=1)

    relevant = [chunk for chunk in chunks if "valeur" in chunk.content]
    assert len(relevant) == 2
    assert all("Génie Civil — Conditions :" in chunk.content for chunk in relevant)
    assert set(values.split()) == {
        word for chunk in relevant for word in chunk.content.split() if word.startswith("valeur")
    }
    assert all(chunk.token_count <= CHUNK_TOKENS for chunk in chunks)


def test_docx_marks_explicit_table_headers(tmp_path: Path) -> None:
    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for row, cells in zip(table.rows, (("Label personnalisé", "Détail"), ("A", "Exemple"))):
        for cell, text in zip(row.cells, cells):
            cell.text = text
    path = tmp_path / "labels.docx"
    document.save(path)

    extracted = extract_text(path)

    assert extracted.sections[0].blocks[0] == TableBlock(
        (("Label personnalisé", "Détail"), ("A", "Exemple")), header_row_count=1
    )
    assert chunk_document(extracted, document_id=12, version=1)[0].metadata == {}


def test_unreadable_file_has_no_chunks_but_partial_text_is_usable() -> None:
    assert chunk_document(ExtractionResult("", (), "needs_ocr"), document_id=12, version=1) == []
    partial = ExtractionResult("Texte lisible", (Section((), (TextBlock("Texte lisible", 2),)),), "partial")
    assert chunk_document(partial, document_id=12, version=1)[0].content == "Texte lisible"


def test_long_tariff_preserves_schedule_boundaries():
    fees = "Total 5800 TND. " + "information " * 390
    fees += "Paiement mensuel : 15/01/2027. Paiement trimestriel : 15/03/2027. "
    fees += "Échéancier semestriel : deux tranches. Dates non confirmées."
    doc = ExtractionResult(fees, (Section(("Frais IIT",), (TextBlock(fees),)),), "complete")
    chunks = chunk_document(doc, document_id=1, version=1)
    assert len(chunks) == 4
    assert "Dates non confirmées" in chunks[-1].content
    assert "15/" not in chunks[-1].content
    assert all(c.token_count <= 399 for c in chunks)
