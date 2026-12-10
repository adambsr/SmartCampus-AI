"""SA-48: every document change is logged by the database trigger.

Runs against a local throwaway database migrated to 0014_document_changes or later,
with the same opt-in and Neon guard as tests/test_admin_documents_db.py.
"""
from tests.test_admin_documents import PDF, URL, docx_bytes
from tests.test_admin_documents_db import DB_URL, env, pytestmark, upload  # noqa: F401


def history(client, document_id):
    response = client.get(f"{URL}/{document_id}/changes")
    assert response.status_code == 200, response.text
    return response.json()["items"]


def test_each_document_change_is_logged(env) -> None:
    client, conn, tag, admin, _ = env
    doc = upload(client, tag).json()
    path = f"{URL}/{doc['id']}"

    [created] = history(client, doc["id"])
    assert created["change_type"] == "created" and created["document_version"] == 1
    assert created["changed_by"] == admin["id"] and created["publication_status"] == "draft"

    client.patch(path, json={"title": "Frais 2026-2027 (corrigé)"})
    client.post(f"{path}/publish")
    client.post(f"{path}/versions", files={"file": ("frais.docx", docx_bytes(), "application/octet-stream")})
    client.post(f"{path}/withdraw")

    items = history(client, doc["id"])
    assert [i["change_type"] for i in items] == ["withdrawn", "new_version", "published", "updated", "created"]
    updated, published, new_version, withdrawn = items[3], items[2], items[1], items[0]
    assert updated["changed_fields"] == ["title"] and updated["changed_by"] == admin["id"]
    assert published["publication_status"] == "published"
    assert "publication_status" in published["changed_fields"]
    assert (new_version["previous_version"], new_version["document_version"]) == (1, 2)
    assert {"version", "checksum", "format"} <= set(new_version["changed_fields"])
    assert withdrawn["publication_status"] == "withdrawn" and withdrawn["changed_by"] == admin["id"]
    assert all(i["changed_at"] for i in items)


def test_bookkeeping_updates_are_ignored_and_deletions_are_kept(env) -> None:
    client, conn, tag, admin, _ = env
    doc = upload(client, tag).json()

    # A crawler run that finds the document unchanged only touches last_synced_at.
    conn.execute("UPDATE source_document SET last_synced_at = now(), updated_at = now() WHERE id = %s",
                 (doc["id"],))
    conn.execute("UPDATE source_document SET status = 'archived' WHERE id = %s", (doc["id"],))
    conn.execute("DELETE FROM source_document WHERE id = %s", (doc["id"],))
    conn.commit()

    assert client.get(f"{URL}/{doc['id']}").status_code == 404
    items = history(client, doc["id"])  # still readable after deletion
    assert [i["change_type"] for i in items] == ["deleted", "archived", "created"]
    archived = items[1]
    assert archived["changed_fields"] == ["status"] and archived["processing_status"] == "archived"
    assert archived["changed_by"] is None  # plain SQL without updated_at: no known author
    assert items[0]["document_version"] == 1 and items[0]["changed_by"] is None


def test_history_of_unknown_document_is_404(env) -> None:
    client, *_ = env
    response = client.get(f"{URL}/999999999/changes")
    assert response.status_code == 404 and response.json()["error"]["code"] == "DOCUMENT_NOT_FOUND"
