"""SA-71 subject matching and official study plans.

The first tests need no database: they run the matching on the committed plan files.
The last ones run only when DOCUMENTS_TEST_DATABASE_URL points to a local throwaway
PostgreSQL migrated to head; they work inside a transaction that is rolled back.
Never point it at Neon.
"""
import os
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row
from pydantic import ValidationError

from app.core.errors import AppError
from app.schemas.equivalence import EquivalenceInput, EquivalenceResult, MatchingThresholds
from app.services.equivalence_matching import METHOD, Similarity, compare, match_plan, tokens
from app.services.study_plans import (
    CURRICULA_DIR, StudyPlanFile, get_verified_plan, load_study_plan, load_study_plans, plan_files,
    read_plan_file,
)

DB_URL = os.environ.get("DOCUMENTS_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")
ENGINEERING = ["IIT-ING-GC", "IIT-ING-GI", "IIT-ING-GIND", "IIT-ING-GM", "IIT-ING-GP"]


def plan_dict(code: str) -> dict:
    """A committed plan file shaped like get_verified_plan() output (no database)."""
    plan = read_plan_file(CURRICULA_DIR / f"{code}.json")
    return {
        "id": 1, "title": plan.title, "source_file": plan.source.file, "source_url": plan.source.url,
        "source_sha256": plan.source.sha256, "source_verified_at": None,
        "source_academic_year": plan.source_academic_year,
        "confirmed_academic_year": plan.applicability.confirmed_academic_year,
        "credit_system": plan.credit_system,
        "subjects": [
            {"subject_key": s.key, "official_code": s.official_code, "year_level": s.year,
             "semester": s.semester, "track": s.track, "option_group": s.option_group, "module": s.module,
             "name": s.name, "credits": s.credits, "hours": s.hours, "source_page": s.page, "note": s.note}
            for s in plan.subjects
        ],
    }


def request(*subjects: dict, code: str = "IIT-ING-GI", year: int = 1, track: str | None = None) -> EquivalenceInput:
    """Fixture dossier (made-up candidate data, never official data)."""
    return EquivalenceInput(request_id=7, request_version=2, target_program_code=code, target_year=year,
                            target_track=track,
                            subjects=[{"subject_id": i, **s} for i, s in enumerate(subjects, start=1)])


def run(code: str, *subjects: dict, thresholds: MatchingThresholds | None = None, **scope) -> EquivalenceResult:
    return match_plan(plan_dict(code), request(*subjects, code=code, **scope), thresholds or MatchingThresholds())


def by_name(result: EquivalenceResult) -> dict:
    return {m.target_subject.name: m for m in result.matches}


# Committed official data ------------------------------------------------------------

def test_the_five_engineering_plans_are_committed_and_valid():
    files = {path.stem: read_plan_file(path) for path in plan_files()}
    assert sorted(files) == ENGINEERING
    for code, plan in files.items():
        assert plan.program_code == code
        assert plan.verification.status == "verified"
        assert plan.source.url.startswith("https://iit.tn/")
        assert all(s.page <= plan.source.pages for s in plan.subjects)
        # Checked against the PDF does not mean confirmed for the current academic year.
        assert plan.applicability.confirmed_academic_year is None
    assert files["IIT-ING-GC"].source_academic_year == "2025-2026"
    assert files["IIT-ING-GI"].source_academic_year is None
    assert files["IIT-ING-GM"].credit_system == "ects"


def compulsory_credits(code, track=None):
    plan = read_plan_file(CURRICULA_DIR / f"{code}.json")
    sums: dict[int, float] = {}
    for s in plan.subjects:
        if s.credits is not None and s.option_group is None and s.track in (None, track):
            sums[s.semester] = sums.get(s.semester, 0) + s.credits
    return sums


def test_semester_credits_match_the_printed_totals():
    assert compulsory_credits("IIT-ING-GI", "GLID") == {1: 30, 2: 30, 3: 30, 4: 30, 5: 24, 6: 30}
    assert compulsory_credits("IIT-ING-GIND") == {1: 30, 2: 30, 3: 30, 4: 30, 5: 25, 6: 30}
    assert compulsory_credits("IIT-ING-GC") == {}  # no credits printed: nothing invented


def test_gm_alternative_subjects_are_not_compulsory():
    gm = read_plan_file(CURRICULA_DIR / "IIT-ING-GM.json")
    alternatives = [s for s in gm.subjects if "programme)" in s.name]
    assert len(alternatives) == 2 and len({s.option_group for s in alternatives}) == 1
    assert alternatives[0].option_group is not None
    assert compulsory_credits("IIT-ING-GM")[4] == 31  # 33 printed = 31 compulsory + 2 alternatives of 1
    result = run("IIT-ING-GM", {"name": "Marketing", "credits": 1, "credit_system": "ects", "passed": True},
                 year=2)
    assert all("programme)" not in m.name for m in result.missing_subjects)
    assert "Marketing (nouveau programme)" not in by_name(result)


def test_unknown_values_stay_null():
    gc = read_plan_file(CURRICULA_DIR / "IIT-ING-GC.json")
    assert all(s.credits is None and s.hours is None for s in gc.subjects)
    assert all(s.official_code for s in gc.subjects)
    gm = read_plan_file(CURRICULA_DIR / "IIT-ING-GM.json")
    assert all(s.hours is None for s in gm.subjects)


def test_plan_file_rejects_duplicates_bad_years_and_half_confirmations():
    data = read_plan_file(CURRICULA_DIR / "IIT-ING-GI.json").model_dump()
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "subjects": data["subjects"] + data["subjects"][:1]})
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "source_academic_year": "2025/26"})
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "applicability": {"confirmed_academic_year": "2026-2027"}})
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "verification": {"status": "verified"}})


# Similarity ---------------------------------------------------------------------------

def test_tokens_ignore_accents_case_numbers_and_translate_common_english_terms():
    assert tokens("Probabilités et Statistiques II") == tokens("probability and statistics")
    assert tokens("Système d’Exploitation") == tokens("Operating systems")
    assert tokens("") == set()


def test_rare_words_count_more_than_generic_ones():
    similarity = Similarity(["Bases de données", "Transmission de données", "Analyse de données",
                             "Algorithmique II et Complexité des algorithmes"])
    assert similarity.names("Bases de données", "Bases de données") == 1.0
    assert similarity.names("Algorithmique II et Complexité des algorithmes", "Algorithmique avancée") > \
        similarity.names("Transmission de données", "Algorithmique et structures de données")


# Matching rules -----------------------------------------------------------------------

def test_matches_statuses_coverage_scope_and_unmatched_subjects():
    result = run("IIT-ING-GI",
                 {"name": "Probabilités et statistiques", "hours": {"total": 42}, "passed": True},
                 {"name": "Bases de données", "hours": {"lecture": 21, "practical": 14}, "passed": True},
                 {"name": "Analyse 1", "hours": {"total": 42}, "passed": True},
                 {"name": "Histoire de l'art", "hours": {"total": 21}, "passed": True})
    matches = by_name(result)
    assert result.status == "computed" and result.method == METHOD
    assert (result.request_id, result.request_version) == (7, 2)
    assert matches["Probabilité et Statistiques"].status == "equivalent"
    assert matches["Bases de données"].evidence.hours_ratio == 1.0  # 21 + 14 parts = 35 h
    assert matches["Analyse numérique"].status == "partial"
    assert result.unmatched_candidate_subject_ids == [4]
    assert {m.name for m in result.missing_subjects} >= {"Programmation Python", "Intelligence artificielle"}
    assert result.coverage.required_hours == 812  # GI year 1 compulsory hours
    assert 0 < result.overall_rate < 100
    scope = result.scope
    assert (scope.target_year, scope.track, scope.required_subjects) == (1, None, 28)
    assert scope.source_file == "Plan_EtudeGI_1_Corrige.pdf" and len(scope.source_sha256) == 64
    assert scope.confirmed_academic_year is None
    assert any("n'est pas confirmée" in w for w in result.warnings)


def test_thresholds_are_configurable_and_recorded():
    strict = MatchingThresholds(equivalent=0.95, partial=0.9)
    result = run("IIT-ING-GI", {"name": "Analyse 1", "hours": {"total": 42}, "passed": True},
                 {"name": "Bases de données", "hours": {"total": 35}}, thresholds=strict)
    assert result.thresholds == strict
    assert "Analyse numérique" not in by_name(result)  # below the partial threshold: not a match
    assert 1 in result.unmatched_candidate_subject_ids


def test_bare_names_are_never_enough():
    result = run("IIT-ING-GI", {"name": "Bases de données"})
    assert result.status == "insufficient_evidence" and result.overall_rate is None
    assert "heures, de crédits ou de contenu" in result.warnings[0]
    assert result.scope.study_plan_id == 1


def test_name_only_subject_next_to_measured_ones_gets_an_insufficient_match():
    result = run("IIT-ING-GI", {"name": "Bases de données"},
                 {"name": "Programmation Python", "hours": {"total": 30}, "passed": True})
    match = by_name(result)["Bases de données"]
    assert match.status == "insufficient_evidence" and match.score is None
    assert "simple nom" in match.reasons[0]


# Regression (Adam's review): available data is not always usable evidence.

def test_same_name_with_credits_in_another_system_is_not_equivalent():
    result = run("IIT-ING-GM", {"name": "Mathématiques pour l’ingénieur", "credits": 3,
                                "credit_system": "tn_lmd", "passed": True})
    match = by_name(result)["Mathématiques pour l’ingénieur"]
    assert match.status == "insufficient_evidence" and match.score is None
    assert "non comparables" in match.reasons[0]
    assert result.status == "insufficient_evidence" and result.overall_rate is None
    assert result.unmatched_candidate_subject_ids == []  # traced in matches, not lost


def test_same_name_with_hours_the_plan_does_not_give_is_not_equivalent():
    gind = read_plan_file(CURRICULA_DIR / "IIT-ING-GIND.json")
    name = next(s.name for s in gind.subjects if s.year == 1)
    match = by_name(run("IIT-ING-GIND", {"name": name, "hours": {"total": 42}, "credits": 4,
                                         "credit_system": "ects", "passed": True}))[name]
    assert match.status == "insufficient_evidence"
    assert match.evidence.hours_ratio is None and match.evidence.credits_ratio is None


def test_same_name_with_too_few_credits_or_hours_is_only_partial():
    gm = by_name(run("IIT-ING-GM", {"name": "Mathématiques pour l’ingénieur", "credits": 1,
                                    "credit_system": "ects", "passed": True}))
    assert gm["Mathématiques pour l’ingénieur"].status == "partial"
    assert gm["Mathématiques pour l’ingénieur"].evidence.credits_ratio == pytest.approx(0.333, abs=0.001)
    gi = by_name(run("IIT-ING-GI", {"name": "Bases de données", "hours": {"total": 10}, "passed": True}))
    assert gi["Bases de données"].status == "partial"
    assert any("inférieur au plan officiel" in r for r in gi["Bases de données"].reasons)


def test_same_name_with_matching_units_or_syllabus_can_be_equivalent():
    gm = by_name(run("IIT-ING-GM", {"name": "Mathématiques pour l’ingénieur", "credits": 3,
                                    "credit_system": "ects", "passed": True}))
    assert gm["Mathématiques pour l’ingénieur"].status == "equivalent"
    gc = read_plan_file(CURRICULA_DIR / "IIT-ING-GC.json")
    name = next(s.name for s in gc.subjects if s.year == 1 and "Mécanique générale" in s.name)
    with_syllabus = by_name(run("IIT-ING-GC", {"name": name, "passed": True,
                                               "description": "Statique, cinématique et dynamique : mécanique générale."}))
    without = by_name(run("IIT-ING-GC", {"name": name, "hours": {"total": 42}, "passed": True}))
    assert with_syllabus[name].status == "equivalent"
    assert without[name].status == "insufficient_evidence"  # GC prints no hours or credits


def test_syllabus_content_can_support_a_match():
    result = run("IIT-ING-GI", {"name": "Informatique 3", "hours": {"total": 30}, "passed": True,
                                "description": "Processus, threads, gestion mémoire. Système d'exploitation Linux."})
    assert by_name(result)["Système d’Exploitation"].evidence.content_similarity >= 0.8


def test_failed_subjects_are_not_counted():
    result = run("IIT-ING-GI", {"name": "Bases de données", "hours": {"total": 35}, "passed": False},
                 {"name": "Programmation Python", "hours": {"total": 33}, "passed": True})
    assert "Bases de données" not in by_name(result)
    assert 1 in result.unmatched_candidate_subject_ids
    assert any("non validée" in w for w in result.warnings)


def test_one_candidate_split_over_two_targets_counts_its_hours_once():
    result = run("IIT-ING-GI", {"name": "Programmation Web", "hours": {"total": 40}, "passed": True})
    web = [m for m in result.matches if m.target_subject.name.startswith("Programmation Web")]
    assert len(web) == 2
    assert sum(m.evidence.hours_ratio * m.target_subject.hours for m in web) == pytest.approx(40, abs=0.1)
    assert result.coverage.matched_hours <= 40


def test_credits_compared_only_in_the_same_system():
    same = run("IIT-ING-GM", {"name": "Mathématiques pour l'ingénieur", "credits": 3,
                              "credit_system": "ects", "passed": True})
    assert by_name(same)["Mathématiques pour l’ingénieur"].evidence.credits_ratio == 1.0
    assert same.coverage.required_credits is not None and same.coverage.matched_credits == 3
    other = run("IIT-ING-GM", {"name": "Mathématiques pour l'ingénieur", "credits": 3, "credit_system": "tn_lmd",
                               "hours": {"total": 40}, "passed": True},
                {"name": "Thermodynamique", "credits": 4, "credit_system": "ects", "passed": True})
    assert any("autre système" in w for w in other.warnings)


def test_plan_gaps_are_reported_as_warnings():
    result = run("IIT-ING-GC", {"name": "Histoire de l'art", "hours": {"total": 42}, "passed": True})
    assert any("pas de volumes horaires" in w for w in result.warnings)
    assert any("pas de crédits" in w for w in result.warnings)
    assert result.status == "computed" and result.overall_rate == 0 and result.confidence == "low"


# Scope (Adam's review): traceable, and never silently reduced.

def test_year_with_tracks_requires_a_valid_track():
    candidate = {"name": "Programmation Python", "hours": {"total": 30}, "passed": True}
    missing = run("IIT-ING-GI", candidate, year=3)
    assert missing.status == "insufficient_evidence" and missing.overall_rate is None
    assert "indiquer le parcours" in missing.warnings[0]
    assert (missing.scope.target_year, missing.scope.track) == (3, None)
    invalid = run("IIT-ING-GI", candidate, year=3, track="XYZ")
    assert invalid.status == "insufficient_evidence" and "ARSI, GLID" in invalid.warnings[0]
    no_tracks = run("IIT-ING-GI", candidate, year=1, track="GLID")
    assert no_tracks.status == "insufficient_evidence" and "aucun parcours" in no_tracks.warnings[0]
    no_year = run("IIT-ING-GI", candidate, year=6)
    assert no_year.status == "insufficient_evidence"


def test_valid_track_compares_common_and_track_subjects():
    glid = run("IIT-ING-GI", {"name": "Programmation Python", "hours": {"total": 30}, "passed": True},
               year=3, track="GLID")
    assert glid.status == "computed"
    assert glid.scope.track == "GLID" and glid.scope.excluded_optional_subjects > 0
    assert glid.scope.required_subjects == len(glid.matches) + len(glid.missing_subjects)
    assert any("optionnelle" in w for w in glid.warnings)


def test_request_defaults_keep_sa70_inputs_valid():
    plain = EquivalenceInput(request_id=1, request_version=1, target_program_code="IIT-ING-GI")
    assert (plain.target_year, plain.target_track) == (1, None)


# Database -------------------------------------------------------------------------------

@pytest.fixture
def conn():
    if "neon.tech" in (DB_URL or ""):
        pytest.fail("DOCUMENTS_TEST_DATABASE_URL must be a local throwaway database, not Neon")
    with psycopg.connect(DB_URL, row_factory=dict_row) as connection:
        institution = connection.execute(
            """INSERT INTO institution (code, name) VALUES ('IIT', 'IIT')
               ON CONFLICT (code) DO UPDATE SET code = EXCLUDED.code RETURNING id""").fetchone()["id"]
        for code in ENGINEERING:
            connection.execute(
                """INSERT INTO program (institution_id, code, name, level) VALUES (%s, %s, %s, 'ingenieur')
                   ON CONFLICT (code) DO NOTHING""", (institution, code, code))
        connection.execute("""DELETE FROM program_study_plan sp USING program p
                              WHERE p.id = sp.program_id AND p.code = ANY(%s)""", (ENGINEERING,))
        yield connection
        connection.rollback()


def subject_rows(conn, code):
    return conn.execute(
        """SELECT ps.subject_key, ps.id, ps.created_at, ps.updated_at
           FROM program_subject ps JOIN program_study_plan sp ON sp.id = ps.study_plan_id
           JOIN program p ON p.id = sp.program_id WHERE p.code = %s ORDER BY ps.position""", (code,)).fetchall()


@needs_db
def test_initial_import_loads_all_five_plans_and_compare_reads_them(conn):
    results = load_study_plans(conn, [read_plan_file(path) for path in plan_files()])
    assert [r["action"] for r in results] == ["created"] * 5
    stored = get_verified_plan(conn, "IIT-ING-GI")
    assert len(stored["subjects"]) == 121
    assert stored["subjects"][0]["hours"] == 28.0 and stored["subjects"][0]["source_page"] == 1
    assert stored["source_verified_at"] is not None and stored["confirmed_academic_year"] is None
    result = compare(conn, request({"name": "Bases de données", "hours": {"total": 35}, "passed": True}))
    assert result.status == "computed"
    assert by_name(result)["Bases de données"].status == "equivalent"
    assert result.scope.study_plan_id == stored["id"]
    assert result.scope.source_sha256 == stored["source_sha256"]
    assert result.scope.source_verified_at is not None


@needs_db
def test_reloading_unchanged_files_writes_nothing(conn):
    plans = [read_plan_file(path) for path in plan_files()]
    load_study_plans(conn, plans)
    before = subject_rows(conn, "IIT-ING-GI")
    plan_row = conn.execute("SELECT id, updated_at FROM program_study_plan").fetchall()
    conn.execute("SELECT pg_sleep(0.01)")
    again = load_study_plans(conn, plans)
    assert [r["action"] for r in again] == ["unchanged"] * 5
    assert subject_rows(conn, "IIT-ING-GI") == before
    assert conn.execute("SELECT id, updated_at FROM program_study_plan").fetchall() == plan_row


@needs_db
def test_changed_file_updates_only_changed_subjects_and_keeps_ids(conn):
    plan = read_plan_file(CURRICULA_DIR / "IIT-ING-GI.json")
    load_study_plan(conn, plan)
    conn.commit()  # new transaction: now() moves on
    try:
        before = {r["subject_key"]: r for r in subject_rows(conn, "IIT-ING-GI")}
        subjects = [s.model_copy(update={"note": "Corrigé"}) if i == 0 else s for i, s in enumerate(plan.subjects)]
        result = load_study_plan(conn, plan.model_copy(update={"subjects": subjects}))
        after = {r["subject_key"]: r for r in subject_rows(conn, "IIT-ING-GI")}
        assert result["action"] == "updated"
        assert {k: r["id"] for k, r in after.items()} == {k: r["id"] for k, r in before.items()}
        changed = [k for k in after if after[k]["updated_at"] != before[k]["updated_at"]]
        assert changed == [plan.subjects[0].key]
        assert all(after[k]["created_at"] == before[k]["created_at"] for k in after)
    finally:
        conn.rollback()
        conn.execute("""DELETE FROM program_study_plan sp USING program p
                        WHERE p.id = sp.program_id AND p.code = 'IIT-ING-GI'""")
        conn.commit()


@needs_db
def test_import_is_atomic(conn):
    plans = [read_plan_file(path) for path in plan_files()]
    broken = plans[-1].model_copy(update={"program_code": "IIT-ING-XX"})
    with pytest.raises(AppError):
        load_study_plans(conn, [*plans[:-1], broken])
    assert conn.execute("SELECT count(*) AS n FROM program_study_plan").fetchone()["n"] == 0
    with pytest.raises(AppError):
        load_study_plans(conn, [plans[0], plans[0]])


@needs_db
def test_program_without_verified_plan_returns_insufficient_evidence(conn):
    result = compare(conn, request({"name": "Topographie", "hours": {"total": 42}}, code="IIT-ING-GC"))
    assert result.status == "insufficient_evidence" and result.overall_rate is None
    assert "Aucun plan d'études officiel vérifié" in result.warnings[0]
    assert result.unmatched_candidate_subject_ids == [1]
    assert result.scope.study_plan_id is None and result.scope.target_year == 1


@needs_db
def test_new_verified_plan_supersedes_the_previous_one(conn):
    plan = read_plan_file(CURRICULA_DIR / "IIT-ING-GP.json")
    load_study_plan(conn, plan)
    newer = plan.model_copy(update={"source": plan.source.model_copy(update={"sha256": "0" * 64})})
    load_study_plan(conn, newer)
    statuses = conn.execute(
        """SELECT sp.status, count(*) AS n FROM program_study_plan sp JOIN program p ON p.id = sp.program_id
           WHERE p.code = 'IIT-ING-GP' GROUP BY sp.status ORDER BY sp.status""").fetchall()
    assert [(r["status"], r["n"]) for r in statuses] == [("superseded", 1), ("verified", 1)]


@needs_db
def test_draft_plans_are_ignored_and_unknown_programs_rejected(conn):
    plan = read_plan_file(CURRICULA_DIR / "IIT-ING-GM.json")
    draft = plan.model_copy(update={"verification": plan.verification.model_copy(update={"status": "draft"})})
    load_study_plan(conn, draft)
    assert get_verified_plan(conn, "IIT-ING-GM") is None
    with pytest.raises(AppError):
        load_study_plan(conn, draft.model_copy(update={"program_code": "IIT-ING-XX"}))


def test_curricula_dir_points_to_the_repository_folder():
    assert CURRICULA_DIR == Path(__file__).resolve().parents[2] / "database" / "curricula"
