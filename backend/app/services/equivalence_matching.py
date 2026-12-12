"""SA-71 subject matching: compare a reviewed SA-70 dossier with an official study plan.

Interface agreed in docs/Sprint 2/sa70-sa71-sa72-equivalence-contract.md:

    from app.services.equivalence_matching import compare
    result = compare(conn, request, thresholds=None)

The result is an indicative pre-analysis for SA-72, never an academic decision. Target
subjects come only from the programme's verified official plan (program_study_plan /
program_subject). Without one, the result is ``insufficient_evidence``.

Method ``sa71-v1``: lexical similarity (accents, case, stop words and short suffixes
ignored, a small French/English glossary), then hours and credit ratios when both sides
give them in comparable units. Thresholds are configurable and stored in the result.
"""
import math
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from difflib import SequenceMatcher
from typing import Any

from psycopg import Connection

from app.schemas.equivalence import (
    CandidateSubject,
    Coverage,
    EquivalenceInput,
    EquivalenceResult,
    MatchEvidence,
    MatchingThresholds,
    SubjectMatch,
    TargetSubject,
)
from app.services.study_plans import get_verified_plan

METHOD = "sa71-v1"
# A candidate supports a target when their similarity reaches SUPPORT_MIN; it may support
# up to MAX_TARGETS_PER_CANDIDATE targets that are within SUPPORT_MARGIN of its best one.
SUPPORT_MIN = 0.4
SUPPORT_MARGIN = 0.1
MAX_TARGETS_PER_CANDIDATE = 3
WEIGHTS = {"content": 0.6, "hours": 0.25, "credits": 0.15}

_STOP = {
    "a", "au", "aux", "avec", "d", "de", "des", "du", "en", "et", "l", "la", "le", "les", "pour", "sur",
    "un", "une", "par", "dans", "ou", "of", "the", "and", "to", "for", "in", "on", "an", "with",
    "introduction", "intro", "notions", "fondamentaux", "general", "generale",
    "i", "ii", "iii", "iv", "v", "1", "2", "3", "4", "01", "02", "03", "04", "niveau", "level",
    "partie", "part", "cours", "course", "module", "nouveau", "ancien", "programme",
}
# English terms mapped to the French stem used by the official plans.
_GLOSSARY = {
    "mathematics": "mathem", "math": "mathem", "maths": "mathem", "calculus": "analys",
    "analysis": "analys", "algebra": "algebr", "probability": "probab", "probabilities": "probab",
    "statistics": "statis", "programming": "progra", "algorithms": "algori", "algorithm": "algori",
    "algorithmics": "algori", "database": "bases", "databases": "bases", "data": "donnee",
    "networks": "reseau", "network": "reseau", "networking": "reseau", "systems": "system",
    "operating": "exploi", "software": "logici", "engineering": "genie", "physics": "physiq",
    "electronics": "electr", "electronic": "electr", "electrical": "electr", "mechanics": "mecani",
    "mechanical": "mecani", "fluid": "fluide", "fluids": "fluide", "heat": "chaleu",
    "thermodynamics": "thermo", "materials": "materi", "material": "materi", "chemistry": "chimie",
    "english": "anglai", "french": "franca", "management": "gestio", "security": "securi",
    "web": "web", "object": "objet", "oriented": "orient", "artificial": "artifi",
    "intelligence": "intell", "machine": "machin", "learning": "appren", "numerical": "numeri",
    "methods": "method", "signal": "signal", "processing": "traite", "control": "comman",
    "automation": "automa", "structures": "struct", "structure": "struct", "drawing": "dessin",
    "design": "concep", "project": "projet", "internship": "stage", "graph": "graphe",
    "graphs": "graphe", "operations": "operat", "research": "recher", "compilation": "compil",
    "compilers": "compil", "architecture": "archit", "computer": "ordina", "computers": "ordina",
}
_STEM = 6


def _ascii(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c))


def tokens(text: str | None) -> set[str]:
    """Normalised word stems used for the lexical similarity."""
    if not text:
        return set()
    result = set()
    for word in re.findall(r"[a-z0-9]+", _ascii(text)):
        if word in _STOP or (len(word) < 3 and not word.isalpha()):
            continue
        if word in _GLOSSARY:
            result.add(_GLOSSARY[word])
        elif len(word) >= 3:
            result.add(word[:_STEM])
    return result


class Similarity:
    """Lexical similarity weighted by how rare each word stem is in the official plan.

    A word printed in many subject names of the plan (e.g. « programmation ») weighs less
    than a distinctive one (e.g. « compilation »), so one shared generic word is not enough.
    """

    def __init__(self, plan_names: list[str]):
        sets = [tokens(name) for name in plan_names]
        self._n = max(len(sets), 1)
        self._df: dict[str, int] = {}
        for token_set in sets:
            for token in token_set:
                self._df[token] = self._df.get(token, 0) + 1

    def weight(self, token: str) -> float:
        return math.log(1 + self._n / self._df.get(token, 1))

    def _sum(self, items: set[str]) -> float:
        return sum(self.weight(t) for t in items)

    def names(self, target: str, candidate: str) -> float:
        """0..1 similarity of a target subject name and a candidate subject name."""
        ta, tb = tokens(target), tokens(candidate)
        if not ta or not tb:
            return 0.0
        shared = self._sum(ta & tb)
        dice = 2 * shared / (self._sum(ta) + self._sum(tb))
        covered = shared / self._sum(ta)
        sequence = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
        return round(min(1.0, 0.6 * dice + 0.25 * covered + 0.15 * sequence), 4)

    def content(self, target_name: str, candidate: CandidateSubject) -> float:
        """Best of name-to-name and name-to-syllabus (description and keywords) similarity."""
        best = self.names(target_name, candidate.name)
        extra = tokens(" ".join([candidate.description or "", *candidate.keywords]))
        target = tokens(target_name)
        if extra and target:
            covered = self._sum(target & extra) / self._sum(target)
            best = max(best, round(0.9 * covered, 4))
        return best


def _has_evidence(candidate: CandidateSubject) -> bool:
    hours = candidate.hours.effective_total() if candidate.hours else None
    return bool(hours or candidate.credits is not None or candidate.description or candidate.keywords)


@dataclass
class _Target:
    subject: TargetSubject
    year: int
    supports: list[tuple[CandidateSubject, float, float]] = field(default_factory=list)  # (cand, sim, share)
    match: SubjectMatch | None = None


def _target_scope(plan: dict[str, Any], year: int, track: str | None) -> tuple[list[_Target], list[str]]:
    warnings: list[str] = []
    rows = [s for s in plan["subjects"] if s["year_level"] == year]
    tracks = sorted({s["track"] for s in rows if s["track"]})
    if tracks and track is None:
        warnings.append(
            f"Le plan prévoit des parcours en année {year} ({', '.join(tracks)}) : "
            "seules les matières communes sont comparées."
        )
    elif track is not None and track not in tracks:
        warnings.append(f"Parcours « {track} » absent du plan officiel en année {year} : "
                        "seules les matières communes sont comparées.")
    selected = [s for s in rows if s["track"] in (None, track) and s["option_group"] is None]
    if any(s["option_group"] for s in rows):
        warnings.append("Les matières optionnelles du plan ne sont pas exigées dans la comparaison.")
    credit_system = plan["credit_system"]
    targets = [
        _Target(
            subject=TargetSubject(
                code=s["official_code"] or s["subject_key"], name=s["name"], semester=s["semester"],
                hours=s["hours"], credits=s["credits"],
                credit_system=credit_system if s["credits"] is not None else None,
            ),
            year=s["year_level"],
        )
        for s in selected
    ]
    return targets, warnings


def _insufficient(request: EquivalenceInput, thresholds: MatchingThresholds, warnings: list[str],
                  missing: list[TargetSubject] | None = None) -> EquivalenceResult:
    return EquivalenceResult(
        request_id=request.request_id, request_version=request.request_version,
        target_program_code=request.target_program_code, method=METHOD,
        computed_at=datetime.now(UTC), status="insufficient_evidence", overall_rate=None,
        confidence=None, thresholds=thresholds, missing_subjects=missing or [],
        unmatched_candidate_subject_ids=[s.subject_id for s in request.subjects], warnings=warnings,
    )


def compare(conn: Connection, request: EquivalenceInput, thresholds: MatchingThresholds | None = None,
            *, target_year: int = 1, track: str | None = None) -> EquivalenceResult:
    """Compare the candidate's subjects with the official plan of ``request.target_program_code``.

    ``target_year`` (default 1) and ``track`` choose which part of the plan is required.
    """
    thresholds = thresholds or MatchingThresholds()
    plan = get_verified_plan(conn, request.target_program_code)
    if plan is None:
        return _insufficient(request, thresholds, [
            f"Aucun plan d'études officiel vérifié pour {request.target_program_code} : "
            "comparaison impossible."])
    return match_plan(plan, request, thresholds, target_year=target_year, track=track)


def match_plan(plan: dict[str, Any], request: EquivalenceInput, thresholds: MatchingThresholds,
               *, target_year: int = 1, track: str | None = None) -> EquivalenceResult:
    """The matching itself, on an already loaded plan (no database access)."""
    targets, warnings = _target_scope(plan, target_year, track)
    warnings.extend(_plan_warnings(plan))
    if not targets:
        return _insufficient(request, thresholds, [
            f"Le plan officiel de {request.target_program_code} n'a aucune matière obligatoire "
            f"en année {target_year}.", *warnings])

    failed = [c for c in request.subjects if c.passed is False]
    usable = [c for c in request.subjects if c.passed is not False]
    if failed:
        warnings.append(f"{len(failed)} matière(s) non validée(s) ne sont pas comptées.")
    if not any(_has_evidence(c) for c in usable):
        return _insufficient(
            request, thresholds,
            ["Aucune matière du candidat n'a d'heures, de crédits ou de contenu : comparaison impossible.",
             *warnings],
            missing=[t.subject for t in targets])

    similarity = Similarity([subject["name"] for subject in plan["subjects"]])
    _assign(targets, usable, similarity)
    matches, missing, used_ids = [], [], set()
    for target in targets:
        target.match = _score(target, thresholds) if target.supports else None
        if target.match is None:
            missing.append(target.subject)
            continue
        matches.append(target.match)
        used_ids.update(target.match.candidate_subject_ids)

    coverage = _coverage(targets)
    unmatched = [c.subject_id for c in request.subjects if c.subject_id not in used_ids]
    warnings.extend(_candidate_warnings(usable, plan))
    rate = _overall_rate(targets)
    if matches and all(m.status == "insufficient_evidence" for m in matches):
        return _insufficient(
            request, thresholds,
            ["Aucune correspondance ne repose sur des preuves suffisantes (heures, crédits ou contenu).",
             *warnings],
            missing=missing)
    return EquivalenceResult(
        request_id=request.request_id, request_version=request.request_version,
        target_program_code=request.target_program_code, method=METHOD,
        computed_at=datetime.now(UTC), status="computed", overall_rate=rate,
        confidence=_confidence(plan, matches, targets), thresholds=thresholds, coverage=coverage,
        matches=matches, missing_subjects=missing, unmatched_candidate_subject_ids=unmatched,
        warnings=_dedupe(warnings),
    )


def _assign(targets: list[_Target], candidates: list[CandidateSubject], similarity: Similarity) -> None:
    """Each candidate supports its best target(s); its hours are split between them."""
    for candidate in candidates:
        scored = sorted(
            ((similarity.content(t.subject.name, candidate), i) for i, t in enumerate(targets)),
            reverse=True,
        )
        best = scored[0][0] if scored else 0.0
        if best < SUPPORT_MIN:
            continue
        chosen = [(sim, i) for sim, i in scored if sim >= max(SUPPORT_MIN, best - SUPPORT_MARGIN)]
        chosen = chosen[:MAX_TARGETS_PER_CANDIDATE]
        total = sum(sim for sim, _ in chosen)
        for sim, i in chosen:
            targets[i].supports.append((candidate, sim, sim / total))


def _score(target: _Target, thresholds: MatchingThresholds) -> SubjectMatch | None:
    subject = target.subject
    supports = target.supports
    ids = [c.subject_id for c, _, _ in supports]
    similarity = max(sim for _, sim, _ in supports)
    reasons = []

    hours_ratio = None
    shared_hours = [(_hours(c), share) for c, _, share in supports]
    if subject.hours and all(h is not None for h, _ in shared_hours):
        hours_ratio = round(sum(h * share for h, share in shared_hours) / subject.hours, 3)
    elif subject.hours is None:
        reasons.append("Volume horaire non indiqué dans le plan officiel.")
    else:
        reasons.append("Volume horaire du candidat non indiqué.")

    credits_ratio = None
    systems = {c.credit_system for c, _, _ in supports}
    if subject.credits and subject.credit_system and systems == {subject.credit_system} \
            and all(c.credits is not None for c, _, _ in supports):
        credits_ratio = round(sum(c.credits * share for c, _, share in supports) / subject.credits, 3)
    elif subject.credits is not None and subject.credit_system is None:
        reasons.append("Système de crédits du plan officiel non précisé : crédits non comparés.")
    elif subject.credits is not None and any(c.credits is not None for c, _, _ in supports):
        reasons.append("Crédits dans des systèmes différents ou inconnus : crédits non comparés.")

    passed_values = {c.passed for c, _, _ in supports}
    passed = True if passed_values == {True} else None
    if None in passed_values:
        reasons.append("Résultat de la matière non indiqué sur le relevé.")
    if len(supports) > 1:
        reasons.append(f"Correspondance répartie sur {len(supports)} matières du candidat.")

    evidence = MatchEvidence(content_similarity=similarity, hours_ratio=hours_ratio,
                             credits_ratio=credits_ratio, passed=passed)
    if not any(_has_evidence(c) for c, _, _ in supports):
        reasons.insert(0, "Seul l'intitulé est connu (ni heures, ni crédits, ni contenu) : "
                          "pas de conclusion sur un simple nom.")
        return SubjectMatch(target_subject=subject, candidate_subject_ids=ids,
                            status="insufficient_evidence", score=None, evidence=evidence, reasons=reasons)

    parts = {"content": similarity}
    if hours_ratio is not None:
        parts["hours"] = min(hours_ratio, 1.0)
    if credits_ratio is not None:
        parts["credits"] = min(credits_ratio, 1.0)
    weight = sum(WEIGHTS[k] for k in parts)
    score = round(sum(WEIGHTS[k] * v for k, v in parts.items()) / weight, 3)
    if score >= thresholds.equivalent:
        status = "equivalent"
        reasons.insert(0, f"Intitulés ou contenus proches (similarité {similarity:.2f}).")
    elif score >= thresholds.partial:
        status = "partial"
        reasons.insert(0, f"Correspondance partielle (score {score:.2f}).")
    else:
        return None  # too weak: the target stays missing and the candidate unmatched
    if hours_ratio is not None and hours_ratio < 0.7:
        reasons.append(f"Volume horaire inférieur au plan officiel ({hours_ratio:.0%}).")
    return SubjectMatch(target_subject=subject, candidate_subject_ids=ids, status=status, score=score,
                        evidence=evidence, reasons=reasons)


def _hours(candidate: CandidateSubject) -> float | None:
    return candidate.hours.effective_total() if candidate.hours else None


def _counted(target: _Target) -> bool:
    return target.match is not None and target.match.status != "insufficient_evidence"


def _coverage(targets: list[_Target]) -> Coverage:
    """Required totals need every target value; matched values count each candidate share once."""
    required_hours = _total([t.subject.hours for t in targets])
    required_credits = _total([t.subject.credits for t in targets]) \
        if all(t.subject.credit_system for t in targets) else None
    matched_hours = matched_credits = None
    if required_hours is not None:
        matched_hours = 0.0
        for t in targets:
            if _counted(t):
                shares = [(_hours(c) or 0.0) * share for c, _, share in t.supports]
                matched_hours += min(sum(shares), t.subject.hours)
        matched_hours = round(matched_hours, 2)
    if required_credits is not None:
        matched_credits = 0.0
        for t in targets:
            if _counted(t):
                same = [(c.credits or 0.0) * share for c, _, share in t.supports
                        if c.credit_system == t.subject.credit_system]
                matched_credits += min(sum(same), t.subject.credits)
        matched_credits = round(matched_credits, 2)
    return Coverage(matched_hours=matched_hours, required_hours=required_hours,
                    matched_credits=matched_credits, required_credits=required_credits)


def _total(values: list[float | None]) -> float | None:
    return round(sum(values), 2) if values and all(v is not None for v in values) else None


def _overall_rate(targets: list[_Target]) -> float:
    """Weighted mean of target fulfilment: credits if all known, else hours, else equal weights."""

    def weight(t: _Target) -> float:
        if all(x.subject.credits for x in targets):
            return t.subject.credits
        if all(x.subject.hours for x in targets):
            return t.subject.hours
        return 1.0

    def fulfilment(t: _Target) -> float:
        match = t.match
        if match is None or match.score is None:
            return 0.0
        return 1.0 if match.status == "equivalent" else match.score

    total = sum(weight(t) for t in targets)
    return round(100 * sum(weight(t) * fulfilment(t) for t in targets) / total, 1)


def _confidence(plan: dict[str, Any], matches: list[SubjectMatch], targets: list[_Target]) -> str:
    points = 0
    if plan["academic_year"]:
        points += 1
    if plan["credit_system"] or all(t.subject.hours for t in targets):
        points += 1
    measured = [m for m in matches if m.evidence.hours_ratio is not None or m.evidence.credits_ratio is not None]
    if matches and len(measured) / len(matches) >= 0.6:
        points += 1
    if points >= 3:
        return "high"
    return "medium" if points == 2 else "low"


def _plan_warnings(plan: dict[str, Any]) -> list[str]:
    warnings = []
    if not plan["academic_year"]:
        warnings.append("Année universitaire du plan officiel non indiquée dans le document source.")
    if plan["credit_system"] is None:
        warnings.append("Système de crédits du plan officiel non précisé : crédits non comparés.")
    subjects = plan["subjects"]
    if all(s["hours"] is None for s in subjects):
        warnings.append("Le plan officiel ne donne pas de volumes horaires.")
    if all(s["credits"] is None for s in subjects):
        warnings.append("Le plan officiel ne donne pas de crédits.")
    return warnings


def _candidate_warnings(candidates: list[CandidateSubject], plan: dict[str, Any]) -> list[str]:
    warnings = []
    if candidates and not any(c.description or c.keywords for c in candidates):
        warnings.append("Aucun programme de cours (syllabus) fourni : comparaison sur les intitulés.")
    systems = {c.credit_system for c in candidates if c.credit_system}
    if plan["credit_system"] and systems - {plan["credit_system"]}:
        warnings.append("Crédits du candidat dans un autre système que le plan officiel : non convertis.")
    return warnings


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
