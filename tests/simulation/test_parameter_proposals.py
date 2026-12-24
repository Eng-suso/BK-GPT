"""La simulazione precompilata dalle interviste: cosa si propone, cosa si inserisce, cosa si lascia scegliere."""

import random
import secrets

import pytest

from backend.schemas.simulation import ScenarioTemplateResponse
from backend.settings import settings
from backend.simulation import parameter_proposals
from backend.simulation.claims import SourceClaim
from backend.simulation.parameter_proposals import ParameterReading, build, numbers_in, propose_parameters, working_minutes
from tests.simulation.test_simulation_claims import BPMN, _source_with_claims

STANDARD = {"id": "std", "name": "Standard", "periods": [{"from_day": "MONDAY", "to_day": "FRIDAY", "begin": "09:00", "end": "17:00"}]}
TEMPLATE = ScenarioTemplateResponse.model_validate({
    "tasks": [{"element_id": "T_check", "name": "Verifica fattura", "type": "task"}, {"element_id": "T_pay", "name": "Paga", "type": "task"}],
    "resources": [{"id": "role-buyer", "name": "Ufficio acquisti", "kind": "lane", "bpmn_id": "L1"}],
    "gateways": [{"element_id": "G1", "name": "Conforme?", "type": "exclusiveGateway", "branches": [
        {"flow_id": "F_yes", "flow_name": "Sì", "target_name": "Paga"}, {"flow_id": "F_no", "flow_name": "No", "target_name": "Verifica fattura"}]}],
    "standard_calendar": STANDARD,
})


def _claims(*texts: str, verified: bool = True) -> list[SourceClaim]:
    return [SourceClaim(id=i, statement=t, quote=t, quote_verified=verified, source_id="s1") for i, t in enumerate(texts, 1)]


def _value(kind, amount, unit, target=None, claim="C1", upper=None, basis="not_applicable"):
    return {"claim": claim, "kind": kind, "target": target, "amount": amount, "upper": upper, "unit": unit, "basis": basis}


def _build(claims, *values):
    return build(ParameterReading.model_validate({"values": list(values)}), TEMPLATE, claims)


@pytest.mark.parametrize(("text", "expected"), [
    ("circa 1.200 ordini", 1200), ("2,5 ore", 2.5), ("tre persone", 3), ("mezz'ora", 30), ("mezz'ora", 0.5),
    ("8 casi su 10", 80), ("otto su dieci", 80), ("la metà dei casi", 50),
])
def test_numbers_are_read_as_people_write_them(text, expected):
    assert expected in numbers_in(text)


def test_a_working_time_is_ready_and_keeps_its_source():
    [found] = _build(_claims("La verifica richiede 20 minuti."), _value("duration", 20, "minute", "A0", basis="work"))
    assert (found.kind, found.target_id, found.suggested) == ("duration", "T_check", 0)
    assert (found.alternatives[0].value, found.alternatives[0].claim.id, found.alternatives[0].reasons) == (20, 1, [])


@pytest.mark.parametrize(("basis", "reason"), [("limit", "limit"), ("elapsed", "elapsed"), ("not_applicable", "unclassified")])
def test_a_deadline_or_a_wait_never_becomes_a_duration_by_itself(basis, reason):
    [found] = _build(_claims("Si chiude entro 5 giorni."), _value("duration", 5, "day", "A0", basis=basis))
    assert found.suggested is None
    assert reason in found.alternatives[0].reasons


def test_a_working_time_wins_over_a_deadline_on_the_same_activity():
    [found] = _build(_claims("La verifica richiede 20 minuti.", "La verifica si chiude entro 5 giorni."),
                     _value("duration", 20, "minute", "A0", basis="work"), _value("duration", 5, "day", "A0", "C2", basis="limit"))
    assert [a.value for a in found.alternatives] == [20]
    assert found.suggested == 0


def test_a_day_is_a_working_day_of_the_scenario():
    [found] = _build(_claims("La verifica richiede un giorno."), _value("duration", 1, "day", "A0", basis="work"))
    assert (found.alternatives[0].value, found.alternatives[0].reasons) == (480, ["working_calendar"])


def test_a_monthly_volume_becomes_the_interval_between_two_arrivals():
    [found] = _build(_claims("Arrivano circa 200 ordini al mese."), _value("arrival_rate", 200, "month"))
    # 40 ore a settimana per 52 settimane, divise per 12 mesi e per 200 ordini.
    assert (found.kind, found.target_id) == ("arrival", None)
    assert found.alternatives[0].value == pytest.approx(2400 * 52 / 12 / 200, abs=1e-3)


def test_sources_that_disagree_are_shown_together_and_nothing_is_chosen():
    [found] = _build(_claims("La verifica richiede 20 minuti.", "Per la verifica servono 45 minuti."),
                     _value("duration", 20, "minute", "A0", basis="work"), _value("duration", 45, "minute", "A0", "C2", basis="work"))
    assert [a.value for a in found.alternatives] == [20, 45]
    assert found.suggested is None
    assert all("conflict" in a.reasons for a in found.alternatives)


def test_two_sources_that_agree_are_one_value():
    [found] = _build(_claims("20 minuti", "venti minuti"), _value("duration", 20, "minute", "A0", basis="work"),
                     _value("duration", 20, "minute", "A0", "C2", basis="work"))
    assert (len(found.alternatives), found.suggested) == (1, 0)


def test_a_range_uses_its_middle_and_says_so():
    [found] = _build(_claims("Da 20 a 30 minuti."), _value("duration", 20, "minute", "A0", upper=30, basis="work"))
    assert (found.alternatives[0].value, found.alternatives[0].reasons, found.suggested) == (25, ["range"], 0)


def test_the_missing_branch_is_what_is_left():
    found = _build(_claims("8 casi su 10 sono conformi."), _value("branch_share", 80, "percent", "B0"))
    assert [(p.target_id, p.parent_id, p.alternatives[0].value) for p in found] == [("F_yes", "G1", 80), ("F_no", "G1", 20)]
    assert found[1].alternatives[0].reasons == ["derived"]


def test_shares_that_do_not_add_up_are_left_to_the_consultant():
    found = _build(_claims("80% conformi", "40% non conformi"), _value("branch_share", 80, "percent", "B0"),
                   _value("branch_share", 40, "percent", "B1", "C2"))
    assert [p.suggested for p in found] == [None, None]


@pytest.mark.parametrize("value", [
    _value("duration", 25, "minute", "A0", basis="work"),        # numero che la fonte non dice
    _value("duration", 20, "hour", "A0", basis="work"),          # unita' che la fonte non dice
    _value("duration", 20, "minute", "A9", basis="work"),        # attivita' mai mostrata
    _value("duration", 20, "minute", "R0", basis="work"),        # un ruolo non ha una durata
    _value("duration", 20, "minute", "A0", "C9", basis="work"),  # affermazione mai mostrata
    _value("headcount", 20, "minute", "R0"),                      # venti minuti non sono venti persone
    _value("duration", 20, "minute", None, basis="work"),
    _value("duration", 20, "minute", "A0", upper=20, basis="work"),
])
def test_what_the_source_does_not_say_is_dropped(value):
    assert _build(_claims("La verifica richiede 20 minuti."), value) == []


def test_an_unverified_quote_is_flagged():
    [found] = _build(_claims("Ci lavorano tre persone.", verified=False), _value("headcount", 3, "person", "R0"))
    assert (found.target_id, found.alternatives[0].value, found.alternatives[0].reasons) == ("role-buyer", 3, ["unverified"])


def test_secret_random_readings_never_invent_a_value():
    """Seme segreto: valori a caso, veri o inventati. Passa solo cio' che la fonte dice, sull'elemento giusto."""
    seed = secrets.randbits(64)
    rng = random.Random(seed)
    for _ in range(300):
        written, unit = rng.randint(2, 900), rng.choice(["minute", "hour", "day", "week"])
        word = {"minute": "minuti", "hour": "ore", "day": "giorni", "week": "settimane"}[unit]
        said, target = rng.choice([written, written, rng.randint(901, 999)]), rng.randint(0, 3)
        basis = rng.choice(["work", "elapsed", "limit"])
        found = _build(_claims(f"Servono {written} {word}."), _value("duration", said, unit, f"A{target}", basis=basis))
        if said != written or target > 1:
            assert found == [], seed
            continue
        [proposal] = found
        assert proposal.alternatives[0].value == written * working_minutes(TEMPLATE.standard_calendar)[unit], seed
        assert (proposal.suggested == 0) == (basis == "work"), seed


# --- Senza modello, con un guasto, dall'API ------------------------------------------


@pytest.fixture(autouse=True)
def _empty_cache():
    parameter_proposals._cache.clear()
    yield
    parameter_proposals._cache.clear()


@pytest.fixture()
def fake_llm(monkeypatch):
    import backend.llm as llm

    calls: list[dict] = []
    answer: dict = {"values": []}

    def run(**kwargs):
        calls.append(kwargs)
        if "error" in answer:
            raise answer["error"]
        return ParameterReading.model_validate({"values": answer["values"]})

    monkeypatch.setattr(llm, "run", run)
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "delir_fake_llm", False)
    return calls, answer


def test_without_the_model_named_durations_wait_for_a_choice(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")
    found = propose_parameters("p", TEMPLATE, _claims("La verifica della fattura richiede 2 giorni."), {"s1": "intervista.docx"})
    assert found.method == "lexical"
    [proposal] = found.items
    assert (proposal.target_id, proposal.alternatives[0].value, proposal.suggested) == ("T_check", 960, None)


def test_a_model_failure_falls_back_to_the_names(fake_llm):
    _, answer = fake_llm
    answer["error"] = RuntimeError("rete")
    assert propose_parameters("p", TEMPLATE, _claims("Verifica fattura: 20 minuti."), {}).method == "lexical"


def test_only_claims_with_a_number_are_sent_and_reopening_is_free(fake_llm):
    calls, answer = fake_llm
    answer["values"] = [_value("duration", 20, "minute", "A0", basis="work")]
    claims = _claims("La verifica richiede 20 minuti.", "Il responsabile firma.")
    for _ in range(2):
        assert propose_parameters("p", TEMPLATE, claims, {}).items[0].suggested == 0
    assert len(calls) == 1
    assert "Il responsabile firma" not in calls[0]["messages"][1].content


def test_the_api_returns_values_with_their_quotes(api_client, new_bpmn_model, fake_llm):
    _, answer = fake_llm
    bpmn_model_id = new_bpmn_model()
    [claim_id] = _source_with_claims(bpmn_model_id, ["Arriva un ordine ogni 15 minuti."])
    answer["values"] = [_value("arrival_interval", 15, "minute", claim=f"C{claim_id}")]

    response = api_client.post(f"/v1/workspace/bpmn-models/{bpmn_model_id}/simulation-parameters", json={"current_bpmn_xml": BPMN})
    assert response.status_code == 200, response.text
    [proposal] = response.json()["proposals"]
    assert (proposal["kind"], proposal["suggested"], proposal["alternatives"][0]["value"]) == ("arrival", 0, 15)
    assert proposal["alternatives"][0]["source_name"] == "procedura-acquisti.pdf"


def test_another_process_never_sees_these_sources(api_client, new_bpmn_model, fake_llm):
    _source_with_claims(new_bpmn_model(), ["Arriva un ordine ogni 15 minuti."])
    response = api_client.post(f"/v1/workspace/bpmn-models/{new_bpmn_model()}/simulation-parameters", json={"current_bpmn_xml": BPMN})
    assert response.json()["proposals"] == []


def test_an_unknown_model_is_a_404(api_client):
    assert api_client.post("/v1/workspace/bpmn-models/none/simulation-parameters", json={}).status_code == 404
