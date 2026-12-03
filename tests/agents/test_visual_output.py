"""Gli schemi nella chat: la regola in ogni scope, il controllo dei blocchi, il contatore."""

import json
import re

from backend.agents.primary_scope import build_scope_system_prompt
from backend.agents.product_language import internal_language_leaks
from backend.agents import visual_output
from backend.agents.visual_output import (
    VISUAL_OUTPUT_CONTRACT,
    visible_text,
    visual_block_problems,
    visual_blocks,
)
from backend.api.routes.chat import record_visual_output
from backend.services import degradation_counters


def block(spec: dict) -> str:
    return f"```delir-visual\n{json.dumps(spec, ensure_ascii=False)}\n```"


FLOW = {
    "type": "flow",
    "title": "Build o acquisizione",
    "nodes": [
        {"id": "gap", "kind": "start", "label": "Resource gap"},
        {"id": "q1", "kind": "question", "label": "Risorse interne simili?"},
        {"id": "build", "kind": "outcome", "tone": "green", "label": "Build"},
    ],
    "edges": [{"from": "gap", "to": "q1"}, {"from": "q1", "to": "build", "label": "Sì"}],
}

EVERY_TYPE = [
    FLOW,
    {"type": "cards", "items": [{"title": "Disney", "points": ["Marketing"]}]},
    {"type": "steps", "items": [{"title": "Analisi"}, {"title": "Disegno"}]},
    {
        "type": "matrix",
        "x": {"label": "Integrazione", "low": "Bassa", "high": "Alta"},
        "y": {"label": "Incertezza", "low": "Bassa", "high": "Alta"},
        "quadrants": [{"title": "A"}, {"title": "B"}, {"title": "C"}, {"title": "D"}],
    },
    {"type": "compare", "columns": ["Build", "Alleanza"], "rows": [{"label": "Tempo", "values": ["Lungo", "Medio"]}]},
    {"type": "stats", "items": [{"value": 7.4, "label": "Prezzo"}]},
]


# --- la regola nel prompt ---------------------------------------------------

def test_every_scope_carries_the_visual_output_contract():
    for scope_type in ("consultant", "project", "process", "canvas"):
        prompt = build_scope_system_prompt({"scope_type": scope_type, "project_id": "p-1"})
        assert VISUAL_OUTPUT_CONTRACT in prompt


def test_the_compact_canvas_patch_turn_stays_minimal():
    prompt = build_scope_system_prompt(
        {"scope_type": "canvas", "chat_mode": "edit", "project_id": "p-1"}, compact_canvas_patch=True
    )
    assert VISUAL_OUTPUT_CONTRACT not in prompt


def test_the_contract_offers_more_than_a_process():
    for kind in ("flow", "cards", "steps", "matrix", "compare", "stats"):
        assert f"{kind}:" in VISUAL_OUTPUT_CONTRACT
    assert "non tutto è un processo" in VISUAL_OUTPUT_CONTRACT
    assert "Non disegnare" in VISUAL_OUTPUT_CONTRACT


def _bounds(model: type, field: str) -> tuple[int, int]:
    metadata = model.model_fields[field].metadata
    low = next(item.min_length for item in metadata if getattr(item, "min_length", None) is not None)
    high = next(item.max_length for item in metadata if getattr(item, "max_length", None) is not None)
    return low, high


def test_the_contract_states_the_limits_the_check_applies():
    """Il prompt, il controllo e la chat devono contare allo stesso modo: qui il prompt contro il controllo."""
    assert f"Al massimo {_bounds(visual_output.FlowVisual, 'nodes')[1]} nodi" in VISUAL_OUTPUT_CONTRACT
    for model, field, words in (
        (visual_output.CardsVisual, "items", "schede"),
        (visual_output.StepsVisual, "items", "fasi"),
        (visual_output.CompareVisual, "columns", "colonne"),
        (visual_output.StatsVisual, "items", "numeri"),
    ):
        low, high = _bounds(model, field)
        assert f"({low}-{high} {words}" in VISUAL_OUTPUT_CONTRACT, words


def test_every_example_in_the_contract_is_a_valid_block():
    """Il prompt non deve insegnare al modello un formato che poi rifiutiamo."""
    examples = [line for line in VISUAL_OUTPUT_CONTRACT.split("\n\n") if line.startswith("flow: {")]
    assert examples, "l'esempio del flow deve restare nel contratto"
    flow_example = examples[0].split("\n  kind:")[0].removeprefix("flow: ").replace("\n", "")
    assert visual_block_problems(block(json.loads(flow_example))) == []


# --- il controllo dei blocchi ----------------------------------------------

def test_valid_blocks_of_every_type_have_no_problems():
    answer = "\n\n".join(["Ecco:", *(block(spec) for spec in EVERY_TYPE), "Lettura."])
    assert len(visual_blocks(answer)) == len(EVERY_TYPE)
    assert visual_block_problems(answer) == []


def test_broken_blocks_are_named_one_by_one():
    broken_json = "```delir-visual\n{\"type\": \"flow\",}\n```"
    dangling_edge = block({**FLOW, "edges": [{"from": "gap", "to": "nowhere"}]})
    short_row = block({"type": "compare", "columns": ["A", "B"], "rows": [{"label": "x", "values": ["1"]}]})
    unknown = block({"type": "pie", "items": []})
    problems = visual_block_problems("\n\n".join([broken_json, dangling_edge, short_row, unknown]))
    assert len(problems) == 4
    assert "JSON non valido" in problems[0]
    assert "nowhere" in problems[1]
    assert "un valore per colonna" in problems[2]


def test_a_mermaid_block_is_a_deviation_to_count():
    answer = "Ecco:\n\n```mermaid\nflowchart TD\n  A --> B\n```"
    assert visual_block_problems(answer) == ["blocco mermaid al posto di delir-visual"]
    assert "Mai Mermaid" in VISUAL_OUTPUT_CONTRACT


def test_an_unknown_tone_does_not_break_the_drawing():
    """Il frontend ripiega su neutro: contarlo come rotto sarebbe un falso allarme."""
    assert visual_block_problems(block({**FLOW, "nodes": [{**n, "tone": "pink"} for n in FLOW["nodes"]]})) == []


def test_the_check_judges_like_the_chat_draws():
    """Il contatore conta cio' che il consulente non vede disegnato, non di piu' ne' di meno."""
    long_detail = {**FLOW, "nodes": [{**FLOW["nodes"][0], "detail": "x" * 300}, *FLOW["nodes"][1:]]}
    many_points = {"type": "cards", "items": [{"title": "Disney", "points": [f"voce {i}" for i in range(9)]}]}
    assert visual_block_problems("\n\n".join([block(long_detail), block(many_points)])) == []
    blank_id = {**FLOW, "nodes": [{**FLOW["nodes"][0], "id": "  "}, *FLOW["nodes"][1:]]}
    empty_value = {"type": "stats", "items": [{"value": " ", "label": "Prezzo"}]}
    assert len(visual_block_problems("\n\n".join([block(blank_id), block(empty_value)]))) == 2


def test_an_answer_cut_inside_a_block_is_counted():
    """Il contatore legge la risposta finita: un blocco aperto e' uno schema che il consulente non vede."""
    assert visual_block_problems("```delir-visual\n{\"type\": \"flow\"") == [
        "blocco non chiuso: risposta interrotta dentro lo schema"
    ]
    assert visual_block_problems(f"{block(FLOW)}\n\nFine.") == []


# --- la lingua del prodotto legge le parole, non la sintassi ----------------

def test_visual_syntax_is_not_internal_jargon():
    answer = f"Ecco lo schema:\n\n{block(FLOW)}\n\nLa lettura: si parte dal gap."
    assert internal_language_leaks(answer) == []
    assert "Resource gap" in visible_text(answer)
    assert '"edges"' not in visible_text(answer)


def test_labels_inside_a_visual_are_still_prose():
    leaky = block({**FLOW, "nodes": [*FLOW["nodes"][:2], {"id": "build", "label": "Chiamata al tool"}]})
    assert internal_language_leaks(leaky) == ["internal_machinery"]


# --- il contatore -----------------------------------------------------------

def test_a_broken_block_bumps_the_degradation_counter():
    before = degradation_counters.snapshot().get("visual_output:invalid_block", 0)
    problems = record_visual_output(answer="```delir-visual\nnon json\n```", scope_type="process")
    after = degradation_counters.snapshot().get("visual_output:invalid_block", 0)
    assert problems and after == before + 1
    assert record_visual_output(answer=block(FLOW), scope_type="process") == []


def test_the_contract_writes_italian_with_accents():
    """Il modello copia lo stile degli esempi: "Si'" nel prompt diventava "Si'" nello schema."""
    assert not re.search(r"\b(?:e|Si|piu|ne|perche|cio|puo)'(?=[\s,.\"])", VISUAL_OUTPUT_CONTRACT)
