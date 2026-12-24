"""Le stesse quattro interviste, lette altre quattro volte dal modello vero (2026-12-24).

Ogni lettura sceglie parole, id e tagli diversi: "Esito della richiesta" o "Richiesta
approvata?", un'attesa in piu' o in meno, la scadenza come evento o come passaggio.
Qui si fissa cio' che non deve cambiare da una lettura all'altra: chi aspetta e chi
decide raccontano una decisione sola, l'ordine sta prima della merce, nessuna strada
si interrompe in silenzio, e cio' che nessuna voce collega diventa una domanda.

Altre due letture dello stesso giorno, i file `_non_regge`, danno ancora un piano
sbagliato: non sono qui, e `docs/vpt/HANDOFF.md` dice perche'.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from backend.agents.plan_consolidation import PlanUnificationVerdict
from backend.agents.plan_coherence import RESUMES
from backend.agents.process_synthesis import extract_plan_from_sources
from backend.bpmn.graph_mode import plan_is_a_graph
from backend.process_understanding import ProcessUnderstanding, ProcessUnderstandingResult
from tests.plan.four_sources import PROCESS_NAME

HERE = Path(__file__).parent
SOURCES = HERE.parent / "golden" / "acquisti_quattro_fonti" / "sources"
READINGS = tuple(f"acquisti_quattro_fonti_{number}" for number in (2, 3, 4, 5))


@pytest.fixture(params=READINGS)
def plan(request, monkeypatch) -> ProcessUnderstanding:
    recorded = json.loads((HERE / "recorded" / f"{request.param}.json").read_text(encoding="utf-8"))
    texts = {name: (SOURCES / name).read_text(encoding="utf-8") for name in recorded["sources"]}

    def _recorded(title: str, source_text: str, *, with_quality_report: bool = True):
        name = next(name for name, text in texts.items() if text.strip() in source_text)
        process = ProcessUnderstanding.model_validate(recorded["sources"][name])
        return ProcessUnderstandingResult(status="success", process=process)

    monkeypatch.setattr("backend.agents.process_synthesis.build_process_understanding", _recorded)
    verdict = PlanUnificationVerdict.model_validate(recorded["verdict"])
    sources = [{"id": name, "name": name, "content": text} for name, text in texts.items()]
    return extract_plan_from_sources(PROCESS_NAME, sources, unifier=lambda _: verdict).process


def _arrows(plan: ProcessUnderstanding) -> set[tuple[str, str]]:
    return {(edge.source_id, edge.target_id) for edge in plan.flow_edges if edge.kind == "sequence"}


def _node(plan: ProcessUnderstanding, pattern: str) -> str:
    """L'unico elemento del piano il cui nome risponde a `pattern`."""
    found = [
        item.id for group in (plan.steps, plan.events, plan.decisions) for item in group if re.search(pattern, item.label, re.I)
    ]
    assert len(found) == 1, f"{pattern}: {found}"
    return found[0]


def _reached(arrows: set[tuple[str, str]], start: str, *, without: str | None = None) -> set[str]:
    seen, frontier = {start}, [start]
    while frontier:
        node = frontier.pop()
        for target in {b for a, b in arrows if a == node} - seen - {without}:
            seen.add(target)
            frontier.append(target)
    return seen


def test_the_whole_story_can_be_drawn(plan):
    assert plan_is_a_graph(plan)


def test_who_waits_and_who_decides_tell_one_approval(plan):
    approvals = [d for d in plan.decisions if any(re.search("approvata", o.label, re.I) for o in d.outcome_details)]

    assert len(approvals) == 1
    assert len(approvals[0].outcome_details) == 2
    approved = next(o for o in approvals[0].outcome_details if re.search("approvata", o.label, re.I))
    # Subito dopo c'e' il catalogo: in mezzo puo' stare solo l'email con l'esito.
    events = {event.id for event in plan.events}
    node = approved.target_ref
    while node in events:
        (node,) = {target for source, target in _arrows(plan) if source == node}
    assert node == _node(plan, "verificare se l.articolo è a catalogo")


def test_every_answer_leads_to_one_place(plan):
    for decision in plan.decisions:
        exits = [target for source, target in _arrows(plan) if source == decision.id]
        assert len(exits) == len(set(exits)) == len(decision.outcome_details), decision.label


def test_the_goods_arrive_only_after_the_order(plan):
    arrows = _arrows(plan)
    order, piece = _node(plan, "^inviare l.ordine"), _node(plan, "^ritirare il")
    starts = [event.id for event in plan.events if event.type == "start"]

    assert any(piece in _reached(arrows, start) for start in starts)
    assert not any(piece in _reached(arrows, start, without=order) for start in starts)


def test_the_purchase_has_one_receiver(plan):
    received = _node(plan, "richiesta (ricevuta|arrivata)")
    assert len({source for source, target in _arrows(plan) if target == received}) >= 2


def test_no_road_stops_in_silence(plan):
    arrows = _arrows(plan)
    sources, targets = {a for a, _ in arrows}, {b for _, b in arrows}
    for item in (*plan.steps, *plan.decisions):
        assert item.id in sources, f"si interrompe: {item.label}"
        assert item.id in targets, f"non si sa da dove arriva: {item.label}"


def test_no_step_follows_itself(plan):
    assert not [source for source, target in _arrows(plan) if source == target]


def test_an_invoice_no_one_connects_becomes_a_question(plan):
    arrows = _arrows(plan)
    invoice, order = _node(plan, "^confrontare ordine"), _node(plan, "^inviare l.ordine")
    asked = [item for item in plan.unknowns if item.question.startswith("Come si collega") and "attura" in item.question]

    assert (invoice in _reached(arrows, order)) != bool(asked)
    for question in asked:
        # Si offre il punto in cui il lavoro di Acquisti passa di mano, mai un esito andato male.
        assert any(edge.id.startswith(RESUMES) for edge in plan.flow_edges)
        assert not [option.label for option in question.options if "respint" in option.label]
