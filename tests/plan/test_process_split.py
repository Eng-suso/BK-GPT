"""DeliR propone processi separati quando il lavoro cambia unita', non quando e' soltanto lungo."""

import json
from pathlib import Path

from backend.agents.process_split import propose_split
from backend.process_understanding import (
    ProcessActor,
    ProcessFlowEdge,
    ProcessPhase,
    ProcessStep,
    ProcessStructure,
    ProcessUnderstanding,
)

LIVE = Path(__file__).resolve().parents[1] / "fixtures" / "live_plans" / "ciclo_passivo_dieci_interviste.plan.json"


def _plan(owners: list[str], steps_each: int = 4, kinds: dict[str, str] | None = None) -> ProcessUnderstanding:
    """Una fase per ogni voce di `owners`, svolta da quell'unita'; il lavoro va dalla prima all'ultima."""
    names = list(dict.fromkeys(owners))
    steps = [
        ProcessStep(id=f"s{phase}_{n}", label=f"Passaggio {phase}.{n}", actor_ids=[owner])
        for phase, owner in enumerate(owners) for n in range(steps_each)
    ]
    ids = [step.id for step in steps]
    return ProcessUnderstanding(
        title="Prova", unknowns=[], steps=steps,
        actors=[ProcessActor(id=name, label=name.title(), kind=(kinds or {}).get(name, "role")) for name in names],
        flow_edges=[ProcessFlowEdge(id=f"e{i}", source_id=a, target_id=b, label="") for i, (a, b) in enumerate(zip(ids, ids[1:], strict=False))],
        structure=ProcessStructure(phases=[
            ProcessPhase(id=f"f{phase}", label=f"Fase {phase}", step_ids=[s for s in ids if s.startswith(f"s{phase}_")])
            for phase in range(len(owners))
        ]),
    )


def test_ten_real_interviews_become_six_connected_processes():
    plan = ProcessUnderstanding.model_validate(json.loads(LIVE.read_text()))
    proposal = propose_split(plan)
    assert proposal.recommended == "separate"
    assert [process.unit for process in proposal.processes] == [
        "Richiedenti e funzioni operative", "Ufficio Acquisti", "Magazzino e logistica in ingresso",
        "Funzioni tecniche e Qualità", "Amministrazione e contabilità fornitori", "Tesoreria e autorizzatori dei pagamenti",
    ]
    # Nessun passaggio perso o contato due volte.
    placed = [step for process in proposal.processes for step in process.step_ids]
    assert sorted(placed) == sorted(step for phase in plan.structure.phases for step in phase.step_ids)
    onward = {(h.from_id, h.to_id) for h in proposal.handoffs if not h.returns}
    assert all((a.id, b.id) in onward for a, b in zip(proposal.processes, proposal.processes[1:], strict=False))
    assert propose_split(plan) == proposal


def test_a_long_process_inside_one_unit_stays_one():
    assert propose_split(_plan(["acquisti"] * 6, steps_each=20)).recommended == "single"


def test_a_process_without_phases_stays_one():
    plan = _plan(["acquisti", "magazzino"])
    plan.structure = None
    assert propose_split(plan).recommended == "single"


def test_a_system_or_a_supplier_is_not_a_unit_to_split_on():
    plan = _plan(["acquisti", "sap", "fornitore", "acquisti"], kinds={"sap": "system", "fornitore": "external_party"})
    assert propose_split(plan).recommended == "single"


def test_a_return_is_told_apart_from_a_handoff():
    plan = _plan(["acquisti", "magazzino"])
    plan.flow_edges.append(ProcessFlowEdge(id="back", source_id="s1_1", target_id="s0_0", label="Merce difforme"))
    assert [(h.from_id, h.to_id, h.returns) for h in propose_split(plan).handoffs] == [("f0", "f1", False), ("f1", "f0", True)]
