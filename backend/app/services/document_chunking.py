"""Turn SA-44 sections into passages for the configured embedding model."""

import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache

from tokenizers import Tokenizer

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.services.document_extraction import ExtractionResult, Section, TableBlock, TextBlock

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_COMMON_TABLE_LABELS = {
    "année", "condition", "conditions", "crédits", "durée", "filière", "formation", "frais",
    "frais annuels", "frais de scolarité", "frais d’inscription", "matière", "montant", "note",
    "programme", "semestre", "spécialité", "tarif", "unité d’enseignement",
}


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    document_id: int
    document_version: int
    content: str
    heading_path: str | None
    token_count: int
    metadata: dict[str, int]


@dataclass(frozen=True)
class _Piece:
    text: str
    page: int | None
    prose: bool = True


@lru_cache(maxsize=1)
def _get_tokenizer(model: str, revision: str) -> Tokenizer:
    try:
        return Tokenizer.from_pretrained(model, revision=revision)
    except Exception:
        # The Hub loader and native tokenizer raise different errors for unavailable or corrupt assets.
        raise AppError("EMBEDDING_TOKENIZER_UNAVAILABLE", "The embedding tokenizer could not be loaded.", 503) from None


class _Budget:
    def __init__(self, tokenizer: Tokenizer, heading: str, settings: Settings) -> None:
        self.tokenizer = tokenizer
        self.content_tokens = settings.chunk_tokens - settings.embedding_special_tokens
        self.overlap_tokens = settings.chunk_overlap_tokens
        self.heading = heading
        if self.count(heading) > self.content_tokens // 2:
            self.heading = next(self.suffixes(heading, self.content_tokens // 2), "")
        self.body_tokens = self.content_tokens - self.count(self.render(""))

    def offsets(self, text: str) -> list[tuple[int, int]]:
        return self.tokenizer.encode(text, add_special_tokens=False).offsets

    def count(self, text: str) -> int:
        return len(self.offsets(text))

    def render(self, body: str) -> str:
        return f"{self.heading}\n\n{body}" if self.heading else body

    def fits(self, body: str) -> bool:
        return self.count(self.render(body)) <= self.content_tokens

    def suffixes(self, text: str, limit: int) -> Iterator[str]:
        if limit <= 0:
            return
        offsets = self.offsets(text)
        previous = None
        for start, _ in offsets[-limit:]:
            suffix = text[start:].strip()
            if suffix and suffix != previous and self.count(suffix) <= limit:
                yield suffix
            previous = suffix

    def split(self, text: str, *, label: str = "", reserve: int = 0) -> Iterator[str]:
        """Split with token offsets and check each rendered substring's exact size."""
        maximum = self.content_tokens - reserve
        room = max(1, maximum - self.count(self.render(label)))
        ends = sorted({end for _, end in self.offsets(text)} | {len(text)})
        start = 0
        while start < len(text):
            first = bisect_right(ends, start)
            last = min(first + room, len(ends)) - 1
            for end in reversed(ends[first : last + 1]):
                piece = text[start:end].strip()
                if self.count(self.render(label + piece)) <= maximum:
                    if piece:
                        yield label + piece
                    start = end
                    break
            else:
                raise ValueError("A chunk prefix leaves insufficient space for its source text.")


def _prose_pieces(block: TextBlock, budget: _Budget) -> Iterator[_Piece]:
    text = block.text.strip()
    if not text:
        return
    if budget.fits(text):
        yield _Piece(text, block.page_number)
        return
    for sentence in _SENTENCE_END.split(text):
        if budget.fits(sentence):
            yield _Piece(sentence, block.page_number)
        else:
            reserve = min(budget.overlap_tokens, budget.body_tokens // 2)
            for part in budget.split(sentence, reserve=reserve):
                yield _Piece(part, block.page_number)


def _table_headers(block: TableBlock) -> tuple[tuple[str, ...], ...]:
    if block.header_row_count:
        return block.rows[:block.header_row_count]
    if len(block.rows) < 2:
        return ()
    labels = [" ".join(cell.lower().replace("'", "’").split()) for cell in block.rows[0] if cell.strip()]
    if len(labels) >= 2 and all(label in _COMMON_TABLE_LABELS for label in labels):
        return block.rows[:1]
    return ()


def _split_table_row(
    row: tuple[str, ...], headers: tuple[tuple[str, ...], ...], budget: _Budget
) -> Iterator[str]:
    identifier = next((cell.strip() for cell in row if cell.strip()), "")
    context_tokens = min(budget.content_tokens // 6, budget.body_tokens // 2)
    for column, cell in enumerate(row):
        cell = cell.strip()
        if not cell:
            continue
        labels = [line[column].strip() for line in headers if column < len(line) and line[column].strip()]
        column_label = " > ".join(dict.fromkeys(labels)) or f"Colonne {column + 1}"
        context = f"{identifier} — {column_label}" if cell != identifier else column_label
        if budget.count(context) > context_tokens:
            # Keep both parts visible even when a source uses very long table labels.
            prefix = next(budget.suffixes(column_label, context_tokens // 2), "")
            row_label = next(budget.suffixes(identifier, context_tokens // 2), "") if cell != identifier else ""
            context = " — ".join(part for part in (row_label, prefix) if part)
        yield from budget.split(cell, label=f"{context} : " if context else "")


def _table_pieces(block: TableBlock, budget: _Budget) -> Iterator[_Piece]:
    headers = _table_headers(block)
    header_lines = [" | ".join(row) for row in headers]
    rows = [row for row in block.rows[len(headers):] if any(cell.strip() for cell in row)]
    lines = header_lines.copy()
    for row in rows:
        row_text = " | ".join(row)
        if budget.fits("\n".join([*lines, row_text])):
            lines.append(row_text)
            continue
        if len(lines) > len(header_lines):
            yield _Piece("\n".join(lines), block.page_number, prose=False)
        lines = header_lines.copy()
        if budget.fits("\n".join([*lines, row_text])):
            lines.append(row_text)
        else:
            for part in _split_table_row(row, headers, budget):
                yield _Piece(part, block.page_number, prose=False)
    if len(lines) > len(header_lines):
        yield _Piece("\n".join(lines), block.page_number, prose=False)
    elif not rows and header_lines:
        for part in budget.split("\n".join(header_lines)):
            yield _Piece(part, block.page_number, prose=False)


def _body(pieces: list[_Piece]) -> str:
    return "\n\n".join(piece.text for piece in pieces)


def _overlap(previous: list[_Piece], incoming: _Piece, budget: _Budget) -> list[_Piece]:
    if not incoming.prose or not budget.overlap_tokens:
        return []
    tail: list[_Piece] = []
    for piece in reversed(previous):
        if not piece.prose:
            break
        for suffix in budget.suffixes(piece.text, budget.overlap_tokens):
            candidate = [_Piece(suffix, piece.page), *tail]
            if budget.count(_body(candidate)) <= budget.overlap_tokens and budget.fits(_body([*candidate, incoming])):
                tail = candidate
                break
        else:
            break
        if tail[0].text != piece.text:
            break
    return tail


_PAYMENT_SECTION = re.compile(
    r"(?=(?:Paiement|Échéancier)\s+(?:mensuel|trimestriel|semestriel)\b)", re.I,
)


def _pack_section(section: Section, budget: _Budget) -> Iterator[list[_Piece]]:
    current: list[_Piece] = []
    for block in section.blocks:
        # Keep each installment plan with its own dates and uncertainty notes.
        # Restart overlap at schedule boundaries just as for a new heading.
        if isinstance(block, TextBlock) and "frais" in budget.heading.lower() and not budget.fits(block.text):
            plans = [part.strip() for part in _PAYMENT_SECTION.split(block.text) if part.strip()]
            if len(plans) > 1:
                if current:
                    yield current
                    current = []
                for plan in plans:
                    group = Section(section.heading_path, (TextBlock(plan, block.page_number),))
                    yield from _pack_section(group, budget)
                continue
        pieces = _prose_pieces(block, budget) if isinstance(block, TextBlock) else _table_pieces(block, budget)
        for piece in pieces:
            if current and not budget.fits(_body([*current, piece])):
                yield current
                current = _overlap(current, piece, budget)
            current.append(piece)
    if current:
        yield current


def chunk_document(extracted: ExtractionResult, *, document_id: int, version: int) -> list[Chunk]:
    """Prepare repeatable, source-aware passages. Callers decide when to index partial results."""
    if extracted.status in {"needs_ocr", "unreadable"} or not any(section.blocks for section in extracted.sections):
        return []
    settings = get_settings()
    tokenizer = _get_tokenizer(settings.embedding_tokenizer_model, settings.embedding_tokenizer_revision)
    chunks = []
    for section in extracted.sections:
        heading = " > ".join(label.strip() for label in section.heading_path if label.strip())
        budget = _Budget(tokenizer, heading, settings)
        for pieces in _pack_section(section, budget):
            content = budget.render(_body(pieces))
            pages = [piece.page for piece in pieces if piece.page is not None]
            metadata = {"page_start": min(pages), "page_end": max(pages)} if pages else {}
            chunks.append(Chunk(
                chunk_index=len(chunks),
                document_id=document_id,
                document_version=version,
                content=content,
                heading_path=heading or None,
                token_count=budget.count(content),
                metadata=metadata,
            ))
    return chunks
