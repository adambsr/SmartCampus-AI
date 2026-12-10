"""SA-70 lifecycle through the real API and an opt-in disposable PostgreSQL schema."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app.core.config import get_settings
from app.services.equivalence_dossiers import get_confirmed_equivalence_input
from tests.test_appointments import account, local_api
from tests.test_equivalence_dossiers import FIXTURES, URL, transcript_bytes


def test_equivalence_lifecycle(local_api, tmp_path):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    command.upgrade(Config(str(root / "database/alembic.ini")), "0012_equivalence_dossier")
    db, client = local_api.db, local_api.client
    assert db.execute("SELECT version_num FROM alembic_version").fetchone()["version_num"] == "0012_equivalence_dossier"
    db.execute("""INSERT INTO program (institution_id, code, name, level)
                  SELECT id, 'SA70-ENG', 'Génie Test', 'ingenieur' FROM institution WHERE code = 'IIT'""")
    local_api.app.dependency_overrides[get_settings] = lambda: local_api.settings.model_copy(update={
        "equivalence_storage_dir": tmp_path / "private",
    })
    candidate, owner = account(local_api, "candidate")
    _, other = account(local_api, "candidate")
    _, staff = account(local_api, "interviewer")

    def create(headers):
        response = client.post(URL, json={"target_program_code": "sa70-eng"}, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    dossier = create(owner)
    assert dossier["request_version"] == 1 and dossier["confirmed_at"] is None
    route = f"{URL}/{dossier['id']}"
    assert client.get(route, headers=other).status_code == 404
    assert client.get(route, headers=staff).status_code == 403
    assert client.get(URL, headers=other).json() == {"items": [], "total": 0}
    assert client.post(route + "/confirm?expected_version=1", json={"confirmed": True}, headers=owner).status_code == 422

    data = transcript_bytes()
    uploaded = client.post(route + "/documents?expected_version=1", headers=owner,
                           data={"document_type": "transcript"}, files={"file": ("Relevé.docx", data)})
    assert uploaded.status_code == 201, uploaded.text
    piece = uploaded.json()["documents"][0]
    assert uploaded.json()["request_version"] == 2 and piece["parse_status"] is None
    document_route = route + f"/documents/{piece['id']}"
    assert client.get(document_route + "/file", headers=other).status_code == 404
    binary = client.get(document_route + "/file", headers=owner)
    assert binary.content == data and binary.headers["cache-control"] == "private, no-store"
    assert binary.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in binary.headers["content-disposition"]

    extracted = client.post(document_route + "/extract?expected_version=2", headers=owner)
    assert extracted.status_code == 200, extracted.text
    first, second = extracted.json()["subjects"]
    assert first["origin"] == "extracted" and first["sources"][0]["page_number"] is None
    assert second["grade"] is None and second["evidence"][0]["snippets"]["grade"] == "16"
    assert client.post(document_route + "/extract?expected_version=3", headers=owner).json() == extracted.json()

    other_dossier = create(other)
    other_route = f"{URL}/{other_dossier['id']}"
    foreign = client.post(other_route + "/subjects?expected_version=1", headers=other,
                          json={"name": "Économie", "sources": first["sources"]})
    assert foreign.status_code == 404
    manual = client.post(other_route + "/subjects?expected_version=1", headers=other, json={"name": "Économie"})
    assert manual.status_code == 201 and manual.json()["subjects"][0]["origin"] == "manual"
    assert client.post(other_route + "/confirm?expected_version=2", json={"confirmed": True}, headers=other).status_code == 200

    subject_route = route + f"/subjects/{second['subject_id']}"
    corrected = client.patch(subject_route + "?expected_version=3", json={"grade": 16, "grade_scale": 20}, headers=owner)
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["subjects"][1]["origin"] == "corrected"
    assert corrected.json()["subjects"][1]["subject_id"] == second["subject_id"]
    confirmation = client.post(route + "/confirm?expected_version=4", json={"confirmed": True}, headers=owner)
    assert confirmation.status_code == 200, confirmation.text
    matching = get_confirmed_equivalence_input(db, candidate_id=candidate, request_id=dossier["id"])
    assert matching.request_version == 4 and len(matching.subjects) == 2

    replacement = client.post(document_route + "/replacement?expected_version=4", headers=owner,
                              files={"file": ("nouveau.pdf", (FIXTURES / "mixed.pdf").read_bytes())})
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()["confirmed_at"] is None and replacement.json()["request_version"] == 5
    assert replacement.json()["documents"][0]["superseded_at"]
    assert client.get(document_route + "/file", headers=owner).content == data
    assert client.post(route + "/confirm?expected_version=5", json={"confirmed": True}, headers=owner).status_code == 422
    assert client.patch(subject_route + "?expected_version=4", json={"sources": []}, headers=owner).status_code == 409
    assert client.delete(subject_route + "?expected_version=5", headers=owner).status_code == 200
    cleared = client.patch(route + f"/subjects/{first['subject_id']}?expected_version=6", json={"sources": []}, headers=owner)
    assert cleared.status_code == 200 and cleared.json()["request_version"] == 7
    assert client.post(route + "/confirm?expected_version=7", json={"confirmed": True}, headers=owner).status_code == 200

    def edit_from_version_seven(name):
        return client.patch(route + f"/subjects/{first['subject_id']}?expected_version=7", json={"name": name},
                            headers=owner).status_code

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(edit_from_version_seven, ["Analyse appliquée", "Analyse numérique II"]))
    assert sorted(results) == [200, 409]
    final = client.get(route, headers=owner).json()
    assert final["request_version"] == 8 and final["confirmed_at"] is None
