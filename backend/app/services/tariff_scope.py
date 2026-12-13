"""Recognize tariff constraints in user turns and official tariff headings."""

import re
from collections.abc import Mapping, Sequence


TARIFF = re.compile(
    r"\b(?:frais|tarifs?|barèmes?|prix|coûte[nt]*|coût|tuition|fees?|tranches?|scolarité|échéanciers?)\b",
    re.I,
)
CAMPUS = re.compile(r"\b(?:IIT|ISB)\b", re.I)
PERIOD = re.compile(r"\b20\d{2}[-–]20\d{2}\b")
TRACK = re.compile(r"\b(?:anglophone|francophone)s?\b", re.I)
COMPARISON = re.compile(r"\b(?:compar\w*|différence|écart|les deux|ces deux)\b", re.I)
INSTALLMENTS = re.compile(r"\b(?:tranches?|versements?|échéanciers?)\b", re.I)
_CATEGORIES = {
    "standard": re.compile(r"\b(?:standard\w*|tunisien\w*|(?:barème|tarif) national)\b", re.I),
    "étudiants étrangers": re.compile(r"\b(?:étrang|internationa)\w+\b", re.I),
    "diplômés NAU": re.compile(r"\bNAU\b", re.I),
}
_CYCLES = {
    "licence": re.compile(r"\blicence\b", re.I),
    "cycle ingénieur": re.compile(r"\b(?:ingénieurs?|génie)\b", re.I),
    "cycle préparatoire": re.compile(r"\b(?:prépa|préparatoire)\b", re.I),
    "architecture": re.compile(r"\barchitecture\b", re.I),
    "mastère": re.compile(r"\b(?:mastère|master)\b", re.I),
    "MBA": re.compile(r"\bMBA\b", re.I),
}
_NAU_COHORT = re.compile(
    r"\b(?:(?:pour\s+(?:un\s+|les\s+)?)?diplômé\w*\s+(?:licence/préparatoire\s+)?)?"
    r"NAU(?:\s+20\d{2}[-–]20\d{2})?\b", re.I,
)
_REFERENCE = re.compile(r"\b(?:même|ces|cela|celles?|celui|précédent\w*|autre|ce cursus)\b|^\s*et\b", re.I)
_ENGINEERING_SUBJECT = re.compile(
    r"\b(?:génie|ingénieur)\s+(?:d(?:e\s+(?:la\s+|l[’'])?|[’'])|des\s+)?"
    r"(?!(?:à|au|en|pour|de|du|chez|ou|et|anglophone|francophone|IIT|ISB)\b)[a-zà-ÿ]{3,}\b",
    re.I,
)
_SUBJECT_AFTER_CYCLE = re.compile(
    r"\b(?:licence|ingénieur|génie|préparatoire|mastère)\s+(?:en\s+|d[’']|de\s+|des\s+)?"
    r"(?!(?:anglophone|francophone|pour|chez|cycle|première|deuxième)\b)([a-zà-ÿ]{4,})\b",
    re.I,
)
_YEAR_NAMES = ("première", "deuxième", "troisième", "quatrième", "cinquième", "sixième")


def categories(text: str) -> set[str]:
    return {name for name, pattern in _CATEGORIES.items() if pattern.search(text)}


def cycles(text: str) -> set[str]:
    text = _NAU_COHORT.sub("", text)
    return {name for name, pattern in _CYCLES.items() if pattern.search(text)}


def academic_periods(text: str) -> list[str]:
    """A NAU diploma cohort is distinct from the year to which a tariff applies."""
    return [period.replace("–", "-") for period in PERIOD.findall(_NAU_COHORT.sub("", text))]


def study_years(text: str) -> set[int]:
    return {
        index for index, name in enumerate(_YEAR_NAMES, 1)
        if re.search(rf"\b(?:{name}|{index}(?:re|ère|ere|e|ème|eme))\s+année\b", text, re.I)
    }


def preserve_user_scope(query: str, question: str, anchor: str) -> str:
    """Carry only the applicable scope from the user turn that named the programme."""
    fields = (
        (set(CAMPUS.findall(question.upper())), set(CAMPUS.findall(anchor.upper())),
         set(CAMPUS.findall(query.upper()))),
        (set(academic_periods(question)), set(academic_periods(anchor)), set(academic_periods(query))),
        (cycles(question), cycles(anchor), cycles(query)),
        (categories(question), categories(anchor), categories(query)),
        (set(TRACK.findall(question.lower())), set(TRACK.findall(anchor.lower())), set(TRACK.findall(query.lower()))),
    )
    missing = [value for current, previous, rewritten in fields for value in sorted((current or previous) - rewritten)]
    years = study_years(question) or study_years(anchor)
    missing.extend(f"{year}e année" for year in sorted(years - study_years(query)))
    return " ".join([query, *missing])


def heading_subject_matches(question: str, heading: str) -> bool:
    """Match actual programme terms, excluding tariff and cycle labels."""
    row = heading.split(" > ")[-1]
    for cycle in _CYCLES.values():
        row = cycle.sub("", row)
    row = TRACK.sub("", row)
    subject = re.split(r"\s[—–]\s+(?=\d|première|deuxième|troisième)", row, maxsplit=1)[0]
    words = set(re.findall(r"[^\W\d_]{4,}", subject.casefold())) - {"cycle", "frais", "année"}
    return bool(words.intersection(re.findall(r"[^\W\d_]{4,}", question.casefold())))


def contextual_query(question: str, history: Sequence[Mapping[str, str]]) -> str | None:
    """Retain tariff scope across comparisons and answers to clarification questions."""
    user_turns = [message["content"] for message in history if message["role"] == "user"]
    anchors = [i for i, turn in enumerate(user_turns) if TARIFF.search(turn) and CAMPUS.search(turn)]
    if not history:
        return None
    if not anchors or (CAMPUS.search(question) and not _REFERENCE.search(question)):
        if not TARIFF.search(question) or cycles(question):
            return None
        campuses = set(CAMPUS.findall(question.upper()))
        words = set(re.findall(r"\w+", question.casefold()))
        for turn in reversed(user_turns):
            subjects = {subject.casefold() for subject in _SUBJECT_AFTER_CYCLE.findall(turn)}
            prior_campuses = set(CAMPUS.findall(turn.upper()))
            prior_cycles = cycles(turn)
            matching_subjects = subjects.intersection(words)
            if matching_subjects and len(prior_cycles) == 1 and (
                not campuses or not prior_campuses or campuses == prior_campuses
            ):
                cycle = next(iter(prior_cycles))
                return f"{question} {cycle} {min(matching_subjects)}"
        return None
    anchor = anchors[-1]
    comparison = bool(COMPARISON.search(question))
    referenced = bool(_REFERENCE.search(question) or COMPARISON.search(question))
    fragment = history[-1]["role"] == "assistant" and "?" not in question and bool(
        history[-1].get("grounding_status") == "clarification_needed"
        or (history[-1]["content"].rstrip().endswith("?") and len(question.split()) <= 12
            and (categories(question) or cycles(question) or TRACK.search(question)
                 or study_years(question) or academic_periods(question)))
    )
    if not (referenced or fragment):
        return None
    campuses = set(CAMPUS.findall(question.upper()))
    if campuses and campuses != set(CAMPUS.findall(user_turns[anchor].upper())):
        return None
    if comparison and len(anchors) > 1:
        previous = anchors[-2]
        same_campus = set(CAMPUS.findall(user_turns[previous].upper())) == set(CAMPUS.findall(user_turns[anchor].upper()))
        if same_campus and categories(user_turns[previous]) != categories(user_turns[anchor]):
            anchor = previous

    scope = user_turns[anchor:]
    if any("?" in turn and not (TARIFF.search(turn) and (_REFERENCE.search(turn) or comparison)) for turn in scope[1:]):
        return None
    if TARIFF.search(question) and not (COMPARISON.search(question) or categories(question) or fragment):
        # The general resolver can determine whether a new fee question shares this subject.
        return None
    # A newly requested category replaces the old category and its eligibility cohort.
    if categories(question) and not comparison:
        scope = [_NAU_COHORT.sub("", turn) for turn in scope]
        for name, pattern in _CATEGORIES.items():
            if name not in categories(question):
                scope = [pattern.sub("", turn) for turn in scope]
    if not comparison:
        for name, pattern in _CYCLES.items():
            if cycles(question) and name not in cycles(question):
                scope = [pattern.sub("", turn) if name in cycles(turn) else turn for turn in scope]
        if TRACK.search(question):
            scope = [TRACK.sub("", turn) for turn in scope]
    return " ".join([*scope, question])


def clarification(query: str, *, compare: bool = False) -> str | None:
    if set(CAMPUS.findall(query.upper())) != {"IIT"} or not TARIFF.search(query):
        return None
    if cycles(query) == {"cycle ingénieur"} and not _ENGINEERING_SUBJECT.search(query):
        # Published engineering grids distinguish programme rows.
        generic = re.search(r"\b(?:cycle\s+(?:d[’']\s*)?ingénieur|ingénieur)\b", query, re.I)
        if generic and not (categories(query) and INSTALLMENTS.search(query) and TRACK.search(query)):
            return "De quelle filière du cycle ingénieur parles-tu ?"
    if not categories(query):
        return "Quel barème de l’IIT te concerne (standard, étudiant étranger ou diplômé NAU) ?"
    if compare and len(categories(query)) == 1:
        return "À quel autre barème veux-tu le comparer ?"
    return None
