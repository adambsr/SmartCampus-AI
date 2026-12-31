"""SA-65 catalogue consultation tools for the agent (read-only, no LLM inside).

Each tool wraps an existing catalogue service (SA-20/21) and returns a ``ToolResult`` with
the official source of each fact. Nothing is completed or guessed: a missing fee or rule
is reported as missing. The SA-62 loop registers ``TOOLS`` and calls ``run_tool``.

    from app.services.catalog_tools import TOOLS, run_tool
    result = run_tool(conn, "get_tariffs", {"program_code": "IIT-ING-GI"})

Admission campaign dates are not exposed: the catalogue only holds demonstration
campaigns, and official dates have not been published.
"""
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from datetime import date
from typing import Any

from psycopg import Connection
from pydantic import BaseModel, ValidationError

from app.core.errors import AppError
from app.schemas.agent_tools import (
    EligibilityArgs, ProgramCodeArgs, RecommendArgs, SearchProgramsArgs, TariffArgs, ToolResult, ToolSource,
)
from app.services import admission, programs
from app.services.orientation import recommend

NO_CAMPAIGN = ("Les dates de candidature ne sont pas publiées dans les données officielles : "
               "à confirmer auprès du service des admissions.")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[Connection, Any], ToolResult]

    def json_schema(self) -> dict[str, Any]:
        """Function definition in the format expected by Ollama / LangChain tool binding."""
        return {"type": "function", "function": {
            "name": self.name, "description": self.description, "parameters": self.args_model.model_json_schema()}}


def _plain(value: Any) -> Any:
    """Decimals as strings (money and averages keep their exact value), recursively."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _source(label: str, code: str | None, url: str | None) -> ToolSource:
    return ToolSource(label=label, program_code=code, url=url)


def search_programs(conn: Connection, args: SearchProgramsArgs) -> ToolResult:
    found = programs.list_programs(conn, institution=args.institution, level=args.level, field=args.field,
                                   q=args.query, limit=args.limit)
    items = found["items"]
    if not items:
        return ToolResult(tool="search_programs", status="insufficient_evidence", data={"total": 0, "items": []},
                          message="Aucune formation du catalogue ne correspond à cette recherche.")
    return ToolResult(
        tool="search_programs", status="ok", data=_plain(found),
        message=f"{found['total']} formation(s) trouvée(s) dans le catalogue officiel.",
        sources=[_source(f"Fiche {p['code']}", p["code"], p["source_url"]) for p in items])


def get_program(conn: Connection, args: ProgramCodeArgs) -> ToolResult:
    program = programs.get_program(conn, args.program_code)
    return ToolResult(tool="get_program", status="ok", data=_plain(program),
                      message=f"Fiche officielle de {program['name']} ({program['code']}).",
                      sources=[_source(f"Fiche {program['code']}", program["code"], program["source_url"])])


def get_admission_requirements(conn: Connection, args: ProgramCodeArgs) -> ToolResult:
    try:
        rules = admission.get_admission(conn, args.program_code)
    except AppError as error:
        if error.code != "ADMISSION_NOT_FOUND":
            raise
        return ToolResult(tool="get_admission_requirements", status="insufficient_evidence",
                          error_code=error.code,
                          message="Aucune condition d'admission n'est publiée pour cette formation : "
                                  "à confirmer auprès du service des admissions.")
    rules.pop("campaign", None)
    has_lists = any(rules["accepted_backgrounds"].values())
    message = "Conditions d'admission publiées." if has_lists else (
        "Conditions publiées sans liste des parcours acceptés : à confirmer auprès du service des admissions.")
    return ToolResult(tool="get_admission_requirements", status="ok", message=f"{message} {NO_CAMPAIGN}",
                      data=_plain({**rules, "campaign_dates": None}),
                      sources=[_source(f"Admission {rules['program_code']}", rules["program_code"],
                                       rules["source_url"])])


def check_eligibility(conn: Connection, args: EligibilityArgs) -> ToolResult:
    try:
        result = admission.check_eligibility(conn, args.program_code, args.background_kind, args.value)
    except AppError as error:
        if error.code != "ADMISSION_NOT_FOUND":
            raise
        return ToolResult(tool="check_eligibility", status="insufficient_evidence", error_code=error.code,
                          message="Aucune condition d'admission n'est publiée pour cette formation.")
    rules = admission.get_admission(conn, args.program_code)
    if result["eligible"] is None:
        status, message = "insufficient_evidence", (
            "La liste des parcours acceptés n'est pas publiée : à confirmer auprès du service des admissions.")
    elif result["eligible"]:
        status, message = "ok", "Ce parcours figure dans la liste officielle des parcours acceptés."
    else:
        status, message = "ok", ("Ce parcours ne figure pas dans la liste officielle des parcours acceptés "
                                 "pour cette formation.")
    return ToolResult(tool="check_eligibility", status=status, message=message, data=_plain(result),
                      sources=[_source(f"Admission {result['program_code']}", result["program_code"],
                                       rules["source_url"])])


def get_tariffs(conn: Connection, args: TariffArgs) -> ToolResult:
    fees = admission.get_tariffs(conn, args.program_code, args.academic_year, for_agent=True)
    code = fees["program_code"]
    if not fees["published"]:
        return ToolResult(tool="get_tariffs", status="insufficient_evidence", data=_plain(fees),
                          message="Aucun tarif n'est publié pour cette formation : "
                                  "à demander au service des admissions.",
                          sources=[_source(f"Règles de frais {code}", code, r["source_url"])
                                   for r in fees["fee_rules"] if r["source_url"]])
    confirmed = all(t["is_confirmed"] for t in fees["tariffs"])
    message = ("Tarifs officiels." if confirmed else
               "Tarifs affichés sur le site officiel, pas encore confirmés par le service des admissions.")
    urls = {t["source_url"] for t in fees["tariffs"] if t["source_url"]} | {
        r["source_url"] for r in fees["fee_rules"] if r["source_url"]} | {
        s['source_url'] for s in fees.get('payment_schedules', []) if s['source_url']}
    return ToolResult(tool="get_tariffs", status="ok", message=message, data=_plain(fees),
                      sources=[_source(f"Tarifs {code}", code, url) for url in sorted(urls)]
                      or [_source(f"Tarifs {code}", code, None)])


def recommend_programs(conn: Connection, args: RecommendArgs) -> ToolResult:
    return recommend(conn, args)


TOOLS: dict[str, Tool] = {tool.name: tool for tool in (
    Tool("search_programs", "Rechercher des formations IIT/ISB par établissement, niveau, domaine ou mots-clés.",
         SearchProgramsArgs, search_programs),
    Tool("get_program", "Fiche officielle d'une formation : description, modules, débouchés, passerelles.",
         ProgramCodeArgs, get_program),
    Tool("get_admission_requirements",
         "Conditions d'admission officielles d'une formation : niveau d'entrée, étapes, parcours acceptés.",
         ProgramCodeArgs, get_admission_requirements),
    Tool("check_eligibility",
         "Vérifier si une section du bac, une filière de prépa, une spécialité de licence ou un diplôme "
         "figure parmi les parcours acceptés par une formation.",
         EligibilityArgs, check_eligibility),
    Tool("get_tariffs", "Tarifs publiés d'une formation et règles de paiement de l'établissement.",
         TariffArgs, get_tariffs),
    Tool("recommend_programs",
         "Recommander des formations adaptées au profil du candidat (niveau, parcours, intérêts, objectifs). "
         "Renvoie les questions à poser si le profil est incomplet.",
         RecommendArgs, recommend_programs),
)}
PUBLIC_TOOL_NAMES = frozenset(TOOLS)


def run_tool(conn: Connection, name: str, arguments: dict[str, Any] | None) -> ToolResult:
    """Compatibility entry point exclusively for the six public catalogue reads."""
    tool = TOOLS.get(name) if name in PUBLIC_TOOL_NAMES else None
    if not isinstance(tool, Tool):
        return ToolResult(tool=name, status="error", error_code="UNKNOWN_TOOL",
                          message="Outil inconnu ou non autorisé.")
    try:
        args = tool.args_model.model_validate(arguments or {})
    except ValidationError as error:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in error.errors()})
        return ToolResult(tool=name, status="error", error_code="INVALID_ARGUMENTS",
                          message="Arguments invalides : " + ", ".join(fields) + ".")
    return run_validated_tool(conn, name, args)


def run_validated_tool(conn: Connection, name: str, args: BaseModel) -> ToolResult:
    tool = TOOLS.get(name) if name in PUBLIC_TOOL_NAMES else None
    if not isinstance(tool, Tool) or not isinstance(args, tool.args_model):
        return ToolResult(tool=name, status="error", error_code="UNKNOWN_TOOL", message="Outil indisponible.")
    try:
        return tool.handler(conn, args)
    except AppError as error:
        if error.code == "PROGRAM_NOT_FOUND":
            return ToolResult(tool=name, status="error", error_code=error.code,
                              message="Aucune formation active avec ce code dans le catalogue. "
                                      "Utiliser search_programs pour trouver le bon code.")
        raise
