"""Prepare fee excerpts without changing indexed text or citation identities."""

import re
from decimal import Decimal

_MONEY = re.compile(
    r"(?<![\d.,])(\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)?)\s*(€|EUR\b|euros?\b|TND\b|DT\b|dinars?\b)",
    re.I,
)
_SCHEDULE = re.compile(r"(?:Paiement|Échéancier)\s+(mensuel|trimestriel|semestriel)", re.I)
_DATE = re.compile(
    r"\b(\d{1,2})[ ./-]+(\d{1,2}|janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)"
    r"[ ./-]+(\d{4})\b", re.I,
)
_MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


def _amount(match: re.Match) -> tuple[Decimal, str]:
    value = Decimal("".join(match[1].split()).replace(",", "."))
    currency = "EUR" if match[2].lower().startswith(("€", "eur")) else "TND"
    return value, currency


def _format(match: re.Match) -> str:
    value, currency = _amount(match)
    number = format(value, "f")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
        if currency == "EUR" and "." in number and len(number.split(".")[1]) == 1:
            number += "0"
    return f"{number} {currency}"


def excerpt(question: str, content: str) -> str:
    """Keep totals, the requested schedule and its caveats together."""
    wanted = set(re.findall(r"mensuel|trimestriel|semestriel", question.lower()))
    labels = list(_SCHEDULE.finditer(content))
    if wanted and labels and "frais" in content.lower():
        prefix = content[:labels[0].start()]
        # Overlap from a previous schedule can start mid-list with unlabeled dates.
        if "montant annuel total" not in prefix and "\n\n" in prefix:
            prefix = prefix.split("\n\n", 1)[0] + "\n\n"
        sections = []
        for i, label in enumerate(labels):
            end = labels[i + 1].start() if i + 1 < len(labels) else len(content)
            if label[1].lower() in wanted:
                sections.append(content[label.start():end])
        content = prefix + "".join(sections)
    return _MONEY.sub(_format, content).strip()


def _dates(text: str) -> set[tuple[int, int, int]]:
    result = set()
    for day, month, year in _DATE.findall(text.lower()):
        index = int(month) if month.isdigit() else _MONTHS.index(month) + 1
        result.add((int(day), index, int(year)))
    return result


def verified(answer: str, evidence: dict[str, str]) -> bool:
    """Match amounts and full payment dates to the excerpts cited for each sentence."""
    for sentence in re.split(r"(?<=[.!?])\s+(?!\[\d+\])", answer):
        amounts = {_amount(m) for m in _MONEY.finditer(sentence)}
        dates = _dates(sentence)
        if not amounts and not dates:
            continue
        refs = re.findall(r"\[(\d+)\]", sentence)
        source = "\n".join(evidence[r] for r in refs if r in evidence)
        if not amounts.issubset({_amount(m) for m in _MONEY.finditer(source)}):
            return False
        if not dates.issubset(_dates(source)):
            return False
    return True
