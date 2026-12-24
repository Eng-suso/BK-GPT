"""Stesse fonti, stesso disegno: rigenerare, integrare e rileggere non aggiungono e non tolgono niente.

Nel processo del consulente ogni «Integra nel disegno» poteva far sparire i punti
integrati la volta prima, e la stessa intervista caricata due volte dava altre
corsie e altri passaggi. Qui ogni operazione si ripete e il risultato si confronta.
"""

from __future__ import annotations

import pytest

from backend.agents.conformance_audit import (
    AuditedFact,
    SourceAuditVerdict,
    flow_signature,
)
from backend.agents.process_synthesis import extract_plan_from_sources, repair_plan_from_audit
from backend.agents.verdicts import VerdictMemory
from backend.llm import LlmTask, OperationKind, operation
from backend.process_understanding import ProcessStep, ProcessUnderstanding, ProcessUnderstandingResult
from tests.conformance.test_evidence_canvas_conformance_e2e import (
    _bind_process_chat,
    _canvas_task_names,
    _no_live_model,  # noqa: F401 - fixture
    auditor,  # noqa: F401 - fixture
    empty_process,  # noqa: F401 - fixture
    esaote_state,  # noqa: F401 - fixture
    extractor,  # noqa: F401 - fixture
    generate_bpmn_draft,
    generate_verified_bpmn_draft,
    wd,
)


def _plan(scope: dict) -> ProcessUnderstanding:
    return ProcessUnderstanding.model_validate(wd.get_bpmn_review(scope["bpmn_model_id"])["process_understanding"])


def test_generating_again_gives_the_same_drawing(esaote_state, extractor, auditor):  # noqa: F811
    with _bind_process_chat(esaote_state["project_id"], esaote_state["process_id"]):
        drawings = [generate_verified_bpmn_draft(esaote_state["process_id"], auditor=auditor) for _ in range(3)]

    assert all(drawing.ok for drawing in drawings)
    assert drawings[0].xml == drawings[1].xml == drawings[2].xml


def test_integrating_twice_keeps_what_was_integrated_the_first_time(esaote_state, monkeypatch):  # noqa: F811
    """Due rilievi in due momenti diversi: dopo il secondo, nel disegno ci sono entrambi."""
    process_id = esaote_state["process_id"]
    quotes = {
        "Avvisare il reparto": "chiamo direttamente il fornitore e faccio consegnare",
        "Protocollare la richiesta": "verifico che ci sia l'autorizzazione del responsabile",
    }
    base = ProcessUnderstanding.model_validate({
        "title": "Acquisti", "actors": [{"id": "acquisti", "label": "Acquisti", "kind": "team"}],
        "steps": [{"id": "ordine", "label": "Creare l'ordine", "actor_ids": ["acquisti"],
                   "source_evidence": ["creo l'ordine e lo invio al fornitore"]}],
        "main_success_path": ["ordine"],
    })

    def extract(_title, text, *, with_quality_report=True):
        plan = base.model_copy(deep=True)
        for label, quote in quotes.items():
            if f"«{quote}»" in text:
                step = ProcessStep(id=label.split()[0].lower(), label=label, actor_ids=["acquisti"])
                plan.steps.append(step)
                plan.main_success_path.append(step.id)
        return ProcessUnderstandingResult(status="success", process=plan)

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", extract)

    def finding(label):
        def audit(request):
            quote = quotes[label]
            if quote not in request.source_text:
                return SourceAuditVerdict()
            return SourceAuditVerdict(missing_facts=[AuditedFact(
                kind="activity", diagram_change="new_activity", statement=label, quote=quote,
            )])
        return audit

    from backend.agents.conformance_audit import audit_process_conformance

    with _bind_process_chat(esaote_state["project_id"], process_id):
        assert generate_bpmn_draft(process_id).ok
        for label in quotes:
            report = audit_process_conformance(process_id, auditor=finding(label))
            assert repair_plan_from_audit(process_id, report).action == "synthesized"
        integrated = generate_bpmn_draft(process_id)
        assert set(quotes) <= set(_canvas_task_names(integrated.xml))

        # La stessa integrazione, ripetuta: ne' un passaggio in piu', ne' uno in meno.
        before = _plan(esaote_state)
        repair_plan_from_audit(process_id, report)
        assert _plan(esaote_state).integrated_notes == before.integrated_notes
        assert generate_bpmn_draft(process_id).xml == integrated.xml


def test_the_same_interview_loaded_twice_is_one_voice(monkeypatch):
    read = []

    def extract(_title, text, *, with_quality_report=True):
        voice = len(read)
        read.append(text)
        return ProcessUnderstandingResult(status="success", process=ProcessUnderstanding.model_validate({
            "title": "P2P", "actors": [{"id": f"attore_{voice}", "label": f"Attore {voice}", "kind": "role"}],
            "steps": [{"id": f"passo_{voice}", "label": f"Passo {voice}", "actor_ids": [f"attore_{voice}"]}],
        }))

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", extract)

    def source(name, text):
        return {"id": name, "name": name, "type": "Intervista", "participants": [], "summary": "", "content": text}

    with operation(OperationKind.PLAN_SYNTHESIS):
        once = extract_plan_from_sources("P2P", [source("Elena", "Apro la richiesta.")])
        read.clear()
        twice = extract_plan_from_sources("P2P", [
            source("Elena", "Apro la richiesta."), source("Elena (copia)", "Apro  la richiesta.\n"),
        ])
    assert len(read) == 1
    assert twice.process == once.process


def test_the_same_question_gets_the_same_answer_without_asking(esaote_state):  # noqa: F811
    answers = iter(["prima risposta", "un'altra risposta"])

    def ask():
        return SourceAuditVerdict(missing_facts=[
            AuditedFact(kind="activity", diagram_change="new_activity", statement=next(answers), quote="q")
        ])

    def recall(memory, question):
        with operation(OperationKind.PLAN_SYNTHESIS):
            return memory.recall(
                task=LlmTask.PLAN_STRUCTURE, about="prova", question=question, prompt_version="v1",
                schema=SourceAuditVerdict, ask=ask,
            )

    memory = VerdictMemory()
    question = {"processo": esaote_state["process_id"]}
    first = recall(memory, question)
    assert recall(memory, question) == first and memory.avoided == 1
    assert recall(memory, {**question, "altro": True}) != first and memory.avoided == 1


@pytest.mark.parametrize("times", [2, 5])
def test_saving_the_same_canvas_changes_no_element(esaote_state, extractor, auditor, times):  # noqa: F811
    with _bind_process_chat(esaote_state["project_id"], esaote_state["process_id"]):
        drawn = generate_verified_bpmn_draft(esaote_state["process_id"], auditor=auditor).xml
        saved = drawn
        for _ in range(times):
            saved = wd.update_bpmn_model(esaote_state["bpmn_model_id"], saved)["xml"]
    assert flow_signature(saved) == flow_signature(drawn)
    assert saved == drawn
