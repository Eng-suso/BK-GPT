"""Un diario aziendale tenuto male, sette fogli e un CSV: che cosa si legge, e quali errori il controllo ferma."""

from __future__ import annotations

import datetime as dt
from collections import Counter
from decimal import Decimal
from typing import Any

import pytest

from backend.llm import OperationKind, operation
from backend.security import acting_as
from backend.workspace_services.evidence.tidy import TidyResult, tidy_sheet
from backend.workspace_services.evidence.tidy_checks import check
from backend.workspace_services.source_ingestion import parse_source_file
from tests.evidence.messy_diary import CSV_FACTS, FACTS, MESSY_CSV, Fact, messy_workbook
from tests.live_llm import live, needs_live, use_test_llm

FILES = {"diario.xlsx": (messy_workbook(), FACTS), "diario.csv": (MESSY_CSV, CSV_FACTS)}
#: Le ore scritte a parole («un'ora e mezza») non si ritrovano come numero: vanno guardate, ed e' giusto cosi'.
IN_WORDS = {"'marzo 2026'!B8", "R6"}


def _segments(name: str) -> list[dict[str, Any]]:
    evidence = parse_source_file(name, FILES[name][0], None).evidence
    assert evidence is not None
    return [
        {"ordinal": n, "ref": one.anchor.ref, "locator": one.anchor.locator, "text": one.text, "attributes": one.attributes}
        for n, one in enumerate(evidence.segments)
    ]


@pytest.mark.parametrize("name", FILES)
def test_ogni_annotazione_si_legge_dalla_sua_cella(name: str) -> None:
    text = {one["ref"]: one["text"] for one in _segments(name)}
    assert [fact.ref for fact in FILES[name][1] if fact.word not in text.get(fact.ref, "")] == []


def test_sette_fogli_con_colore_e_commento() -> None:
    segments = _segments("diario.xlsx")
    assert len({one["locator"]["sheet"] for one in segments}) == 7
    assert any("scheda colore vecchia" in one["text"] for one in segments)
    assert any(one["ref"] == "'marzo 2026'!C4" and one["attributes"] for one in segments)


def _cells(name: str, fact: Fact) -> list[dict[str, Any]]:
    """La cella del fatto e quelle della sua riga."""
    segments = _segments(name)
    at = next(one["locator"] for one in segments if one["ref"] == fact.ref)
    return [one for one in segments if (one["locator"].get("sheet"), one["locator"]["row"]) == (at.get("sheet"), at["row"])]


@pytest.mark.parametrize(("name", "fact"), [(name, one) for name, (_, facts) in FILES.items() for one in facts if one.hours])
def test_le_ore_giuste_passano_e_quelle_sbagliate_si_segnalano(name: str, fact: Fact) -> None:
    cells = _cells(name, fact)
    assert check(fact.hours, "number", cells).doubt == ("number_missing" if fact.ref in IN_WORDS else None)
    assert check(str(Decimal(fact.hours) + 11), "number", cells).doubt == "number_missing"


@pytest.mark.parametrize(("ref", "hours"), [("'marzo 2026'!B8", "4"), ("'marzo 2026'!B8", "3"), ("apr!B4", "3"), ("maggio!A3", "26")])
def test_un_pezzo_di_data_non_conferma_una_quantita(ref: str, hours: str) -> None:
    assert check(hours, "number", _cells("diario.xlsx", Fact(ref, ""))).doubt == "number_missing"


@pytest.mark.parametrize(("ref", "hours"), [("R2", "3"), ("R4", "3")])
def test_il_numero_della_colonna_non_conferma_una_quantita(ref: str, hours: str) -> None:
    assert check(hours, "number", _cells("diario.csv", Fact(ref, ""))).doubt == "number_missing"


@pytest.mark.parametrize(("name", "fact"), [(name, one) for name, (_, facts) in FILES.items() for one in facts if one.day])
def test_una_data_di_un_altro_giorno_si_segnala(name: str, fact: Fact) -> None:
    wrong = dt.date.fromisoformat(fact.day) + dt.timedelta(days=17)
    assert check(wrong.isoformat(), "date", _cells(name, fact)).doubt is not None


def _score(name: str, result: TidyResult) -> tuple[Counter[str], list[str]]:
    """Per ogni fatto: giusto, segnalato, non riportato (ma elencato) o sbagliato senza che nessuno lo dica."""
    kinds = {one.key: one.kind for one in result.columns}
    score: Counter[str] = Counter()
    silent = []
    for fact in FILES[name][1]:
        rows = [row for row in result.rows if any(fact.ref in refs for refs in row.cells.values())]
        values = [(value, kinds[key]) for row in rows for key, value in row.values.items()]
        text = " ".join(value for value, _ in values).lower()
        missing = [
            what for what, found in (
                ("parola", fact.word.lower() in text), ("ordine", not fact.order or (fact.order, "text") in values), ("chi", fact.who.lower() in text),
                ("data", not fact.day or (fact.day, "date") in values), ("ore", not fact.hours or (fact.hours, "number") in values),
            ) if not found
        ]
        if not rows:
            outcome = "elencato" if fact.ref in result.unplaced else "perso"
        elif not missing:
            outcome = "giusto"
        else:
            outcome = "segnalato" if any(row.doubts for row in rows) else "sbagliato"
        score[outcome] += 1
        if outcome in {"perso", "sbagliato"}:
            silent.append(f"{fact.ref}: {missing}")
    return score, silent


@live
@needs_live
@pytest.mark.parametrize("name", FILES)
def test_col_modello_vero_quattro_fatti_su_cinque_sono_giusti(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    use_test_llm(monkeypatch)
    with acting_as("diario-confuso"), operation(OperationKind.SOURCE_TIDY, tenant_id="diario-confuso"):
        result = tidy_sheet(_segments(name), source_name=name)
    score, silent = _score(name, result)
    assert score["giusto"] >= 0.8 * score.total(), (score, silent)
    assert score["perso"] == 0, silent
