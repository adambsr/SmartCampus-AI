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
    CURRICULA_DIR, StudyPlanFile, get_verified_plan, load_study_plan, plan_files, read_plan_file,
)

DB_URL = os.environ.get("DOCUMENTS_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")
ENGINEERING = ["IIT-ING-GC", "IIT-ING-GI", "IIT-ING-GIND", "IIT-ING-GM", "IIT-ING-GP"]


def plan_dict(code: str) -> dict:
    """A committed plan file shaped like get_verified_plan() output (no database)."""
    plan = read_plan_file(CURRICULA_DIR / f"{code}.json")
    return {
        "academic_year": plan.academic_year, "credit_system": plan.credit_system,
        "subjects": [
            {"subject_key": s.key, "official_code": s.official_code, "year_level": s.year,
             "semester": s.semester, "track": s.track, "option_group": s.option_group, "module": s.module,
             "name": s.name, "credits": s.credits, "hours": s.hours, "source_page": s.page, "note": s.note}
            for s in plan.subjects
        ],
    }


def request(*subjects: dict, code: str = "IIT-ING-GI") -> EquivalenceInput:
    """Fixture dossier (made-up candidate data, never official data)."""
    return EquivalenceInput(request_id=7, request_version=2, target_program_code=code,
                            subjects=[{"subject_id": i, **s} for i, s in enumerate(subjects, start=1)])


def by_name(result: EquivalenceResult) -> dict:
    return {m.target_subject.name: m for m in result.matches}


# Committed official data ------------------------------------------------------------

def test_the_five_engineering_plans_are_committed_and_valid():
    files = {path.stem: read_plan_file(path) for path in plan_files()}
    assert sorted(files) == ENGINEERING
    for code, plan in files.items():
        assert plan.program_code == code
        assert plan.status == "verified"
        assert plan.source.url.startswith("https://iit.tn/")
        assert all(s.page <= plan.source.pages for s in plan.subjects)
    assert files["IIT-ING-GC"].academic_year == "2025-2026"
    assert files["IIT-ING-GM"].credit_system == "ects"


def test_semester_credits_match_the_printed_totals():
    """Sums of compulsory credits per semester, as printed in the official PDFs."""
    def totals(code, track=None):
        plan = read_plan_file(CURRICULA_DIR / f"{code}.json")
        sums: dict[int, float] = {}
        for s in plan.subjects:
            if s.credits is not None and s.option_group is None and s.track in (None, track):
                sums[s.semester] = sums.get(s.semester, 0) + s.credits
        return sums

    assert totals("IIT-ING-GI", "GLID") == {1: 30, 2: 30, 3: 30, 4: 30, 5: 24, 6: 30}
    assert totals("IIT-ING-GIND") == {1: 30, 2: 30, 3: 30, 4: 30, 5: 25, 6: 30}
    assert totals("IIT-ING-GC") == {}  # no credits printed: nothing invented


def test_unknown_values_stay_null():
    gc = read_plan_file(CURRICULA_DIR / "IIT-ING-GC.json")
    assert all(s.credits is None and s.hours is None for s in gc.subjects)
    assert all(s.official_code for s in gc.subjects)
    gm = read_plan_file(CURRICULA_DIR / "IIT-ING-GM.json")
    assert all(s.hours is None for s in gm.subjects)


def test_plan_file_rejects_duplicate_keys_and_bad_years():
    data = read_plan_file(CURRICULA_DIR / "IIT-ING-GI.json").model_dump()
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "subjects": data["subjects"] + data["subjects"][:1]})
    with pytest.raises(ValidationError):
        StudyPlanFile.model_validate({**data, "academic_year": "2025/26"})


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

def test_matches_statuses_coverage_and_unmatched_subjects():
    result = match_plan(plan_dict("IIT-ING-GI"), request(
        {"name": "Probabilités et statistiques", "hours": {"total": 42}, "passed": True},
        {"name": "Bases de données", "hours": {"lecture": 21, "practical": 14}, "passed": True},
        {"name": "Analyse 1", "hours": {"total": 42}, "passed": True},
        {"name": "Histoire de l'art", "hours": {"total": 21}, "passed": True},
    ), MatchingThresholds())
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


def test_thresholds_are_configurable_and_recorded():
    candidate = {"name": "Analyse 1", "hours": {"total": 42}, "passed": True}
    strict = MatchingThresholds(equivalent=0.95, partial=0.9)
    result = match_plan(plan_dict("IIT-ING-GI"), request(candidate, {"name": "Bases de données",
                                                                     "hours": {"total": 35}}), strict)
    assert result.thresholds == strict
    assert "Analyse numérique" not in by_name(result)  # below the partial threshold: not a match
    assert 1 in result.unmatched_candidate_subject_ids


def test_bare_names_are_never_enough():
    result = match_plan(plan_dict("IIT-ING-GI"), request({"name": "Bases de données"}), MatchingThresholds())
    assert result.status == "insufficient_evidence" and result.overall_rate is None
    assert "heures, de crédits ou de contenu" in result.warnings[0]


def test_name_only_subject_next_to_measured_ones_gets_an_insufficient_match():
    result = match_plan(plan_dict("IIT-ING-GI"), request(
        {"name": "Bases de données"},
        {"name": "Programmation Python", "hours": {"total": 30}, "passed": True},
    ), MatchingThresholds())
    match = by_name(result)["Bases de données"]
    assert match.status == "insufficient_evidence" and match.score is None
    assert "simple nom" in match.reasons[0]


def test_syllabus_content_can_support_a_match():
    result = match_plan(plan_dict("IIT-ING-GI"), request(
        {"name": "Informatique 3", "hours": {"total": 30}, "passed": True,
         "description": "Processus, threads, gestion mémoire. Système d'exploitation Linux."},
    ), MatchingThresholds())
    assert by_name(result)["Système d’Exploitation"].evidence.content_similarity >= 0.8


def test_failed_subjects_are_not_counted():
    result = match_plan(plan_dict("IIT-ING-GI"), request(
        {"name": "Bases de données", "hours": {"total": 35}, "passed": False},
        {"name": "Programmation Python", "hours": {"total": 33}, "passed": True},
    ), MatchingThresholds())
    assert "Bases de données" not in by_name(result)
    assert 1 in result.unmatched_candidate_subject_ids
    assert any("non validée" in w for w in result.warnings)


def test_one_candidate_split_over_two_targets_counts_its_hours_once():
    result = match_plan(plan_dict("IIT-ING-GI"), request(
        {"name": "Programmation Web", "hours": {"total": 40}, "passed": True},
    ), MatchingThresholds())
    web = [m for m in result.matches if m.target_subject.name.startswith("Programmation Web")]
    assert len(web) == 2
    assert result.coverage.matched_hours <= 40
    assert all("répartie" not in r for m in web for r in m.reasons)  # one candidate, two targets


def test_credits_compared_only_in_the_same_system():
    gm = plan_dict("IIT-ING-GM")
    same = match_plan(gm, request({"name": "Mathématiques pour l'ingénieur", "credits": 3,
                                   "credit_system": "ects", "passed": True}, code="IIT-ING-GM"),
                      MatchingThresholds())
    other = match_plan(gm, request({"name": "Mathématiques pour l'ingénieur", "credits": 3,
                                    "credit_system": "tn_lmd", "passed": True}, code="IIT-ING-GM"),
                       MatchingThresholds())
    assert by_name(same)["Mathématiques pour l’ingénieur"].evidence.credits_ratio == 1.0
    assert by_name(other)["Mathématiques pour l’ingénieur"].evidence.credits_ratio is None
    assert any("autre système" in w for w in other.warnings)
    assert same.coverage.required_credits is not None and other.coverage.matched_credits == 0


def test_plan_gaps_are_reported_as_warnings():
    result = match_plan(plan_dict("IIT-ING-GC"), request(
        {"name": "Topographie", "hours": {"total": 42}, "passed": True}, code="IIT-ING-GC"),
        MatchingThresholds())
    assert any("pas de volumes horaires" in w for w in result.warnings)
    assert any("pas de crédits" in w for w in result.warnings)
    assert result.status == "computed" and result.overall_rate == 0 and result.confidence == "low"


def test_tracks_and_options_are_not_required_unless_chosen():
    gi = plan_dict("IIT-ING-GI")
    candidate = {"name": "Programmation Python", "hours": {"total": 30}, "passed": True}
    common = match_plan(gi, request(candidate), MatchingThresholds(), target_year=3)
    glid = match_plan(gi, request(candidate), MatchingThresholds(), target_year=3, track="GLID")
    assert any("parcours" in w for w in common.warnings)
    assert len(glid.missing_subjects) + len(glid.matches) > len(common.missing_subjects) + len(common.matches)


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


@needs_db
def test_load_is_idempotent_and_compare_reads_the_verified_plan(conn):
    plan = read_plan_file(CURRICULA_DIR / "IIT-ING-GI.json")
    first = load_study_plan(conn, plan)
    again = load_study_plan(conn, plan)
    assert first["study_plan_id"] == again["study_plan_id"] and again["subjects"] == 121
    stored = get_verified_plan(conn, "IIT-ING-GI")
    assert len(stored["subjects"]) == 121
    assert stored["subjects"][0]["hours"] == 28.0 and stored["subjects"][0]["source_page"] == 1
    result = compare(conn, request({"name": "Bases de données", "hours": {"total": 35}, "passed": True}))
    assert result.status == "computed"
    assert by_name(result)["Bases de données"].status == "equivalent"


@needs_db
def test_program_without_verified_plan_returns_insufficient_evidence(conn):
    result = compare(conn, request({"name": "Topographie", "hours": {"total": 42}}, code="IIT-ING-GC"))
    assert result.status == "insufficient_evidence" and result.overall_rate is None
    assert "Aucun plan d'études officiel vérifié" in result.warnings[0]
    assert result.unmatched_candidate_subject_ids == [1]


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
    plan = read_plan_file(CURRICULA_DIR / "IIT-ING-GM.json").model_copy(update={"status": "draft"})
    load_study_plan(conn, plan)
    assert get_verified_plan(conn, "IIT-ING-GM") is None
    with pytest.raises(AppError):
        load_study_plan(conn, plan.model_copy(update={"program_code": "IIT-ING-XX"}))


def test_curricula_dir_points_to_the_repository_folder():
    assert CURRICULA_DIR == Path(__file__).resolve().parents[2] / "database" / "curricula"
