from app.services.fee_evidence import excerpt, verified


def test_normalization_preserves_milliemes():
    assert excerpt("", "1 308,875 EUR, 3 819,900 EUR et 9 029,475 TND") == (
        "1308.875 EUR, 3819.90 EUR et 9029.475 TND"
    )


def test_semester_omits_overlapping_dates_and_retains_warning():
    source = (
        "IIT — Frais > Génie civil\n\n15/03/2027, 15/04/2027.\n\n"
        "Paiement trimestriel : 1 700,000 TND (15/10/2026).\n\n"
        "Échéancier semestriel : 2 500,000 TND. Dates non confirmées."
    )
    result = excerpt("Dates des tranches semestrielles ?", source)
    assert "Dates non confirmées" in result and "2500 TND" in result
    assert "trimestriel" not in result and "15/" not in result
    assert not verified("Le 15 octobre 2026 [1].", {"1": result})


def test_price_and_date_must_match_cited_passage():
    evidence = {"1": "2500 EUR au 31/10/2026", "2": "2300 EUR au 30/04/2027"}
    assert verified("2 500 € le 31 octobre 2026 [1]. 2300 EUR [2].", evidence)
    assert not verified("2300 EUR [1].", evidence)
    assert not verified("2500 EUR [1]. Puis 750 EUR.", evidence)
