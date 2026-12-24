"""Le schede esperte: ogni controllo ha una fonte, e nessuna chat le usa prima che una persona le abbia rilette."""

import pytest

from backend.frameworks import expertise
from backend.toolsets.frameworks import look_up_standard_processes


@pytest.fixture
def reviewed(monkeypatch):
    cards = tuple(card.model_copy(update={"reviewed_by": "prova"}) for card in expertise.all_cards())
    monkeypatch.setattr(expertise, "all_cards", lambda: cards)
    return cards


def test_the_purchasing_card_covers_the_six_processes_in_order():
    card = next(card for card in expertise.all_cards() if card.id == "acquisti")
    assert [process.name for process in card.processes] == [
        "Richiesta e approvazione", "Ordine e conferma fornitore", "Ricevimento e registrazione merce",
        "Controllo qualità e accettazione", "Acquisizione e controllo fattura", "Proposta e autorizzazione pagamento",
    ]
    assert all(p.controls and p.exceptions and p.indicators for p in card.processes)


def test_a_card_nobody_has_reviewed_stays_out_of_the_chat(monkeypatch):
    cards = tuple(card.model_copy(update={"reviewed_by": None}) for card in expertise.all_cards())
    monkeypatch.setattr(expertise, "all_cards", lambda: cards)
    assert "No expert view" in look_up_standard_processes.invoke({"area": "acquisti"})


def test_a_reviewed_card_answers_without_showing_its_sources(reviewed):
    answer = look_up_standard_processes.invoke({"area": "ciclo acquisti e fornitori"})
    assert "Chi prepara il pagamento non lo autorizza" in answer
    assert "Domande da fare" in answer
    assert not any(word in answer for word in ("Washington", "Georgia", "BPI", "http", "da confermare", "[WA]"))


@pytest.mark.parametrize("area", ["marketing", "pagamento stipendi", "fatture ai clienti", "ordini di vendita", "magazzino"])
def test_an_area_we_do_not_know_is_said_not_invented(reviewed, area):
    assert "No expert view" in look_up_standard_processes.invoke({"area": area})


def test_a_control_without_a_declared_source_is_refused():
    card = expertise.all_cards()[0].model_dump()
    card["processes"][0]["controls"][0]["basis"] = "sentito dire"
    with pytest.raises(ValueError, match="fonti non dichiarate"):
        expertise.ExpertCard.model_validate(card)
