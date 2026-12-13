"""Prepare fee excerpts without changing indexed text or citation identities."""

import re
from decimal import Decimal

from app.services import tariff_scope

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
_CURRENCY_CAVEAT = re.compile(
    r"\b(?:TND|DT|dinars?|EUR|euros?|devise|monnaie)\s*"
    r"(?:\(\s*|[, :]\s*|(?:est|reste)\s+)?"
    r"(?:présum\w*|suppos\w*|non\s+(?:confirm\w*|indiqu\w*|précis\w*))\b",
    re.I,
)
_UNVERIFIED_INSTALLMENTS = re.compile(
    r"\b(?:aucun montant de tranche validé|montants? (?:des tranches? )?incohérents?)\b", re.I,
)
_UNVERIFIED_DATES = re.compile(r"\bdates? non confirmées?\b", re.I)
_REFERENCES = re.compile(r"\[\d+\](?:\s*(?:,|et)?\s*\[\d+\])*")
_TOTAL = re.compile(r"\b(?:total annuel|montant annuel(?: total)?)\s*:?\s*", re.I)
_PRICE_CLAIM = re.compile(
    r"\b(?:coûte(?:nt)?|s[’']élève(?:nt)?\s+à|(?:tarif|prix|montant|total|frais)\s+"
    r"[^\d.!?]{0,50}?(?:est|sont)\s+(?:de|à))\s+(?=\d)", re.I,
)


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
    if re.search(r"\b(?:deux|2)\s+tranches\b", question, re.I):
        wanted.add("semestriel")
    currency_note = _CURRENCY_CAVEAT.search(content)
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
    if currency_note and not _CURRENCY_CAVEAT.search(content):
        content += f"\n{currency_note[0]}."
    return _MONEY.sub(_format, content).strip()


def _dates(text: str) -> set[tuple[int, int, int]]:
    result = set()
    for day, month, year in _DATE.findall(text.lower()):
        index = int(month) if month.isdigit() else _MONTHS.index(month) + 1
        result.add((int(day), index, int(year)))
    return result


def unverified_installments(text: str) -> bool:
    return bool(_UNVERIFIED_INSTALLMENTS.search(text))


def unverified_dates(text: str) -> bool:
    return bool(_UNVERIFIED_DATES.search(text))


def _has_currency_caveat(text: str, currency: str) -> bool:
    aliases = {"TND": ("tnd", "dt", "dinar"), "EUR": ("eur", "euro")}
    return any(
        match[0].casefold().startswith((*aliases[currency], "devise", "monnaie"))
        for match in _CURRENCY_CAVEAT.finditer(text)
    )


def _verified_difference(claim: str, value: Decimal, currency: str, sources: list[str]) -> bool:
    if len(sources) != 2 or not re.search(r"\b(?:écart|différence)\b", claim, re.I):
        return False
    totals = [_MONEY.match(source, m.end()) for source in sources if (m := _TOTAL.search(source))]
    if len(totals) != 2 or not all(totals):
        return False
    (first, first_currency), (second, second_currency) = map(_amount, totals)
    return first_currency == second_currency == currency and value == abs(first - second)


def _verified_claim(claim: str, sources: list[str], headings: list[str]) -> bool:
    if not _dates(claim).issubset(_dates("\n".join(sources))):
        return False
    without_dates = _DATE.sub("", tariff_scope.PERIOD.sub("", claim))
    if any(not _MONEY.match(without_dates, price.end()) for price in _PRICE_CLAIM.finditer(without_dates)):
        return False
    matches = list(_MONEY.finditer(claim))
    categories = tariff_scope.categories(claim) if matches else set()
    periods = set(tariff_scope.academic_periods(claim)) if matches else set()
    for index, match in enumerate(matches):
        value, currency = _amount(match)
        supporting = [
            source for source, heading in zip(sources, headings, strict=True)
            if (value, currency) in {_amount(m) for m in _MONEY.finditer(source)}
            and (not categories or not tariff_scope.categories(heading)
                 or categories <= tariff_scope.categories(heading))
            and periods <= set(tariff_scope.academic_periods(f"{heading} {source}"))
        ]
        if not supporting:
            if not _verified_difference(claim, value, currency, sources):
                return False
            supporting = sources
        if any(_has_currency_caveat(source, currency) for source in supporting):
            following = matches[index + 1].start() if index + 1 < len(matches) else len(claim)
            local = claim[match.start():following]
            if not _has_currency_caveat(local, currency):
                return False
    return True


def verified(
    answer: str,
    evidence: dict[str, str],
    *,
    headings: dict[str, str] | None = None,
    required_categories: set[str] | None = None,
) -> bool:
    """Check each cited amount, currency qualification and complete date."""
    priced_categories: set[str] = set()
    for sentence in re.split(r"(?<=[.!?])\s+(?!\[\d+\])", answer):
        start = 0
        for citation in _REFERENCES.finditer(sentence):
            refs = list(dict.fromkeys(r for r in re.findall(r"\[(\d+)\]", citation[0]) if r in evidence))
            claim = sentence[start:citation.start()]
            claim_headings = [(headings or {}).get(r, "") for r in refs]
            if not _verified_claim(claim, [evidence[r] for r in refs], claim_headings):
                return False
            amounts = {_amount(match) for match in _MONEY.finditer(claim)}
            if amounts:
                for ref, heading in zip(refs, claim_headings, strict=True):
                    if amounts.intersection(_amount(match) for match in _MONEY.finditer(evidence[ref])):
                        priced_categories.update(tariff_scope.categories(heading) & tariff_scope.categories(claim))
            start = citation.end()
        if not _verified_claim(sentence[start:], [], []):
            return False
    return (required_categories or set()) <= priced_categories
