"""La domanda al consulente su un processo grande: uno solo o piu' processi, e con quale dettaglio.

La proposta e il taglio si calcolano sul piano gia' letto, senza chiamare il modello: la stessa
domanda ha sempre la stessa risposta. Decide il consulente, e puo' cambiare idea.
"""

from __future__ import annotations

import hashlib
import json

from backend import workspace_database
from backend.agents.plan_provenance import verify_plan_provenance
from backend.agents.process_split import leading_units, propose_split
from backend.bpmn import build_bpmn_semantic_model, semantic_model_to_bpmn_xml
from backend.bpmn.canvas_layout import apply_enterprise_layout
from backend.bpmn.parts import cut_into_parts
from backend.process_understanding import (
    ProcessEvent,
    ProcessFlowEdge,
    ProcessPhase,
    ProcessStep,
    ProcessUnderstanding,
)
from backend.schemas.process_split import (
    DecidedProcess,
    ProcessSplitResponse,
    SplitDecision,
    SplitDecisionRequest,
    SplitPhase,
    SplitProcess,
)
from backend.workspace_database import NewPart, SplitConflict, SplitRecord
from backend.workspace_database._common import bpmn_process_id, normalize_name
from backend.workspace_services.bpmn_review import build_bpmn_review_draft
from backend.workspace_services.source_document import content_digest


class ProcessNotFound(LookupError):
    """Il processo non c'e' in questo spazio di lavoro."""


def read_split(process_id: str) -> ProcessSplitResponse:
    """La proposta per questo processo e, se c'e', la scelta del consulente con la vista d'insieme."""
    process, plan, version = _plan_of(process_id)
    phases = _phases(plan)
    proposal = propose_split(plan)
    units = [unit or "" for unit in leading_units(plan, phases)]
    record = workspace_database.get_process_split(process_id)
    decision, overview = _decision(process, plan, record) if record else (None, None)
    return ProcessSplitResponse(
        process_id=process_id, name=process["name"], plan_version=version,
        recommended=proposal.recommended,
        phases=[
            SplitPhase(id=phase.id, name=phase.label, unit=unit, steps=len(phase.step_ids))
            for phase, unit in zip(phases, units, strict=True)
        ],
        proposal=[SplitProcess(name=one.name, unit=one.unit, phase_ids=one.phase_ids) for one in proposal.processes],
        decision=decision, overview_xml=overview,
    )


def decide_split(process_id: str, request: SplitDecisionRequest) -> ProcessSplitResponse:
    """Applica la scelta: crea, riusa o archivia i processi che ne vengono.

    Raises:
        ProcessNotFound: il processo non c'e'.
        SplitConflict: il piano e' cambiato mentre il consulente sceglieva.
        ValueError: le fasi non sono tutte, una volta sola e in ordine; un nome manca o si ripete.
    """
    process, plan, version = _plan_of(process_id)
    if version != request.plan_version:
        raise SplitConflict("Il processo è cambiato nel frattempo. Rileggi la proposta aggiornata.")
    parts = _parts(process, plan, request) if request.choice == "separate" else []
    workspace_database.save_process_split(
        process_id, choice=request.choice, detail=request.detail, plan_version=version, parts=parts
    )
    return read_split(process_id)


def _plan_of(process_id: str) -> tuple[dict, ProcessUnderstanding, int]:
    process = workspace_database.get_process(process_id)
    if process is None:
        raise ProcessNotFound(f"Processo non trovato: {process_id}")
    review = workspace_database.get_bpmn_review(process["bpmn_model_id"], include_approved=True)
    if review is None:
        # Senza interviste lette non c'e' niente da dividere: non e' un errore.
        return process, ProcessUnderstanding(title=process["name"], unknowns=[]), 0
    return process, ProcessUnderstanding.model_validate(review["process_understanding"]), int(review["version"])


def _phases(plan: ProcessUnderstanding) -> list[ProcessPhase]:
    return plan.structure.phases if plan.structure else []


# --- dalla scelta ai piani ----------------------------------------------------


def _parts(process: dict, plan: ProcessUnderstanding, request: SplitDecisionRequest) -> list[NewPart]:
    phases = {phase.id: phase for phase in _phases(plan)}
    if [phase_id for one in request.processes for phase_id in one.phase_ids] != list(phases):
        raise ValueError("Ogni fase deve stare in un processo solo, nell'ordine in cui si svolge.")
    if len(request.processes) < 2:
        raise ValueError("Per dividere servono almeno due processi.")
    names = [" ".join(one.name.split()) for one in request.processes]
    if not all(names):
        raise ValueError("Ogni processo deve avere un nome.")
    if len({normalize_name(name) for name in names}) < len(names):
        raise ValueError("Due processi hanno lo stesso nome: cambiane uno.")

    wanted = [
        ProcessPhase(
            id=f"part_{index}", label=name,
            step_ids=[step_id for phase_id in one.phase_ids for step_id in phases[phase_id].step_ids],
        )
        for index, (name, one) in enumerate(zip(names, request.processes, strict=True), start=1)
    ]
    cut = cut_into_parts(plan, wanted, request.detail)
    plans, place = cut.plans, {part.id: index for index, part in enumerate(wanted)}
    sources = _own_sources(process)
    return [
        NewPart(
            name=part.label, unit=one.unit, phase_ids=one.phase_ids, fingerprint=_fingerprint(plan, one.phase_ids),
            draft=build_bpmn_review_draft(
                bpmn_process_id=bpmn_process_id(part.label), process_name=part.label,
                source_text="\n\n".join(text for _, text, _ in extracts) or f"Parte di «{process['name']}»",
                process_understanding=plans[part.id].model_copy(deep=True), judged=True,
            ),
            extracts=extracts,
            hands_to=[(place[target], cut.ending(source, target)) for source, target in cut.handoffs if source == part.id],
        )
        for part, one in zip(wanted, request.processes, strict=True)
        for extracts in [_extracts(plans[part.id], sources)]
    ]


def _own_sources(process: dict) -> list[dict]:
    """Le fonti di questo processo. Quelle del progetto le leggono gia' tutti i suoi processi."""
    from backend.graphs.process.nodes import authoritative_process_sources

    return [
        source for source in authoritative_process_sources(process["project_id"], process["id"])
        if source.get("process_id") == process["id"] and source["content"]
    ]


def _extracts(plan: ProcessUnderstanding, sources: list[dict]) -> list[tuple[str, str, str]]:
    """Per ogni fonte, le frasi che reggono questo piano, nell'ordine in cui sono state dette."""
    found: list[tuple[str, str, str]] = []
    for source in sources:
        quotes = {item.quote for item in verify_plan_provenance(plan, [source]).elements if item.quote}
        kept = sorted(
            (quote for quote in quotes if not any(quote != other and quote in other for other in quotes)),
            key=lambda quote: (source["content"].find(quote), quote),
        )
        if kept:
            text = "\n\n".join(kept)
            found.append((source["id"], text, content_digest(text)))
    return found


def _fingerprint(plan: ProcessUnderstanding, phase_ids: list[str]) -> str:
    """Cambia se e solo se cambiano i passaggi di queste fasi."""
    labels = {step.id: step.label for step in plan.steps}
    work = sorted(
        (step_id, labels.get(step_id, ""))
        for phase in _phases(plan) if phase.id in phase_ids for step_id in phase.step_ids
    )
    return hashlib.sha256(json.dumps(work, ensure_ascii=False).encode()).hexdigest()[:20]


# --- la scelta gia' fatta -----------------------------------------------------


def _decision(
    process: dict, plan: ProcessUnderstanding, record: SplitRecord
) -> tuple[SplitDecision, str | None]:
    found = [(part, workspace_database.get_process(part["process_id"])) for part in record["parts"]]
    # Un processo che il consulente ha poi archiviato o eliminato non e' piu' nella suddivisione.
    living = [(part, one) for part, one in found if one is not None and one["archived_at"] is None]
    overview, node_of = _overview(process["name"], plan, [one for _, one in living])
    outdated = [part["fingerprint"] != _fingerprint(plan, part["phase_ids"]) for part, _ in living]
    return SplitDecision(
        choice=record["choice"], detail=record["detail"], outdated=any(outdated),
        processes=[
            DecidedProcess(
                process_id=one["id"], name=one["name"], unit=one["process_area"],
                phase_ids=part["phase_ids"], node_id=node_of[one["id"]], outdated=changed,
            )
            for (part, one), changed in zip(living, outdated, strict=True)
        ],
    ), overview


def _overview(name: str, plan: ProcessUnderstanding, processes: list[dict]) -> tuple[str | None, dict[str, str]]:
    """I processi in fila, ognuno una Call Activity che chiama il suo (OMG BPMN 2.0, 10.3.5).

    Mostra l'ordine del lavoro. I ritorni a un processo precedente li dice ogni processo,
    con le sue fini «Prosegue in ...».
    """
    if not processes:
        return None, {}
    ends = {kind: next((event.label for event in plan.events if event.type == kind), "") for kind in ("start", "end")}
    chain = ["start", *(process["id"] for process in processes), "end"]
    row = ProcessUnderstanding(
        title=name, language=plan.language, unknowns=[],
        events=[
            ProcessEvent(id="start", label=ends["start"], type="start"),
            ProcessEvent(id="end", label=ends["end"], type="end", direction="throw"),
        ],
        steps=[
            ProcessStep(id=one["id"], label=one["name"], type="call_activity", called_process=one["id"])
            for one in processes
        ],
        flow_edges=[
            ProcessFlowEdge(id=f"flow_{index}", source_id=source, target_id=target, label="")
            for index, (source, target) in enumerate(zip(chain, chain[1:], strict=False))
        ],
    )
    model = build_bpmn_semantic_model(process_id=f"{bpmn_process_id(name)}_overview", process_name=name, process=row)
    node_of = {
        ref.partition(":")[2]: node.id for node in model.flowNodes for ref in node.sourceRefs if ref.startswith("steps:")
    }
    return apply_enterprise_layout(semantic_model_to_bpmn_xml(model, include_di=False)), node_of
