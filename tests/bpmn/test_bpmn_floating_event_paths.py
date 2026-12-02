"""Un evento atteso a cui il flusso non arriva, con un passo, e' un event sub-process.

"Se il reparto mi chiede se e' arrivato, scrivo ad Acquisti": l'evento puo'
arrivare in qualunque momento e il lavoro che fa partire non interrompe quello
in corso (BPMN 2.0, 10.3.6). Ma solo quando nient'altro del piano arriva a
quell'evento o cita quel passo: altrimenti e' un ramo del flusso, e convertirlo
lascerebbe riferimenti rotti.
"""

from __future__ import annotations

from backend.bpmn.compiler import _floating_event_paths_as_event_subprocesses
from backend.process_understanding import (
    ProcessDecision,
    ProcessDecisionOutcome,
    ProcessEvent,
    ProcessFlowEdge,
    ProcessPath,
    ProcessStep,
    ProcessUnderstanding,
)


def _plan(**changes) -> ProcessUnderstanding:
    base = dict(
        title="Acquisti",
        steps=[
            ProcessStep(id="s1", label="Inviare richiesta ad Acquisti"),
            ProcessStep(id="s2", label="Chiedere aggiornamento ad Acquisti"),
        ],
        events=[ProcessEvent(id="e_ask", type="message", direction="catch", definition="message",
                             label="Il reparto chiede se e' arrivato")],
        sequence=["s1"],
        main_success_path=["s1"],
        alternative_paths=[ProcessPath(id="p_ask", label="Sollecito", trigger_or_condition="Il reparto chiede",
                                       sequence=["e_ask", "s2"])],
    )
    base.update(changes)
    return ProcessUnderstanding(**base)


def _converted(plan: ProcessUnderstanding) -> list[str]:
    return [step.id for step in _floating_event_paths_as_event_subprocesses(plan).steps if step.type == "event_subprocess"]


def test_a_floating_awaited_event_with_one_step_becomes_a_non_interrupting_event_sub_process():
    result = _floating_event_paths_as_event_subprocesses(_plan())
    handler = next(step for step in result.steps if step.id == "s2")
    assert handler.type == "event_subprocess"
    assert handler.event_trigger == "message"
    assert handler.interrupting is False
    assert "e_ask" not in {event.id for event in result.events}
    assert not result.alternative_paths


def test_a_path_the_flow_enters_stays_a_path_even_when_the_edge_carries_the_path_id():
    plan = _plan(flow_edges=[ProcessFlowEdge(id="f1", source_id="s1", target_id="e_ask", label="", path_id="p_ask")])
    assert _converted(plan) == []


def test_a_path_a_decision_reaches_stays_a_path():
    decision = ProcessDecision(id="d1", label="Risposta?", outcomes=["Arriva"],
                               outcome_details=[ProcessDecisionOutcome(id="o1", label="Arriva", target_ref="e_ask")])
    assert _converted(_plan(decisions=[decision])) == []


def test_an_event_the_main_flow_waits_for_is_not_moved():
    assert _converted(_plan(sequence=["s1", "e_ask"], main_success_path=["s1", "e_ask"])) == []


def test_a_path_with_more_work_or_an_end_stays_a_path():
    longer = _plan(
        steps=[*_plan().steps, ProcessStep(id="s3", label="Annotare la risposta")],
        alternative_paths=[ProcessPath(id="p_ask", label="Sollecito", trigger_or_condition="",
                                       sequence=["e_ask", "s2", "s3"])],
    )
    ending = _plan(alternative_paths=[ProcessPath(id="p_ask", label="Sollecito", trigger_or_condition="",
                                                  sequence=["e_ask", "s2"], ends_at="end_x")])
    assert _converted(longer) == []
    assert _converted(ending) == []
