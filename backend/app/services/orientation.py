"""SA-66 personalised orientation: compare a candidate profile with official admission rules.

Deterministic backend rules (SA-61 hybrid architecture): the LLM collects the profile and
explains the result, this service decides which programmes fit. It never invents a rule,
a fee or a date: a programme without a published list of accepted backgrounds is shown
as « à confirmer », and an incomplete profile returns the questions to ask.
"""
from dataclasses import dataclass, field
from typing import Any

from psycopg import Connection

from app.schemas.agent_tools import CandidateProfile, RecommendArgs, ToolResult, ToolSource
from app.services.admission import normalize_background
from app.services.catalogue_visibility import visible
from app.services.payments import public_condition
from app.services.equivalence_matching import Similarity, tokens

# Entry levels (admission_requirement.entry_level) a candidate can apply to from each level.
ENTRY_LEVELS = {
    "terminale": {"bac"}, "bac": {"bac"}, "prepa": {"bac+2"}, "licence": {"bac+2", "licence"},
    "master": {"licence", "master"}, "autre": set(),
}
LEVEL_LABELS = {"terminale": "en terminale", "bac": "bachelier", "prepa": "en fin de prépa",
                "licence": "licencié", "master": "titulaire d'un master", "autre": "autre niveau"}
QUESTIONS = {
    "current_level": "Quel est ton niveau actuel : terminale, bac obtenu, prépa terminée, licence ou master ?",
    "bac_section": "Quelle est ta section du bac (Math, Sciences, Technique, Informatique, Economie et Gestion…) ?",
    "prepa_track": "Quelle filière de prépa as-tu suivie (MP, PC, PT…) ?",
    "licence_specialty": "Quelle est la spécialité exacte de ta licence ?",
    "interests": "Quels domaines t'intéressent, et quel métier ou objectif vises-tu ?",
    "autre": "Quel est ton diplôme le plus élevé, et dans quelle spécialité ?",
}
INTEREST_WEIGHT, ADMISSION_WEIGHT = 0.6, 0.4
MIN_INTEREST = 0.2
# Words that say nothing about a field ("devenir ingénieur", "faire une licence").
_GENERIC = tokens("devenir travailler métier faire études étudier ingénieur ingénieurs licence master mastère "
                  "formation diplôme carrière domaine poste emploi plus bon bonne aime aimer veux voudrais "
                  "génie sciences science")


def missing_information(profile: CandidateProfile) -> list[str]:
    """Keys of QUESTIONS still needed before recommending anything."""
    level = profile.current_level
    if level is None:
        missing = ["current_level"]
    elif level in ("terminale", "bac") and not profile.bac_section:
        missing = ["bac_section"]
    elif level == "prepa" and not profile.prepa_track:
        missing = ["prepa_track"]
    elif level == "licence" and not profile.licence_specialty:
        missing = ["licence_specialty"]
    elif level == "autre":
        missing = ["autre"]
    else:
        missing = []
    if not (profile.field_of_interest or profile.goals):
        missing.append("interests")
    return missing


@dataclass
class _Program:
    code: str
    name: str
    institution: str
    level: str
    field: str | None
    description: str | None
    key_modules: list[str]
    career_outcomes: list[str]
    source_url: str | None
    entry_level: str | None
    selection_steps: list[str]
    min_average: float | None
    admission_url: str | None
    backgrounds: dict[str, list[str]] = field(default_factory=dict)
    tariff_count: int = 0
    tariff_confirmed: bool = False
    leads_to: list[str] = field(default_factory=list)


def _catalogue(conn: Connection, institution: str | None) -> list[_Program]:
    rows = conn.execute(
        f"""SELECT p.code, p.name, i.code AS institution, p.level::text AS level, p.field, p.description,
                  COALESCE(p.key_modules, '{{}}') AS key_modules, COALESCE(p.career_outcomes, '{{}}') AS career_outcomes,
                  p.source_url, r.id AS requirement_id, r.entry_level::text AS entry_level,
                  COALESCE(r.selection_steps, '{{}}') AS selection_steps, r.min_average, r.source_url AS admission_url,
                  ((SELECT count(*) FROM tariff t WHERE t.program_id = p.id AND {visible("t")}) +
                   (SELECT count(*) FROM fee_schedule f JOIN fee_schedule_program m ON m.schedule_id=f.id
                    WHERE m.program_id=p.id AND {public_condition(for_agent=True)})) AS tariff_count,
                  COALESCE((SELECT bool_and(t.is_confirmed) FROM tariff t WHERE t.program_id = p.id AND {visible("t")}),
                    EXISTS(SELECT 1 FROM fee_schedule f JOIN fee_schedule_program m ON m.schedule_id=f.id
                    WHERE m.program_id=p.id AND {public_condition(for_agent=True)}))
                    AS tariff_confirmed,
                  ARRAY(SELECT q.code FROM pathway w JOIN program q ON q.id = w.to_program_id
                        WHERE w.from_program_id = p.id AND {visible("q", active=True)} ORDER BY q.code) AS leads_to
           FROM program p JOIN institution i ON i.id = p.institution_id
           LEFT JOIN admission_requirement r ON r.program_id = p.id AND {visible("r")}
           WHERE {visible("p", active=True)} AND (%(institution)s::text IS NULL OR i.code = %(institution)s)
           ORDER BY i.code, p.code""",
        {"institution": institution}).fetchall()
    backgrounds: dict[int, dict[str, list[str]]] = {}
    for row in conn.execute("SELECT requirement_id, kind::text AS kind, value FROM accepted_background ORDER BY id"):
        backgrounds.setdefault(row["requirement_id"], {}).setdefault(row["kind"], []).append(row["value"])
    programs = []
    for r in rows:
        programs.append(_Program(
            code=r["code"], name=r["name"], institution=r["institution"], level=r["level"], field=r["field"],
            description=r["description"], key_modules=list(r["key_modules"]),
            career_outcomes=list(r["career_outcomes"]), source_url=r["source_url"], entry_level=r["entry_level"],
            selection_steps=list(r["selection_steps"]),
            min_average=float(r["min_average"]) if r["min_average"] is not None else None,
            admission_url=r["admission_url"], backgrounds=backgrounds.get(r["requirement_id"], {}),
            tariff_count=r["tariff_count"], tariff_confirmed=r["tariff_confirmed"], leads_to=list(r["leads_to"])))
    return programs


def _background(profile: CandidateProfile, program: _Program) -> tuple[str, str] | None:
    """(kind, value) of the candidate's background that this programme checks."""
    level = profile.current_level
    if level in ("terminale", "bac"):
        return "bac_section", profile.bac_section
    if level == "prepa":
        return "prepa_track", profile.prepa_track
    if level == "licence":
        return ("licence_specialty", profile.licence_specialty) if program.entry_level == "bac+2" \
            else ("diploma", "Licence")
    if level == "master":
        return "diploma", "Licence"
    return None


def _admission(profile: CandidateProfile, program: _Program) -> tuple[str | None, list[str]]:
    """'listed', 'to_confirm' or None (not accessible), with French reasons."""
    if program.entry_level not in ENTRY_LEVELS[profile.current_level]:
        return None, []
    kind, value = _background(profile, program)
    accepted = program.backgrounds.get(kind, [])
    reasons = []
    if accepted:
        if normalize_background(value) not in {normalize_background(a) for a in accepted}:
            return None, []
        status = "listed"
        reasons.append(f"« {value} » figure dans la liste officielle des parcours acceptés.")
    elif any(program.backgrounds.values()):
        return None, []  # the programme lists accepted backgrounds, none of this kind
    else:
        status = "to_confirm"
        reasons.append("Niveau d'entrée compatible, mais aucune liste de parcours acceptés n'est publiée : "
                       "admission à confirmer auprès du service des admissions.")
    if program.min_average is not None:
        if profile.bac_average is None:
            reasons.append(f"Moyenne minimale publiée : {program.min_average:g}/20.")
        elif profile.bac_average < program.min_average:
            return None, []
    if profile.current_level == "terminale":
        reasons.append("Sous réserve d'obtenir le bac.")
    if program.selection_steps:
        reasons.append("Sélection : " + ", ".join(program.selection_steps) + ".")
    return status, reasons


def _program_text(program: _Program) -> str:
    return " ".join([program.name, program.field or "", *program.key_modules, *program.career_outcomes,
                     program.description or ""])


def _interest(profile: CandidateProfile, program: _Program, weights: Similarity) -> tuple[float, list[str]]:
    """Weighted share of the candidate's interest words found in the programme, and matching items.

    Words frequent in the whole catalogue weigh less than distinctive ones, and generic words
    (« devenir », « ingénieur »…) are ignored, so a shared generic word is not a match.
    """
    wanted = tokens(" ".join(filter(None, [profile.field_of_interest, profile.goals]))) - _GENERIC
    if not wanted:
        return 0.0, []
    found = wanted & tokens(_program_text(program))
    total = sum(weights.weight(t) for t in wanted)
    score = sum(weights.weight(t) for t in found) / total
    items = [program.field or "", *program.key_modules, *program.career_outcomes]
    matching = [item for item in items if item and tokens(item) & found]
    return round(score, 3), list(dict.fromkeys(matching))[:4]


def _tariff_note(program: _Program) -> str:
    if program.tariff_count == 0:
        return "Aucun tarif publié : à demander au service des admissions."
    if program.tariff_confirmed:
        return "Tarifs officiels disponibles (outil get_tariffs)."
    return "Tarifs affichés sur le site, pas encore confirmés (outil get_tariffs)."


def recommend(conn: Connection, args: RecommendArgs) -> ToolResult:
    profile = args.profile
    missing = missing_information(profile)
    if missing:
        return ToolResult(tool="recommend_programs", status="clarification_needed",
                          message="Profil incomplet : poser ces questions avant de recommander des formations.",
                          questions=[QUESTIONS[key] for key in missing],
                          data={"missing": missing, "profile": profile.model_dump(exclude_none=True)})

    catalogue = _catalogue(conn, profile.institution)
    weights = Similarity([_program_text(p) for p in catalogue])
    candidates, excluded = [], 0
    for program in catalogue:
        status, reasons = _admission(profile, program)
        if status is None:
            excluded += 1
            continue
        interest, matching = _interest(profile, program, weights)
        candidates.append((program, status, reasons, interest, matching))
    if not candidates:
        return ToolResult(
            tool="recommend_programs", status="insufficient_evidence",
            data={"profile": profile.model_dump(exclude_none=True), "recommendations": [],
                  "excluded_programs": excluded},
            message="Aucune formation du catalogue n'accepte ce parcours selon les règles publiées : "
                    "à vérifier avec le service des admissions.")

    related = [c for c in candidates if c[3] >= MIN_INTEREST]
    pool = related or candidates
    ranked = sorted(pool, key=lambda c: (-(INTEREST_WEIGHT * c[3] + ADMISSION_WEIGHT * (c[1] == "listed")),
                                         c[0].code))[:args.max_results]
    recommendations, sources = [], []
    for program, status, reasons, interest, matching in ranked:
        why = list(reasons)
        if matching:
            why.insert(0, "En lien avec tes intérêts : " + " ; ".join(matching) + ".")
        elif interest >= MIN_INTEREST:
            why.insert(0, "La description officielle de la formation reprend des mots de tes intérêts.")
        if program.leads_to:
            why.append("Mène ensuite vers : " + ", ".join(program.leads_to) + ".")
        recommendations.append({
            "program_code": program.code, "name": program.name, "institution": program.institution,
            "level": program.level, "admission": status, "interest_match": interest,
            "score": round(INTEREST_WEIGHT * interest + ADMISSION_WEIGHT * (status == "listed"), 3),
            "reasons": why, "selection_steps": program.selection_steps, "tariffs": _tariff_note(program),
            "leads_to": program.leads_to,
        })
        sources.append(ToolSource(label=f"Fiche {program.code}", program_code=program.code, url=program.source_url))
        if program.admission_url and program.admission_url != program.source_url:
            sources.append(ToolSource(label=f"Admission {program.code}", program_code=program.code,
                                      url=program.admission_url))
    message = (f"{len(recommendations)} formation(s) accessible(s) {LEVEL_LABELS[profile.current_level]} "
               "selon les règles d'admission publiées. Recommandation indicative, pas une décision d'admission.")
    if not related:
        message += " Aucune ne correspond directement aux intérêts indiqués."
    return ToolResult(tool="recommend_programs", status="ok", message=message, sources=sources,
                      data={"profile": profile.model_dump(exclude_none=True), "recommendations": recommendations,
                            "excluded_programs": excluded})
