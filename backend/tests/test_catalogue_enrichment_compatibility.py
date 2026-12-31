"""Real catalogue routes and candidate helpers over offline export-backed rows.

No application startup, settings, dotenv, connection pool or network is used.
"""
from copy import deepcopy
from decimal import Decimal
import importlib.util
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.api.v1.endpoints import admission as admission_routes, programs as program_routes
from app.core.exception_handlers import register_exception_handlers
from app.db.session import get_db
from app.services import equivalence_dossiers, pre_registration

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("catalogue_compat_importer", ROOT / "database/scripts/enrich_catalogue.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)


class Cursor:
    def __init__(self, rows):
        self.rows = deepcopy(rows)

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


class SnapshotConnection:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    @staticmethod
    def summary(p):
        fields = ("code", "name", "level", "program_type", "field", "duration_years", "teaching_language", "source_url")
        return {**{k: p[k] for k in fields}, "institution": p["institution_code"], "labels": p["labels"] or []}

    def execute(self, sql, params=()):
        query = " ".join(sql.lower().split())
        data = self.snapshot
        if query.startswith("select i.code, i.name, i.city"):
            return Cursor([{**{k: i[k] for k in ("code", "name", "city", "website")},
                            "program_count": sum(p["institution_id"] == i["id"] and p["is_active"] for p in data["programs"])}
                           for i in data["institutions"]])
        if query.startswith("select id from program") or query.startswith("select id, institution_id, is_active"):
            return Cursor([{k: p[k] for k in ("id", "institution_id", "is_active")}
                           for p in data["programs"] if p["code"] == params[0].upper()
                           and ("level = 'ingenieur'" not in query or p["level"] == "ingenieur")])
        if "from program p join institution" in query:
            rows = [p for p in data["programs"] if p["is_active"]]
            if isinstance(params, dict):
                for field, key in (("institution_code", "institution"), ("level", "level"), ("teaching_language", "language")):
                    if key in params:
                        rows = [p for p in rows if p[field].casefold() == params[key].casefold()]
                if "q" in params:
                    needle = params["q"].strip("%").casefold()
                    rows = [p for p in rows if any(needle in (p[k] or "").casefold()
                                                  for k in ("name", "code", "field", "description"))]
                if query.startswith("select count"):
                    return Cursor([{"n": len(rows)}])
                return Cursor([self.summary(p) for p in rows[params["offset"]:params["offset"] + params["limit"]]])
            rows = [p for p in rows if p["code"] == params[0].upper()]
            if "institution_name" in query:
                return Cursor([{**self.summary(p), "id": p["id"],
                                "institution_name": next(i["name"] for i in data["institutions"] if i["id"] == p["institution_id"]),
                                **{k: p[k] for k in ("credits", "start_month", "description")},
                                "career_outcomes": p["career_outcomes"] or [], "key_modules": p["key_modules"] or []}
                               for p in rows])
            return Cursor([{**{k: p[k] for k in ("id", "code", "name", "institution_id")},
                            "institution": p["institution_code"]} for p in rows])
        if "from specialization" in query:
            return Cursor([{k: s[k] for k in ("name", "description")} for s in data["specializations"] if s["program_id"] == params[0]])
        if "from pathway w" in query:
            forward = "where w.from_program_id" in query
            source, target = ("from_program_id", "to_program_id") if forward else ("to_program_id", "from_program_id")
            return Cursor([{**{k: next(p for p in data["programs"] if p["id"] == w[target])[k] for k in ("code", "name")},
                            "condition": w["condition"]} for w in data["pathways"] if w[source] == params[0]])
        if "from admission_requirement" in query:
            return Cursor([{**{k: r[k] for k in ("id", "entry_level", "min_average", "language_requirement", "notes", "source_url")},
                            "selection_steps": r["selection_steps"] or [], "required_documents": r["required_documents"] or []}
                           for r in data["admission_requirements"] if r["program_id"] == params[0]])
        if "from accepted_background" in query:
            return Cursor([{k: r[k] for k in ("kind", "value")} for r in data["accepted_backgrounds"] if r["requirement_id"] == params[0]])
        if "from admission_campaign" in query:
            rows = data["campaigns_review_only"]
            if isinstance(params, tuple):
                rows = [r for r in rows if r["institution_id"] == params[1]]
            elif params.get("institution"):
                rows = [r for r in rows if r["institution_code"] == params["institution"].upper()]
            return Cursor([{**{k: r[k] for k in ("academic_year", "opens_at", "closes_at", "status")},
                            "institution": r["institution_code"]} for r in rows])
        if "from fee_schedule" in query:
            return Cursor([])
        if "from tariff" in query:
            return Cursor([{**{k: r[k] for k in ("academic_year", "student_category", "currency", "period", "installments", "is_confirmed", "notes", "source_url")},
                            "amount": Decimal(str(r["amount"])),
                            "year_total_estimate": Decimal(str(r["amount"])) * r["installments"] if r["period"] == "month" and r["installments"] else None}
                           for r in data["tariffs"] if r["program_id"] == params["pid"] and ("year" not in params or r["academic_year"] == params["year"])])
        if "from fee_rule" in query:
            return Cursor([{k: r[k] for k in ("rule", "percent", "source_url")} for r in data["fee_rules"] if r["institution_id"] == params[0]])
        raise AssertionError("Unexpected database operation in read-only compatibility test")


@pytest.fixture
def snapshots():
    loaded = enrich.load_dataset()
    before, after = loaded["baseline"], deepcopy(loaded["baseline"])
    for change in loaded["data"]["changes"]:
        index = next(i for i, p in enumerate(after["programs"]) if p["id"] == change["expected_id"])
        after["programs"][index] = enrich.desired_program(after["programs"][index], change)
    return before, after


def client_for(snapshot):
    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(program_routes.router, prefix="/api/v1")
    app.include_router(admission_routes.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = lambda: SnapshotConnection(snapshot)
    return TestClient(app)


def test_existing_catalogue_admission_tariff_and_campaign_contracts(snapshots):
    before, after = snapshots
    with client_for(before) as old, client_for(after) as new:
        assert new.get("/api/v1/institutions").json() == old.get("/api/v1/institutions").json()
        assert new.get("/api/v1/programs?limit=100").json()["total"] == 31
        assert new.get("/api/v1/campaigns").json() == old.get("/api/v1/campaigns").json()
        for programme in before["programs"]:
            route = "/api/v1/programs/" + programme["code"]
            response = new.get(route)
            assert response.status_code == 200, response.text
            previous, current = old.get(route).json(), response.json()
            for field in set(previous) - enrich.FIELDS:
                assert current[field] == previous[field]
            for suffix in ("/admission", "/tariffs"):
                response = new.get(route + suffix)
                assert response.status_code == 200, response.text
                assert response.json() == old.get(route + suffix).json()
        assert new.get("/api/v1/programs/no-such-code").status_code == 404
        assert new.get("/api/v1/programs?level=invalid").status_code == 422
        assert new.get("/api/v1/programs/iit-prepa").json()["code"] == "IIT-PREPA"
        results = new.get("/api/v1/programs?q=logiciels").json()["items"]
        assert "IIT-LIC-GLSI" in {p["code"] for p in results}


@pytest.mark.parametrize(("code", "kind", "value", "expected"), [
    ("IIT-LIC-SEER", "bac_section", "Technique", True),
    ("IIT-LIC-SEER", "bac_section", "Economie et Gestion", False),
    ("ISB-LN-DROIT", "bac_section", "Math", None),
    ("IIT-PREPA", "bac_section", "Math", None),
])
def test_eligibility_results_remain_identical(snapshots, code, kind, value, expected):
    with client_for(snapshots[0]) as old, client_for(snapshots[1]) as new:
        route = f"/api/v1/programs/{code}/eligibility"
        params = {"kind": kind, "value": value}
        before, after = old.get(route, params=params), new.get(route, params=params)
        assert before.json() == after.json()
        assert after.json()["eligible"] is expected


def test_pre_registration_guidance_and_equivalence_program_ids_remain_identical(snapshots):
    old, new = map(SnapshotConnection, snapshots)
    for programme in snapshots[0]["programs"]:
        row = dict(program_id=programme["id"], bac_section="Math", last_diploma="Licence",
                   last_diploma_specialty="Informatique de gestion")
        assert pre_registration._eligibility_guidance(old, row) == pre_registration._eligibility_guidance(new, row)
        assert pre_registration._program(old, programme["code"]) == pre_registration._program(new, programme["code"])
        if programme["level"] == "ingenieur":
            assert equivalence_dossiers._program_id(old, programme["code"]) == programme["id"]
            assert equivalence_dossiers._program_id(new, programme["code"]) == programme["id"]
