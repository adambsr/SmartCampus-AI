"""Convert the owner-confirmed IIT regulation Markdown into indexable DOCX.

Run from backend/: uv run --locked python -m scripts.prepare_corpus_v3
The source Markdown is retained. Existing DOCX files are never rewritten.
"""

import csv
import hashlib
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt, RGBColor

from app.services.document_extraction import extract_text


CORPUS = Path(__file__).resolve().parents[3] / "Corpus-Rag-V3"
SOURCE = CORPUS / "docs_reglement"
OUTPUT = CORPUS / "01_documents_a_indexer"
MANIFEST = CORPUS / "02_controle_hors_index" / "manifest_documents.csv"
COVERAGE = CORPUS / "02_controle_hors_index" / "couverture_reglements.csv"
CATEGORIES = {
    "01_examens": "regulation",
    "02_assiduite": "regulation",
    "03_notes_reclamations": "regulation",
    "04_integrite_ia": "regulation",
    "05_stages_pfe": "career",
    "06_bibliotheque": "student_services",
    "07_droits_vie_etudiante": "regulation",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_markdown(path: Path) -> list[tuple[int, str]]:
    blocks = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line:
            continue
        level = len(line) - len(line.lstrip("#")) if line.startswith("#") else 0
        blocks.append((level, line[level:].strip() if level else line))
    if not blocks or blocks[0][0] != 1 or any(level not in (0, 1, 2) for level, _ in blocks):
        raise ValueError(f"Unexpected Markdown structure: {path}")
    return blocks


def convert(path: Path, target: Path) -> tuple[str, int]:
    blocks = parse_markdown(path)
    source_fingerprint = f"Source Markdown: {path.name}; SHA-256: {sha256(path)}"
    if target.exists():
        existing = Document(target)
        if existing.core_properties.keywords == source_fingerprint:
            extracted = extract_text(target)
            expected = [value for _, value in blocks]
            actual = [part for part in extracted.text.split("\n\n") if part]
            if extracted.status == "complete" and actual == expected:
                return blocks[0][1], sum(level == 2 for level, _ in blocks)
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(0.8)
    section.left_margin = section.right_margin = Inches(0.9)
    styles = document.styles
    styles["Normal"].font.name = "Aptos"
    styles["Normal"].font.size = Pt(10.5)
    styles["Normal"].paragraph_format.space_after = Pt(8)
    for name, size in (("Title", 17), ("Heading 1", 12)):
        style = styles[name]
        style.font.name = "Aptos Display" if name == "Title" else "Aptos"
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(22, 39, 58)
        style.paragraph_format.space_before = Pt(12 if name == "Heading 1" else 0)
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.keep_with_next = True
    for level, value in blocks:
        style = "Title" if level == 1 else "Heading 1" if level == 2 else "Normal"
        paragraph = document.add_paragraph(value, style=style)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    document.core_properties.title = blocks[0][1]
    document.core_properties.subject = "Règlement officiel IIT"
    document.core_properties.keywords = source_fingerprint
    document.save(target)
    extracted = extract_text(target)
    expected = [value for _, value in blocks]
    actual = [part for part in extracted.text.split("\n\n") if part]
    if extracted.status != "complete" or actual != expected:
        target.unlink(missing_ok=True)
        raise ValueError(f"DOCX extraction differs from source: {path.name}")
    return blocks[0][1], sum(level == 2 for level, _ in blocks)


def main() -> None:
    with MANIFEST.open(newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        fieldnames = reader.fieldnames or []
        rows = list(reader)
    if len(rows) != 15 or any(row["filename"] in {f"IIT_REG_{key}.docx" for key in CATEGORIES} for row in rows):
        # A rerun is allowed after the complete manifest has been written.
        if len(rows) != 22:
            raise ValueError("Unexpected manifest inventory")
    original = {row["filename"]: row["sha256"] for row in rows if row["filename"] not in
                {f"IIT_REG_{key}.docx" for key in CATEGORIES}}
    if len(original) != 15 or any(sha256(OUTPUT / name) != checksum for name, checksum in original.items()):
        raise ValueError("An original Corpus V3 DOCX changed or is missing")
    rows = [row for row in rows if row["filename"] in original]
    for stem, category in CATEGORIES.items():
        source = SOURCE / f"{stem}.md"
        name = f"IIT_REG_{stem}.docx"
        title, sections = convert(source, OUTPUT / name)
        rows.append({
            "filename": name, "title": title, "institution": "IIT",
            "document_type": category, "academic_year": "", "program_code": "",
            "language": "fr", "source_status":
            f"Règlement officiel IIT confirmé par le propriétaire; source conservée: docs_reglement/{source.name}; SHA-256 source: {sha256(source)}",
            "sections": str(sections), "publication_recommendation": "draft_review_then_publish",
            "source_url": "", "sha256": sha256(OUTPUT / name),
        })
    with MANIFEST.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    seen_bodies = {}
    for row in rows:
        for section in extract_text(OUTPUT / row["filename"]).sections:
            body = " ".join(" ".join(str(block).split()) for block in section.blocks)
            if not body.strip():
                continue
            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if digest in seen_bodies:
                raise ValueError(f"Repeated section content: {row['filename']} and {seen_bodies[digest]}")
            seen_bodies[digest] = row["filename"]
    with COVERAGE.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("source_markdown", "source_sha256", "indexable_docx", "docx_sha256",
                         "institution", "document_type", "language", "sections", "provenance"))
        for row in rows[15:]:
            source = SOURCE / (row["filename"].removeprefix("IIT_REG_").removesuffix(".docx") + ".md")
            writer.writerow((f"docs_reglement/{source.name}", sha256(source), row["filename"],
                             row["sha256"], row["institution"], row["document_type"],
                             row["language"], row["sections"], "official IIT regulation confirmed by owner"))
    print(f"Verified {len(rows)} DOCX files; {sum(int(row['sections']) for row in rows)} canonical sections")


if __name__ == "__main__":
    main()
