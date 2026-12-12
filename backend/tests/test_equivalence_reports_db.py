"""SA-72 transactions through the API on opt-in disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest

from app.services import equivalence_reports, study_plans
from tests.test_appointments import account, local_api, race
from tests.test_equivalence_dossiers import URL

ADMIN = "/api/v1/admin/equivalence-reports"


@pytest.fixture
def setup_report(local_api):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    command.upgrade(Config(str(root / "database/alembic.ini")), "0018_equivalence_report")
    db, client = local_api.db, local_api.client
    db.execute("""INSERT INTO program (institution_id, code, name, level)
                  SELECT id, 'IIT-ING-GI', 'GI', 'ingenieur' FROM institution WHERE code = 'IIT'""")
    db.execute("""INSERT INTO program (institution_id, code, name, level)
                  SELECT id, 'TEST-SECOND', 'Other', 'ingenieur' FROM institution WHERE code = 'IIT'""")
    plan = next(plan for path in study_plans.plan_files()
                if (plan := study_plans.read_plan_file(path)).program_code == "IIT-ING-GI")
    candidate_id, candidate = account(local_api, "candidate")
    admin_id, admin = account(local_api, "admin")
    response = client.post(URL, headers=candidate, json={"target_program_code": plan.program_code, "target_year": 3})
    assert response.status_code == 201, response.text
    request_id = response.json()["id"]
    dossier = f"{URL}/{request_id}"
    document = db.execute(
        """INSERT INTO equivalence_document (request_id, document_type, storage_key, original_name,
                    format, mime_type, size_bytes, sha256, page_count)
           VALUES (%s, 'transcript', 'private/fixture.pdf', 'fixture.pdf', 'pdf', 'application/pdf',
                   1, repeat('a', 64), 2) RETURNING id""",
        (request_id,),
    ).fetchone()["id"]
    subject = client.post(dossier + "/subjects?expected_version=1", headers=candidate,
                          json={"name": "Programmation Python", "hours": {"total": 30}, "sources": [
                              {"document_id": document, "document_type": "transcript", "page_number": 1},
                          ]})
    assert subject.status_code == 201, subject.text
    assert client.post(dossier + "/confirm?expected_version=2", headers=candidate, json={"confirmed": True}).status_code == 200
    return local_api, dossier, plan, candidate_id, candidate, admin_id, admin


def test_report_lifecycle_persists_each_version_and_decision(setup_report):
    api, dossier, plan, candidate_id, candidate, admin_id, admin = setup_report
    client = api.client
    _, other = account(api, "candidate")
    _, interviewer = account(api, "interviewer")
    study_plans.load_study_plan(api.db, plan)
    options = client.get(URL + "/target-options", headers=candidate, params={"program_code": plan.program_code})
    assert options.status_code == 200, options.text
    assert {"target_year": 3, "tracks": ["ARSI", "GLID"]} in options.json()["years"]
    reports = dossier + "/reports"
    path = reports + "?expected_version=2"
    assert client.post(path, headers=other).status_code == 404
    first, second = race(api, lambda c: c.post(path, headers=candidate), lambda c: c.post(path, headers=candidate))
    assert sorted((first.status_code, second.status_code)) == [200, 201], (first.text, second.text)
    assert first.json() == second.json()
    report = first.json()
    report_id = report["id"]
    assert report["review_status"] == "pending_review"
    assert report["comparison"]["status"] == "insufficient_evidence"
    assert report["comparison"]["overall_rate"] is None
    assert report["comparison"]["scope"]["target_year"] == 3
    source = report["input"]["subjects"][0]["sources"][0]
    assert source["page_number"] == 1
    assert report["document_references"] == [
        {"document_id": source["document_id"], "document_type": "transcript", "sha256": "a" * 64},
    ]
    assert client.get(f"{reports}/{report_id}", headers=other).status_code == 404
    assert client.get(dossier + "/documents/1/file", headers=admin).status_code == 403
    assert client.patch(dossier + "?expected_version=2", headers=candidate,
                        json={"target_program_code": "TEST-SECOND"}).status_code == 409

    approval = {"outcome": "approved", "justification": "Éléments évalués par le responsable."}
    decision_url = f"{ADMIN}/{report_id}/decision"
    for headers in (candidate, other, interviewer):
        assert client.post(decision_url, headers=headers, json=approval).status_code == 403
    decision = client.post(decision_url, headers=admin, json=approval)
    assert decision.status_code == 200, decision.text
    assert decision.json()["decision"]["reviewer_id"] == admin_id
    visible = client.get(f"{reports}/{report_id}", headers=candidate).json()
    assert visible["decision"]["justification"] == approval["justification"]
    assert "reviewer_id" not in visible["decision"]
    assert client.post(path, headers=candidate).json()["id"] == report_id

    change = client.patch(dossier + "?expected_version=2", headers=candidate, json={"target_track": "GLID"})
    assert change.status_code == 200, change.text
    assert change.json()["request_version"] == 3 and change.json()["confirmed_at"] is None
    assert client.post(reports + "?expected_version=3", headers=candidate).status_code == 409
    assert client.post(dossier + "/confirm?expected_version=3", headers=candidate, json={"confirmed": True}).status_code == 200
    new_report = client.post(reports + "?expected_version=3", headers=candidate)
    assert new_report.status_code == 201, new_report.text
    new = new_report.json()
    assert new["comparison"]["scope"]["track"] == "GLID"
    assert new["review_status"] == "pending_review"
    history = client.get(reports, headers=candidate).json()
    assert [(item["id"], item["review_status"], item["stale_reason"]) for item in history["items"]] == [
        (new["id"], "pending_review", None), (report_id, "approved", "dossier_changed"),
    ]

    with api.connect() as fresh:
        row = fresh.execute(
            "SELECT * FROM equivalence_report WHERE id = %s", (report_id,),
        ).fetchone()
        assert row["generated_by"] == candidate_id
        assert row["curriculum_snapshot"]["subjects"][0]["source_page"] >= 1
        assert row["input_snapshot"] == report["input"]
        assert row["comparison_snapshot"] == report["comparison"]

    second_admin_id, second_admin = account(api, "admin")
    final_url = f"{ADMIN}/{new['id']}/decision"
    results = race(api,
                   lambda c: c.post(final_url, headers=admin, json=approval),
                   lambda c: c.post(final_url, headers=second_admin, json={**approval, "outcome": "rejected"}))
    assert sorted(result.status_code for result in results) == [200, 409]
    final = client.get(f"{ADMIN}/{new['id']}", headers=admin).json()
    assert final["review_status"] in {"approved", "rejected"}
    assert final["decision"]["reviewer_id"] in {admin_id, second_admin_id}


def test_curriculum_change_is_serialized_with_decision(setup_report, monkeypatch):
    api, dossier, plan, _, candidate, _, admin = setup_report
    client = api.client
    path = dossier + "/reports?expected_version=2"
    missing_plan = client.post(path, headers=candidate)
    assert missing_plan.status_code == 201, missing_plan.text
    assert missing_plan.json()["comparison"]["scope"]["study_plan_id"] is None

    waiting = Event()
    decision_pid = None
    original_lock = equivalence_reports._lock_curriculum

    def observed_lock(db, program_id):
        nonlocal decision_pid
        decision_pid = db.info.backend_pid
        waiting.set()
        return original_lock(db, program_id)

    monkeypatch.setattr(equivalence_reports, "_lock_curriculum", observed_lock)
    with ThreadPoolExecutor(max_workers=1) as worker:
        with api.connect() as importing, importing.transaction():
            imported = study_plans.load_study_plan(importing, plan)
            decision = worker.submit(client.post, f"{ADMIN}/{missing_plan.json()['id']}/decision",
                                     headers=admin, json={"outcome": "rejected", "justification": "Aucun plan disponible."})
            assert waiting.wait(timeout=5)
            deadline = monotonic() + 5
            while not api.db.execute(
                "SELECT %s = ANY(pg_blocking_pids(%s)) AS blocked",
                (importing.info.backend_pid, decision_pid),
            ).fetchone()["blocked"]:
                if monotonic() >= deadline:
                    pytest.fail("The decision did not wait for the curriculum import transaction.")
                sleep(0.02)
        response = decision.result(timeout=10)
    assert response.status_code == 409 and response.json()["error"]["code"] == "EQUIVALENCE_REPORT_STALE"
    generated = client.post(path, headers=candidate)
    assert generated.status_code == 201, generated.text
    assert generated.json()["comparison"]["scope"]["study_plan_id"] == imported["study_plan_id"]

    revised = study_plans.load_study_plan(api.db, plan.model_copy(update={"title": plan.title + " corrigé"}))
    assert revised["study_plan_id"] == imported["study_plan_id"]
    current = client.get(f"{ADMIN}/{generated.json()['id']}", headers=admin).json()
    assert current["stale_reason"] == "curriculum_changed"
    assert current["comparison"]["scope"]["study_plan_title"] == plan.title
    assert client.get(ADMIN, headers=admin).json()["total"] == 0
    assert client.get(ADMIN, headers=admin, params={"include_stale": True}).json()["total"] == 2
    assert client.post(path, headers=candidate).status_code == 201


def test_correction_and_decision_are_serialized(setup_report):
    api, dossier, _, _, candidate, _, admin = setup_report
    generated = api.client.post(dossier + "/reports?expected_version=2", headers=candidate)
    assert generated.status_code == 201, generated.text
    report_id = generated.json()["id"]
    edited, decided = race(
        api,
        lambda c: c.patch(dossier + "?expected_version=2", headers=candidate, json={"target_track": "GLID"}),
        lambda c: c.post(f"{ADMIN}/{report_id}/decision", headers=admin,
                         json={"outcome": "approved", "justification": "Vérification terminée."}),
    )
    assert edited.status_code == 200, edited.text
    assert decided.status_code in (200, 409), decided.text
    historical = api.client.get(f"{ADMIN}/{report_id}", headers=admin).json()
    assert historical["stale_reason"] == "dossier_changed"
    if decided.status_code == 200:
        assert historical["review_status"] == "approved"
    else:
        assert decided.json()["error"]["code"] == "EQUIVALENCE_REPORT_STALE"
        assert historical["review_status"] == "pending_review"
