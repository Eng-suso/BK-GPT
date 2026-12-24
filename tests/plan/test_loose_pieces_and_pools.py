"""Due pezzi staccati sono due domande, e un piano senza pool dichiarati non ferma la sintesi."""

from __future__ import annotations

from backend.agents.plan_coherence import close_loose_pieces, one_company
from backend.process_understanding import ProcessUnderstanding, unknown_question_id


def _plan(**changes) -> dict:
    return ProcessUnderstanding.model_validate(
        {
            "title": "Acquisti",
            "goal": "Comprare",
            "scope": "Tutto",
            "actors": [
                {"id": "ufficio", "label": "Acquisti", "kind": "team"},
                {"id": "fornitore", "label": "Fornitore", "kind": "external_party"},
            ],
            **changes,
        }
    ).model_dump(mode="json")


def test_two_loose_pieces_are_two_questions():
    names = {"ordine": "Emettere l'ordine", "fattura": "Ricevere la fattura", "ricambio": "Ricambio da ritirare"}
    events = [
        event
        for key in names
        for event in (
            {"id": f"da_{key}", "label": f"Inizio {key}", "type": "start"},
            {"id": f"a_{key}", "label": f"Fine {key}", "type": "end"},
        )
    ]
    edges = [
        {"id": f"{source}_{target}", "source_id": source, "target_id": target, "label": ""}
        for key in names
        for source, target in ((f"da_{key}", key), (key, f"a_{key}"))
    ]
    steps = [{"id": key, "label": label, "actor_ids": ["ufficio"]} for key, label in names.items()]
    data = _plan(events=events, steps=steps, flow_edges=edges, main_success_path=list(names))

    asked = close_loose_pieces(data, start_id="da_ordine", source_paths={}, partial_boundaries={})["unknowns"]

    assert len(asked) == 2
    assert len({unknown_question_id(item["question"]) for item in asked}) == 2


def test_a_plan_without_declared_pools_is_left_to_the_compiler():
    data = _plan(
        steps=[{"id": "ordine", "label": "Emettere l'ordine", "actor_ids": ["ufficio"]}], bpmn_topology={"pools": []}
    )

    assert one_company(data) == data
