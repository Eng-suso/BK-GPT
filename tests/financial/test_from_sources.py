"""Le inefficienze lette nelle fonti: il modello indica, il codice verifica e converte."""

from __future__ import annotations

import pytest

from backend.financial.from_sources import SourcesReading, build, chosen
from backend.financial.impact import Amount
from backend.simulation.claims import SourceClaim

ACTIVITIES = ["Registra fattura", "Approva ordine"]


def _claims(*texts: str) -> list[SourceClaim]:
    return [SourceClaim(id=i, statement=text, quote=text, quote_verified=True, source_id=f"s{i}") for i, text in enumerate(texts, 1)]


def _v(measure, amount, unit, per=None, claim="C1", upper=None):
    return {"claim": claim, "measure": measure, "amount": amount, "upper": upper, "unit": unit, "per": per}


def _build(claims, *values, volume=None, known=None, evidence="C1", activity="A0"):
    reading = SourcesReading.model_validate({
        "items": [{"name": "Rilavorazione", "kind": "repeated", "evidence": evidence, "activity": activity, "values": list(values)}],
        "volume": volume,
    })
    return build(reading, ACTIVITIES, claims, {"s1": "Intervista.txt", "s2": "Procedura.pdf"}, known_cases=known)


def test_the_numbers_of_an_interview_become_yearly_values_with_their_quote():
    claims = _claims("Circa 20 al giorno tornano indietro e ci vogliono 15 minuti")
    [item] = _build(claims, _v("episodes", 20, "episode", "day"), _v("work", 15, "minute")).items
    assert (item.occurrences.value, item.work_minutes.value) == (20 * 260, 15)
    assert (item.activity, item.source, item.occurrences.origin) == ("Registra fattura", "sources", "declared")
    assert (item.occurrences.source, item.occurrences.quote) == ("Intervista.txt", claims[0].quote)
    # Nessuno ha detto quanto costa un'ora: resta da chiedere.
    assert item.hourly_cost is None and item.reduction is None


@pytest.mark.parametrize("value", [
    _v("episodes", 30, "episode", "day"),  # numero che la fonte non dice
    _v("episodes", 20, "episode", "week"),  # periodo che la fonte non dice
    _v("work", 20, "minute"),  # unita' che la fonte non dice
    _v("work", 20, "euro"),  # unita' che non misura il lavoro
    _v("episodes", 20, "episode"),  # senza periodo
    _v("episodes", 20, "episode", "day", claim="C9"),  # affermazione inventata
])
def test_a_value_the_source_does_not_say_is_dropped_and_the_item_stays(value):
    [item] = _build(_claims("Circa 20 al giorno tornano indietro"), value).items
    assert (item.occurrences, item.work_minutes) == (None, None)


def test_an_invented_evidence_or_activity_does_not_enter():
    claims = _claims("Le fatture tornano indietro")
    assert _build(claims, evidence="C7").items == []
    assert _build(claims, activity="A12").items[0].activity == ""


def test_a_share_needs_to_know_how_many_cases_there_are():
    claims = _claims("Il 15% delle fatture è sbagliato", "Gestiamo 600 fatture al mese")
    share = _v("share", 15, "percent")
    alone = _build(claims, share)
    assert (alone.items[0].occurrences, alone.shares_without_cases) == (None, 1)
    told = _build(claims, share, volume={"claim": "C2", "amount": 600, "upper": None, "per": "month"})
    assert (told.yearly_cases.value, told.items[0].occurrences.value) == (7200, 1080)
    known = _build(claims, share, known=Amount(value=1000, low=800, high=1000))
    assert (known.items[0].occurrences.value, known.items[0].occurrences.low) == (150, 120)


def test_a_total_of_hours_in_a_period_keeps_its_period():
    [item] = _build(_claims("Perdiamo 10 ore a settimana a ricopiare"), _v("work_total", 10, "hour", "week")).items
    assert item.occurrences.value * item.work_minutes.value / 60 == pytest.approx(520)


def test_a_total_and_its_episodes_are_not_added_up():
    claims = _claims("20 al giorno, 15 minuti l'una: 25 ore a settimana")
    [item] = _build(claims, _v("episodes", 20, "episode", "day"), _v("work", 15, "minute"), _v("work_total", 25, "hour", "week")).items
    assert (item.occurrences.value, item.work_minutes.value) == (5200, 15)


def test_two_sources_that_disagree_become_a_range():
    claims = _claims("Ci vogliono 10 minuti", "Ci vogliono 30 minuti")
    [item] = _build(claims, _v("work", 10, "minute"), _v("work", 30, "minute", claim="C2")).items
    assert (item.work_minutes.low, item.work_minutes.value, item.work_minutes.high) == (10, 20, 30)
    assert item.work_minutes.source == "Intervista.txt · Procedura.pdf"


def test_a_range_in_the_source_stays_a_range():
    [item] = _build(_claims("Da 20 a 30 minuti ogni volta"), _v("work", 20, "minute", upper=30)).items
    assert (item.work_minutes.low, item.work_minutes.value, item.work_minutes.high) == (20, 25, 30)


def test_a_wait_is_kept_apart_from_work():
    [item] = _build(_claims("Resta fermo 3 giorni"), _v("wait", 3, "day")).items
    assert (item.wait_hours.value, item.work_minutes) == (72, None)


def test_when_claims_are_too_many_the_ones_with_numbers_stay():
    claims = [SourceClaim(id=i, statement="Il 5% torna" if i == 200 else "Torna", quote="", quote_verified=True, source_id="s1") for i in range(1, 201)]
    kept = chosen(claims)
    assert len(kept) == 160 and kept[-1].id == 200
