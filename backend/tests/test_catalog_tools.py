"""SA-65/66 catalogue and orientation tools.

The first tests need no database. The others run only when DOCUMENTS_TEST_DATABASE_URL
points to a local throwaway PostgreSQL migrated to head. They insert a small, clearly
fictitious catalogue (codes TEST-…) inside a transaction that is rolled back, after hiding
any other programme in that transaction. Never point it at Neon.
"""
import os

import psycopg
import pytest
from psycopg.rows import dict_row

from app.schemas.agent_tools import CandidateProfile
from app.services.catalog_tools import NO_CAMPAIGN, TOOLS, run_tool
from app.services.orientation import QUESTIONS, missing_information

DB_URL = os.environ.get("DOCUMENTS_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")


# No database ---------------------------------------------------------------------------

def test_every_tool_exposes_a_function_schema():
    assert set(TOOLS) == {"search_programs", "get_program", "get_admission_requirements", "check_eligibility",
                          "get_tariffs", "recommend_programs"}
    for tool in TOOLS.values():
        schema = tool.json_schema()
        assert schema["function"]["name"] == tool.name
        assert schema["function"]["parameters"]["type"] == "object"
        assert schema["function"]["description"]


def test_unknown_tools_and_invalid_arguments_are_safe_errors():
    assert run_tool(None, "drop_tables", {}).error_code == "UNKNOWN_TOOL"
    invalid = run_tool(None, "get_tariffs", {"program_code": "IIT-ING-GI; DROP", "extra": 1})
    assert invalid.status == "error" and invalid.error_code == "INVALID_ARGUMENTS"
    assert "program_code" in invalid.message and "extra" in invalid.message


@pytest.mark.parametrize("profile, missing", [
    ({}, ["current_level", "interests"]),
    ({"current_level": "bac", "field_of_interest": "informatique"}, ["bac_section"]),
    ({"current_level": "prepa", "goals": "ingénieur"}, ["prepa_track"]),
    ({"current_level": "licence", "licence_specialty": "Informatique de gestion"}, ["interests"]),
    ({"current_level": "autre", "goals": "reprendre mes études"}, ["autre"]),
    ({"current_level": "master", "goals": "MBA"}, []),
])
def test_incomplete_profiles_produce_questions(profile, missing):
    assert missing_information(CandidateProfile(**profile)) == missing


def test_recommendation_with_incomplete_profile_asks_before_any_query():
    result = run_tool(None, "recommend_programs", {"profile": {"current_level": "bac"}})
    assert result.status == "clarification_needed"
    assert result.questions == [QUESTIONS["bac_section"], QUESTIONS["interests"]]


# Database -------------------------------------------------------------------------------

@pytest.fixture
def conn():
    if "neon.tech" in (DB_URL or ""):
        pytest.fail("DOCUMENTS_TEST_DATABASE_URL must be a local throwaway database, not Neon")
    with psycopg.connect(DB_URL, row_factory=dict_row) as connection:
        connection.execute("UPDATE program SET is_active = false")
        institution = {}
        for code in ("IIT", "ISB"):
            institution[code] = connection.execute(
                """INSERT INTO institution (code, name) VALUES (%s, %s)
                   ON CONFLICT (code) DO UPDATE SET code = EXCLUDED.code RETURNING id""", (code, code)).fetchone()["id"]

        def program(code, inst, level, name, field, modules=(), careers=(), entry=None, steps=None,
                    min_average=None, backgrounds=None, url=None):
            pid = connection.execute(
                """INSERT INTO program (institution_id, code, name, level, field, key_modules, career_outcomes,
                                        source_url, description)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Formation fictive de test.') RETURNING id""",
                (institution[inst], code, name, level, field, list(modules), list(careers),
                 url or f"https://example.test/{code}")).fetchone()["id"]
            if entry:
                rid = connection.execute(
                    """INSERT INTO admission_requirement (program_id, entry_level, selection_steps, min_average,
                                                          source_url)
                       VALUES (%s, %s, %s, %s, %s) RETURNING id""",
                    (pid, entry, steps, min_average, f"https://example.test/{code}/admission")).fetchone()["id"]
                for kind, values in (backgrounds or {}).items():
                    for value in values:
                        connection.execute(
                            "INSERT INTO accepted_background (requirement_id, kind, value) VALUES (%s, %s, %s)",
                            (rid, kind, value))
            return pid

        lic = program("TEST-LIC-INFO", "IIT", "licence", "Licence test en informatique", "Informatique",
                      ["Programmation web", "Bases de données"], ["Développeur web"], entry="bac",
                      backgrounds={"bac_section": ["Math", "Informatique"]})
        program("TEST-LIC-FIN", "ISB", "licence", "Licence test en finance", "Finance",
                ["Comptabilité", "Finance d'entreprise"], ["Analyste financier"], entry="bac")
        ing = program("TEST-ING-INFO", "IIT", "ingenieur", "Ingénieur test en informatique", "Informatique",
                      ["Intelligence artificielle", "Génie logiciel"], ["Ingénieur logiciel"], entry="bac+2",
                      steps=["dossier", "entretien", "test"],
                      backgrounds={"prepa_track": ["MP", "PC"], "licence_specialty": ["Informatique de gestion"]})
        prepa = program("TEST-PREPA", "IIT", "prepa", "Prépa test", "Sciences", ["Mathématiques", "Physique"],
                        entry="bac", backgrounds={"bac_section": ["Math", "Sciences"]})
        program("TEST-MAST", "IIT", "mastere", "Mastère test en informatique", "Informatique",
                ["Big data"], ["Data scientist"], entry="licence", backgrounds={"diploma": ["Licence"]})
        program("TEST-ARCH", "IIT", "architecture", "Architecture test", "Architecture", ["Projet urbain"],
                ["Architecte"], entry="bac", min_average=14)
        program("TEST-NO-RULES", "IIT", "licence", "Licence test sans règles", "Informatique")
        connection.execute("INSERT INTO pathway (from_program_id, to_program_id, condition) VALUES (%s, %s, 'Concours')",
                           (prepa, ing))
        connection.execute(
            """INSERT INTO tariff (program_id, academic_year, student_category, amount, currency, period,
                                   installments, is_confirmed, source_url)
               VALUES (%s, '2026-2027', 'national', 667, 'TND', 'month', 9, false, 'https://example.test/frais')""",
            (lic,))
        yield connection
        connection.rollback()


def codes(result):
    return [r["program_code"] for r in result.data["recommendations"]]


@needs_db
def test_search_and_program_sheet_cite_their_sources(conn):
    found = run_tool(conn, "search_programs", {"field": "Informatique", "level": "licence"})
    assert found.status == "ok"
    assert {p["code"] for p in found.data["items"]} == {"TEST-LIC-INFO", "TEST-NO-RULES"}
    assert all(s.url for s in found.sources)
    none = run_tool(conn, "search_programs", {"query": "astrophysique"})
    assert none.status == "insufficient_evidence"
    sheet = run_tool(conn, "get_program", {"program_code": "test-prepa"})
    assert sheet.status == "ok" and sheet.data["leads_to"][0]["code"] == "TEST-ING-INFO"
    unknown = run_tool(conn, "get_program", {"program_code": "TEST-NOPE"})
    assert unknown.status == "error" and unknown.error_code == "PROGRAM_NOT_FOUND"


@needs_db
def test_admission_requirements_never_show_campaign_dates(conn):
    rules = run_tool(conn, "get_admission_requirements", {"program_code": "TEST-ING-INFO"})
    assert rules.status == "ok" and NO_CAMPAIGN in rules.message
    assert rules.data["campaign_dates"] is None and "campaign" not in rules.data
    assert rules.data["selection_steps"] == ["dossier", "entretien", "test"]
    assert rules.sources[0].url.endswith("/admission")
    missing = run_tool(conn, "get_admission_requirements", {"program_code": "TEST-NO-RULES"})
    assert missing.status == "insufficient_evidence"


@needs_db
def test_eligibility_reports_listed_not_listed_and_unpublished(conn):
    listed = run_tool(conn, "check_eligibility",
                      {"program_code": "TEST-ING-INFO", "background_kind": "prepa_track", "value": "mp"})
    assert listed.status == "ok" and listed.data["eligible"] is True
    refused = run_tool(conn, "check_eligibility",
                       {"program_code": "TEST-ING-INFO", "background_kind": "prepa_track", "value": "BG"})
    assert refused.data["eligible"] is False and "ne figure pas" in refused.message
    unknown = run_tool(conn, "check_eligibility",
                       {"program_code": "TEST-LIC-FIN", "background_kind": "bac_section", "value": "Math"})
    assert unknown.status == "insufficient_evidence" and unknown.data["eligible"] is None


@needs_db
def test_tariffs_say_when_unconfirmed_or_missing(conn):
    fees = run_tool(conn, "get_tariffs", {"program_code": "TEST-LIC-INFO"})
    assert fees.status == "ok" and "pas encore confirmés" in fees.message
    assert fees.data["tariffs"][0]["amount"] == "667.00"
    assert fees.data["tariffs"][0]["year_total_estimate"] == "6003.00"
    assert [s.url for s in fees.sources] == ["https://example.test/frais"]
    none = run_tool(conn, "get_tariffs", {"program_code": "TEST-ING-INFO"})
    assert none.status == "insufficient_evidence" and "Aucun tarif" in none.message


def recommend(conn, **profile):
    return run_tool(conn, "recommend_programs", {"profile": profile})


@needs_db
def test_bachelor_in_math_interested_in_computing(conn):
    result = recommend(conn, current_level="bac", bac_section="Math", field_of_interest="informatique et web")
    assert result.status == "ok"
    assert codes(result)[0] == "TEST-LIC-INFO"
    first = result.data["recommendations"][0]
    assert first["admission"] == "listed" and "Programmation web" in first["reasons"][0]
    assert "pas encore confirmés" in first["tariffs"]
    assert "TEST-ING-INFO" not in codes(result)  # bac+2 entry: not accessible with a bac
    assert "TEST-LIC-FIN" not in codes(result)  # unrelated to the interests
    assert "pas une décision d'admission" in result.message
    assert any(s.program_code == "TEST-LIC-INFO" for s in result.sources)


@needs_db
def test_unpublished_lists_are_to_confirm_and_published_lists_are_respected(conn):
    lettres = recommend(conn, current_level="bac", bac_section="Lettres", goals="informatique")
    assert "TEST-LIC-INFO" not in codes(lettres)  # Lettres is not in its published list
    no_rules = [r for r in lettres.data["recommendations"] if r["program_code"] == "TEST-NO-RULES"]
    assert no_rules == [] or no_rules[0]["admission"] == "to_confirm"
    finance = recommend(conn, current_level="bac", bac_section="Lettres", field_of_interest="finance")
    assert codes(finance) == ["TEST-LIC-FIN"]
    assert finance.data["recommendations"][0]["admission"] == "to_confirm"
    assert "à confirmer" in finance.data["recommendations"][0]["reasons"][-1]


@needs_db
def test_minimum_average_and_terminale(conn):
    low = recommend(conn, current_level="bac", bac_section="Math", bac_average=12, field_of_interest="architecture")
    assert "TEST-ARCH" not in codes(low)
    high = recommend(conn, current_level="terminale", bac_section="Math", bac_average=15,
                     field_of_interest="architecture")
    arch = high.data["recommendations"][0]
    assert arch["program_code"] == "TEST-ARCH" and "Sous réserve d'obtenir le bac." in arch["reasons"]


@needs_db
def test_prepa_and_licence_graduates_reach_engineering_and_master(conn):
    prepa = recommend(conn, current_level="prepa", prepa_track="MP", goals="ingénieur en intelligence artificielle")
    assert codes(prepa) == ["TEST-ING-INFO"]
    assert prepa.data["recommendations"][0]["selection_steps"] == ["dossier", "entretien", "test"]
    licence = recommend(conn, current_level="licence", licence_specialty="Informatique de gestion",
                        field_of_interest="informatique")
    assert set(codes(licence)) == {"TEST-ING-INFO", "TEST-MAST"}
    refused = recommend(conn, current_level="prepa", prepa_track="BG", goals="ingénieur")
    assert refused.status == "insufficient_evidence" and refused.data["recommendations"] == []


@needs_db
def test_institution_filter_and_leads_to(conn):
    iit = recommend(conn, current_level="bac", bac_section="Sciences", goals="mathématiques et physique",
                    institution="IIT")
    prepa = next(r for r in iit.data["recommendations"] if r["program_code"] == "TEST-PREPA")
    assert prepa["leads_to"] == ["TEST-ING-INFO"]
    assert all(r["institution"] == "IIT" for r in iit.data["recommendations"])
