"""KD-M3: i due conti che dicono dove si perde il processo, su un caso fatto a mano."""

from __future__ import annotations

from itertools import pairwise

import pytest

from backend.agents.plan_provenance import verify_plan_provenance
from backend.behaviour.described import described
from backend.eventlog.discovery import Block
from backend.process_understanding import ProcessFlowEdge, ProcessLoop, ProcessStep, ProcessUnderstanding, StepAction
from scripts.benchmark_kdb import main
from tests.evals.kdb.baselines import BASES, ENGINES, MILESTONES
from tests.evals.kdb.diagnosis import evidence_kept, lost_activities, order_kept, proven_after, recognised, told_after
from tests.evals.kdb.engines import ACTIONS, CURRENT, EXPERIMENTS, Told, mined, structure
from tests.evals.kdb.reading import read_model

TEXT = "The clerk checks the invoice and stamps the folder. Then the manager pays the supplier. The archive closes the case."
NAMES = {"a": "Check invoice", "b": "Stamp folder", "c": "Pay supplier", "d": "Close case", "e": "Weigh parcel"}


def _reference():
    order = list(NAMES)
    tasks = "".join(f'<task id="{key}" name="{name}"/>' for key, name in NAMES.items())
    flows = "".join(f'<sequenceFlow id="f{a}" sourceRef="{a}" targetRef="{b}"/>' for a, b in pairwise(order))
    return read_model(f'<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="P">{tasks}{flows}</process></definitions>')


def _plan(*arrows: tuple[str, str]) -> ProcessUnderstanding:
    return ProcessUnderstanding(
        title="Fatture",
        steps=[
            ProcessStep(id="s1", label="Controllare la fattura", source_evidence=["The clerk checks the invoice and stamps the folder"]),
            ProcessStep(id="s2", label="Pagare il fornitore", source_evidence=["Then the manager pays the supplier"]),
        ],
        flow_edges=[ProcessFlowEdge(id=f"f{n}", source_id=a, target_id=b, label="") for n, (a, b) in enumerate(arrows)],
    )


GLOSSARY = {"Controllare la fattura": "Check the invoice", "Pagare il fornitore": "Pay the supplier"}
SOURCES = [{"id": "t", "name": "t", "content": TEXT}]


def test_un_attivita_unita_non_e_un_attivita_mai_letta() -> None:
    plan, reference = _plan(), _reference()
    found = recognised(plan, reference, GLOSSARY)
    assert found == {"s1": "a", "s2": "c"}
    assert lost_activities(plan, reference, found, [TEXT]) == {
        "reference": 5, "recognised": 2, "merged": 1, "unread": 1, "other_words": 1,
    }


def test_l_ordine_detto_si_confronta_con_quello_vero() -> None:
    reference = _reference()
    for arrows, verdict in (((("s1", "s2"),), "right"), ((("s2", "s1"),), "reversed"), ((), "silent")):
        plan = _plan(*arrows)
        assert order_kept(proven_after(plan, SOURCES), reference, recognised(plan, reference, GLOSSARY)) == {verdict: 1}


def test_il_prodotto_di_oggi_disegna_il_piano_senza_cambiarlo() -> None:
    plan = _plan(("s1", "s2"))
    assert structure(plan, CURRENT) is plan


def test_le_azioni_si_disegnano_una_per_una_dove_stava_l_attivita() -> None:
    plan = _plan(("s1", "s2"), ("s2", "s1"))
    plan.main_success_path = ["s1", "s2"]
    plan.steps[0].actions = [StepAction(label="Controllare la fattura"), StepAction(label="Timbrare la cartella")]
    drawn = structure(plan, ACTIONS)
    assert [step.label for step in drawn.steps] == ["Controllare la fattura", "Timbrare la cartella", "Pagare il fornitore"]
    assert {(edge.source_id, edge.target_id) for edge in drawn.flow_edges} == {("s1", "s1__2"), ("s1__2", "s2"), ("s2", "s1")}
    assert drawn.main_success_path == ["s1", "s1__2", "s2"]
    assert structure(_plan(("s1", "s2")), ACTIONS) == _plan(("s1", "s2"))


def test_due_ordini_opposti_senza_un_giro_non_ne_dicono_nessuno() -> None:
    plan, reference = _plan(("s1", "s2"), ("s2", "s1")), _reference()
    assert order_kept(proven_after(plan, SOURCES), reference, recognised(plan, reference, GLOSSARY)) == {"silent": 1}


def test_dentro_un_giro_vale_il_cammino_senza_il_ritorno() -> None:
    plan, reference = _plan(("s1", "s2"), ("s2", "s1")), _reference()
    plan.loops = [ProcessLoop(id="l", label="Si rifa'", repeated_steps=["s1", "s2"])]
    plan.main_success_path = ["s1", "s2"]
    assert order_kept(proven_after(plan, SOURCES), reference, recognised(plan, reference, GLOSSARY)) == {"right": 1}


def test_un_passo_non_abbinato_puo_essere_l_attivita_stessa_con_altre_parole() -> None:
    plan = _plan()
    plan.steps.append(ProcessStep(id="s3", label="Timbrare", source_evidence=["stamps the folder"]))
    reference = _reference()
    lost = lost_activities(plan, reference, {"s1": "a", "s2": "c"}, [TEXT])
    assert (lost["unpaired"], lost["merged"]) == (1, 0)


def test_mettere_in_fila_cio_che_e_parallelo_e_inventare() -> None:
    xml = "".join(f'<task id="{key}" name="{NAMES[key]}"/>' for key in "ac")
    parallel = read_model(f'<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"><process id="P">{xml}</process></definitions>')
    plan, found = _plan(), {"s1": "a", "s2": "c"}
    assert order_kept(told_after(plan), parallel, found) == {"invented": 1}
    assert order_kept(proven_after(plan, SOURCES), parallel, found) == {"left_open": 1}


def test_una_milestone_chiusa_non_si_riscrive() -> None:
    with pytest.raises(SystemExit):
        main(["baselines", "--engine", "KD-M4"])
    assert not set(MILESTONES) & set(ENGINES) and MILESTONES[-1] in BASES


def _three() -> ProcessUnderstanding:
    plan = _plan(("s1", "s2"), ("s2", "s3"))
    last = ProcessStep(id="s3", label="Archiviare", source_evidence=["The archive closes the case."])
    return plan.model_copy(update={"steps": [*plan.steps, last], "main_success_path": ["s1", "s2", "s3"]})


def _steps(kind: str, *names: str) -> Block:
    return Block(kind, 1, children=tuple(Block("step", 1, name) for name in names))


@pytest.mark.parametrize(("block", "counted"), [
    (_steps("sequence", "s1", "s2", "s3"), {"kept": 2}),
    (_steps("sequence", "s1", "s3", "s2"), {"kept": 1, "broken": 1}),
    (_steps("parallel", "s1", "s2", "s3"), {"broken": 2}),
    (_steps("flow", "s1", "s2", "s3"), {"unread": 2}),
    (_steps("sequence", "s1", "s2"), {"kept": 1, "lost": 1}),
])
def test_a_structure_keeps_or_denies_what_was_told(block, counted):
    plan = _three()
    assert evidence_kept(block, described(plan, [], verify_plan_provenance(plan, []))) == counted


@pytest.mark.parametrize("engine", EXPERIMENTS)
def test_every_experiment_draws_the_plan_with_its_words(engine):
    plan = _three()
    assert mined(Told(plan), engine).steps() >= {"s1", "s2", "s3"}
    assert {step.label for step in structure(plan, engine).steps} == {step.label for step in plan.steps}


def test_a_told_round_is_kept_when_a_loop_holds_it():
    plan = _three()
    plan = plan.model_copy(update={"flow_edges": [*plan.flow_edges, ProcessFlowEdge(id="back", source_id="s3", target_id="s2", label="", condition="se non va")]})
    behaviour = described(plan, [], verify_plan_provenance(plan, []))
    body = Block("loop", 1, children=(_steps("sequence", "s2", "s3"), Block("nothing", 1)))
    first = Block("step", 1, "s1")
    assert evidence_kept(Block("sequence", 1, children=(first, body)), behaviour) == {"kept": 3}
    assert evidence_kept(_steps("sequence", "s1", "s2", "s3"), behaviour) == {"kept": 2, "broken": 1}
