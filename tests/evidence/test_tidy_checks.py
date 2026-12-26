"""ONB-8: quando un valore proposto dal modello regge sulle celle che cita, e quando va guardato."""

from __future__ import annotations

import pytest

from backend.workspace_services.evidence.tidy_checks import canonical_date, canonical_number, check


def _cell(text: str, sheet: str = "Foglio1") -> dict:
    return {"text": text, "locator": {"sheet": sheet}}


@pytest.mark.parametrize(("value", "text", "sheet", "doubt"), [
    ("2026-09-07", "2026-09-07", "Foglio1", None),
    ("2026-09-07", "7/9/2026", "Foglio1", None),
    ("2026-09-07", "07.09.26 consegna", "Foglio1", None),
    ("2026-09-07", "7 settembre 2026", "Foglio1", None),
    ("2026-09-07", "7 sett.", "2026", None),
    ("2026-09-07", "lun 7", "settembre 2026", None),
    ("2026-09-07", "lun 7", "settembre", "date_completed"),
    ("2026-09-07", "7/9", "Foglio1", "date_completed"),
    ("2026-09-07", "2026-09-07", "Foglio1", None),
    ("2026-07-09", "2026-09-07", "Foglio1", "date_missing"),
    ("2026-09-07", "lun 7", "Foglio1", "date_completed"),
    ("2026-09-08", "lun 8", "settembre 2026", "weekday_mismatch"),
    ("2026-09-08", "Monday 8", "september 2026", "weekday_mismatch"),
    ("2026-09-09", "lun 7", "settembre 2026", "date_missing"),
    ("2026-09-07", "ordine 1207", "settembre 2026", "date_missing"),
    ("2026-09-07", "7/9/2025", "Foglio1", "date_completed"),
    # «mar» davanti a un numero e' martedi', non marzo: il 3 marzo 2026 lo e' davvero.
    ("2026-03-03", "mar 3", "marzo 2026", None),
    ("lun 7", "lun 7", "Foglio1", "not_a_date"),
    ("2026-02-30", "30/2/2026", "Foglio1", "not_a_date"),
])
def test_a_date_must_be_in_the_cell(value, text, sheet, doubt):
    checked = check(value, "date", [_cell(text, sheet)])
    assert (checked.value, checked.doubt) == (value, doubt)


@pytest.mark.parametrize(("value", "text", "kept", "doubt"), [
    ("2.5", "2.5", "2.5", None),
    ("2.50", "perse 2,5 ore", "2.5", None),
    ("1", "persa 1 ora", "1", None),
    ("1200", "1.200 pezzi", "1200", None),
    ("1.2", "1.200 pezzi", "1.2", None),
    ("1200.5", "1.200,50 euro", "1200.5", None),
    ("1200300", "1.200.300", "1200300", None),
    ("0.5", "mezz'ora", "0.5", "number_missing"),
    ("20", "ordine 2026", "20", "number_missing"),
    ("due", "due ore", "due", "not_a_number"),
    ("1e9", "1e9", "1e9", "not_a_number"),
    ("NaN", "NaN", "NaN", "not_a_number"),
])
def test_a_number_must_be_in_the_cell(value, text, kept, doubt):
    checked = check(value, "number", [_cell(text)])
    assert (checked.value, checked.doubt) == (kept, doubt)


@pytest.mark.parametrize(("value", "text", "kept", "doubt"), [
    ("rossi", "Rossi chiama", "Rossi", None),
    ("4501", "manca il disegno, ordine 4501", "4501", None),
    ("42", "ordine 1427", "42", "reworded"),
    ("manca  il disegno", "Rossi: manca\nil disegno", "manca\nil disegno", None),
    ("(a+)+$ [x]", "vedi (a+)+$ [x] qui", "(a+)+$ [x]", None),
    ("Il disegno non e' arrivato", "manca il disegno", "Il disegno non e' arrivato", "reworded"),
])
def test_a_text_is_the_one_of_the_cell(value, text, kept, doubt):
    checked = check(value, "text", [_cell(text)])
    assert (checked.value, checked.doubt) == (kept, doubt)


def test_any_of_the_cited_cells_can_hold_the_value():
    assert check("2026-09-07", "date", [_cell("Rossi"), _cell("7/9/2026")]).doubt is None


def test_the_one_form_of_a_number_and_of_a_date():
    assert [canonical_number(one) for one in ("0", "-0", "007", "3.10", "100", "1,5", "", "9" * 20)] == [
        "0", "0", "7", "3.1", "100", None, None, None]
    assert canonical_date("2026-02-29") is None and canonical_date("20260907") is None
    assert str(canonical_date(" 2028-02-29 ")) == "2028-02-29"
