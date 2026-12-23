"""Una risposta data nella review entra nel piano, e quando sposta un pezzo lo ridisegna.

Il 2026-12-23 il consulente aveva risposto e il piano era rimasto quello di prima:
le decisioni erano registrate e non cambiavano niente di cio' che si legge.
"""

from __future__ import annotations

import uuid

import pytest

from backend.settings import settings

if not settings.workspace_database_url:
    pytest.skip("serve WORKSPACE_DATABASE_URL", allow_module_level=True)

from backend import workspace_database as wd  # noqa: E402
from backend.agents.process_synthesis import extract_plan_from_sources  # noqa: E402
from backend.process_understanding import (  # noqa: E402
    ProcessUnderstanding,
    ProcessUnderstandingResult,
    ProcessUnknown,
    render_process_review,
)
from backend.security import reset_current_tenant_id, set_current_tenant_id  # noqa: E402
from tests.plan.four_sources import PARTIAL_PLANS, PROCESS_NAME, verdict  # noqa: E402

ORDER_TO_INVOICE = ("Emettere l'ordine nel gestionale", "Fattura ricevuta")
URGENT = "Chi puo' autorizzare un acquisto urgente fuori catalogo?"


@pytest.fixture()
def plan(monkeypatch) -> ProcessUnderstanding:
    """Il piano da quattro fonti in cui nessuna dice dove si innesta la fattura."""
    monkeypatch.setattr(settings, "openai_api_key", None)

    def _fake(title: str, source_text: str, *, with_quality_report: bool = True):
        marker = next(marker for marker in PARTIAL_PLANS if marker in source_text)
        return ProcessUnderstandingResult(status="success", process=PARTIAL_PLANS[marker]())

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _fake)
    sources = [{"id": marker, "name": marker, "content": marker} for marker in PARTIAL_PLANS]
    process = extract_plan_from_sources(PROCESS_NAME, sources, unifier=lambda _: verdict(handoffs=False)).process
    process.unknowns.append(
        ProcessUnknown(question=URGENT, affects="approvazioni", grounded_in="La buyer racconta l'urgenza fuori catalogo.")
    )
    return process


@pytest.fixture()
def review(plan):
    token = set_current_tenant_id(f"t-answers-{uuid.uuid4().hex[:8]}")
    try:
        client = wd.create_client(name=f"Cliente {uuid.uuid4().hex[:6]}")
        project = wd.create_project(client_id=client["id"], name="Acquisti")
        process = wd.create_process(project_id=project["id"], name=PROCESS_NAME)
        yield wd.prepare_bpmn_review(
            bpmn_model_id=process["bpmn_model_id"],
            process_description="Quattro interviste. La buyer racconta l'urgenza.",
            process_understanding=plan.model_dump(mode="json"),
        )
    finally:
        reset_current_tenant_id(token)


def _arrows(review: dict) -> set[tuple[str, str]]:
    model = review["bpmn_semantic_model"]
    names = {node["id"]: node["name"] for node in model["flowNodes"]}
    return {(names[flow["sourceRef"]], names[flow["targetRef"]]) for flow in model["sequenceFlows"]}


def _invoice_question(review: dict) -> dict:
    return next(item for item in review["open_questions"] if "Fattura ricevuta" in item["question"])


def _answer_where_the_invoice_goes(review: dict) -> dict:
    question = _invoice_question(review)
    after = next(option["label"] for option in question["options"] if "Ordine inviato" in option["label"])
    return wd.answer_bpmn_review_question(review["bpmn_model_id"], question=question["question"], answer=after)


def test_the_answer_redraws_the_process(review):
    assert ORDER_TO_INVOICE not in _arrows(review)

    answered = _answer_where_the_invoice_goes(review)

    assert ORDER_TO_INVOICE in _arrows(answered)
    assert answered["version"] == review["version"] + 1
    assert _invoice_question(answered)["answer"]


def test_the_link_survives_a_new_reading_of_the_sources(review, plan):
    _answer_where_the_invoice_goes(review)

    rebuilt = wd.prepare_bpmn_review(
        bpmn_model_id=review["bpmn_model_id"],
        process_description=review["source_text"],
        process_understanding=plan.model_dump(mode="json"),
    )

    assert ORDER_TO_INVOICE in _arrows(rebuilt)


def test_an_answer_in_free_words_is_written_in_the_plan_as_a_decision(review):
    answered = wd.answer_bpmn_review_question(
        review["bpmn_model_id"], question=URGENT, answer="La buyer, con approvazione"
    )

    assert _arrows(answered) == _arrows(review), "un testo libero non si interpreta"
    decided = answered["bpmn_brief"].split("Cosa hai deciso:")[1].split("Cosa mi serve sapere da te:")
    assert "La buyer, con approvazione" in decided[0]
    assert URGENT not in decided[1]
    # Il documento resta quello che il piano strutturato produce.
    plan = ProcessUnderstanding.model_validate(answered["process_understanding"])
    assert answered["bpmn_brief"] == render_process_review(plan)


def test_a_document_corrected_by_hand_is_not_rewritten_by_an_answer(review):
    wd.update_bpmn_review_brief(review["bpmn_model_id"], "Testo del consulente")

    answered = wd.answer_bpmn_review_question(review["bpmn_model_id"], question=URGENT, answer="La buyer")

    assert answered["bpmn_brief"] == "Testo del consulente"


def test_only_a_recorded_answer_counts_as_a_decision(review, plan):
    invented = plan.model_copy(deep=True)
    invented.unknowns[-1].answer = "Risposta scritta dal modello"

    rebuilt = wd.prepare_bpmn_review(
        bpmn_model_id=review["bpmn_model_id"],
        process_description=review["source_text"],
        process_understanding=invented.model_dump(mode="json"),
    )

    assert "Risposta scritta dal modello" not in rebuilt["bpmn_brief"]


def test_every_option_still_offered_after_an_answer_changes_the_drawing(review, plan):
    answered = _answer_where_the_invoice_goes(review)
    request = next(item for item in answered["open_questions"] if "Esigenza" in item["question"])
    labels = [option["label"] for option in request["options"]]

    assert "Viene dopo «Ordine inviato»" not in labels, "quella fine non c'e' piu'"
    assert "Viene dopo «Fattura in pagamento»" in labels

    linked = wd.answer_bpmn_review_question(
        review["bpmn_model_id"], question=request["question"], answer="Viene dopo «Fattura in pagamento»"
    )
    expected = ("Registrare la fattura", "Esigenza del reparto")
    assert expected in _arrows(linked)

    # La domanda sul reparto viene prima nel piano, ma vale solo dopo l'altra.
    rebuilt = wd.prepare_bpmn_review(
        bpmn_model_id=review["bpmn_model_id"],
        process_description=review["source_text"],
        process_understanding=plan.model_dump(mode="json"),
    )
    assert expected in _arrows(rebuilt)
