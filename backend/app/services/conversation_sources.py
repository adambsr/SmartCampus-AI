"""Check current citation eligibility while retaining historical provenance."""

import re
from collections.abc import Sequence

from psycopg import Connection
from pydantic import AnyHttpUrl, TypeAdapter, ValidationError

from app.core.errors import AppError
from app.schemas.grounded_answer import GroundedSource


_http_url = TypeAdapter(AnyHttpUrl)
_public_domain = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)", re.I)


def public_source_url(value: str | None) -> str | None:
    if (
        not value or not re.match(r"^https?://[^/]", value, re.I)
        or any(char.isspace() or ord(char) < 32 or char == "\\" for char in value)
    ):
        return None
    try:
        url = _http_url.validate_python(value)
    except ValidationError:
        return None
    host = (url.host or "").rstrip(".").lower()
    if (
        url.username is not None or url.password is not None
        or url.port != {"http": 80, "https": 443}[url.scheme]
        or not _public_domain.fullmatch(host)
        or host.rsplit(".", 1)[-1] in {"local", "localhost", "internal", "test", "invalid", "example", "onion", "lan"}
    ):
        return None
    return value


def current_documents(conn: Connection, document_ids: set[int], *, for_agent: bool = False) -> dict:
    if not document_ids:
        return {}
    sql = """SELECT id, version, source_url FROM source_document
             WHERE id = ANY(%s) AND publication_status = 'published' AND status <> 'archived'"""
    if for_agent:
        sql += " AND agent_retrieval_enabled"
    sql += " ORDER BY id"
    if for_agent:
        sql += " FOR SHARE"
    return {row["id"]: row for row in conn.execute(sql, (sorted(document_ids),)).fetchall()}


def lock_current_sources(conn: Connection, sources: Sequence[GroundedSource]) -> dict:
    if not sources:
        return {}
    documents = current_documents(conn, {source.document_id for source in sources}, for_agent=True)
    chunks = conn.execute(
        """SELECT id, document_id, document_version FROM document_chunk
           WHERE id = ANY(%s) ORDER BY id FOR SHARE""",
        (sorted({source.chunk_id for source in sources}),),
    ).fetchall()
    eligible = {(row["id"], row["document_id"], row["document_version"]) for row in chunks}
    if any(
        documents.get(source.document_id, {}).get("version") != source.document_version
        or (source.chunk_id, source.document_id, source.document_version) not in eligible
        for source in sources
    ):
        raise AppError(
            "GROUNDED_SOURCES_CHANGED", "The assistant's sources changed. Send your message again.", 409
        )
    return documents


def visible_source_url(source: dict, documents: dict) -> str | None:
    url = public_source_url(source["source_url"])
    document = documents.get(source["document_id"])
    if url and document and document["version"] == source["document_version"] and document["source_url"] == url:
        return url
    return None
